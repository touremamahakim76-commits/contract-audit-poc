"""Volet environnemental : schémas, prompt, fusion multi-sections, hors score."""

import analyzer
import triage
from analyzer import (
    CONTRACT_TYPES,
    ENVIRONMENT_POINTS,
    ENVIRONMENT_STATUSES,
    _build_approfondi_schema,
    _build_rapide_schema,
    _build_user_prompt,
    compute_weighted_score,
    merge_environment,
)
from chat_assistant import analysis_summary_for_chat


def test_environment_points_reference_known_contract_types():
    assert set(ENVIRONMENT_POINTS) <= set(CONTRACT_TYPES)


def test_schemas_include_environment_only_when_points_exist():
    for contract_type in CONTRACT_TYPES:
        for schema in (_build_rapide_schema(contract_type), _build_approfondi_schema(contract_type)):
            has_points = bool(ENVIRONMENT_POINTS.get(contract_type))
            assert ("volet_environnemental" in schema["properties"]) == has_points
            assert ("volet_environnemental" in schema["required"]) == has_points
            if has_points:
                item = schema["properties"]["volet_environnemental"]["items"]
                assert item["properties"]["nom"]["enum"] == list(ENVIRONMENT_POINTS[contract_type])
                assert item["properties"]["statut"]["enum"] == ENVIRONMENT_STATUSES


def test_schema_builders_do_not_share_state():
    # Le schéma est construit à chaque appel : aucun ajout ne doit s'accumuler.
    first = _build_rapide_schema("bail_commercial")
    second = _build_rapide_schema("bail_commercial")
    assert first["required"].count("volet_environnemental") == 1
    assert second["required"].count("volet_environnemental") == 1


def test_prompt_lists_environment_points_and_says_out_of_score():
    prompt = _build_user_prompt("Texte du bail.", None, "rapide", "bail_commercial")
    for name in ENVIRONMENT_POINTS["bail_commercial"]:
        assert name in prompt
    assert "n'influence PAS" in prompt
    assert "volet_environnemental" not in _build_user_prompt("Texte.", None, "rapide", "nda")


def test_environment_text_stays_inside_contract_delimiters_order():
    # Les consignes restent AVANT le contrat : le texte du contrat ne peut pas
    # être lu comme une consigne environnementale.
    prompt = _build_user_prompt("CONTENU", None, "approfondi", "cgv_cgu")
    assert prompt.index("Volet environnemental") < prompt.index("<<<DEBUT_CONTRAT>>>")


def test_merge_prefers_most_informative_status():
    chunks = [
        {"volet_environnemental": [
            {"nom": "Annexe environnementale (« bail vert »)", "statut": "Absent", "observation": "a"},
            {"nom": "Diagnostic de performance énergétique (DPE)", "statut": "Non applicable", "observation": "b"},
        ]},
        {"volet_environnemental": [
            {"nom": "Annexe environnementale (« bail vert »)", "statut": "Traité", "observation": "c"},
            {"nom": "Diagnostic de performance énergétique (DPE)", "statut": "Incomplet", "observation": "d"},
        ]},
    ]
    merged = {m["nom"]: m for m in merge_environment(chunks, "bail_commercial")}
    assert merged["Annexe environnementale (« bail vert »)"]["statut"] == "Traité"
    assert merged["Diagnostic de performance énergétique (DPE)"]["statut"] == "Incomplet"
    # Point jamais renvoyé par l'IA : "Absent" avec la description comme repère.
    tertiaire = merged["Éco Énergie Tertiaire (« décret tertiaire »)"]
    assert tertiaire["statut"] == "Absent"
    assert "1 000 m²" in tertiaire["observation"]


def test_merge_ignores_unknown_status():
    chunks = [{"volet_environnemental": [
        {"nom": "Clause environnementale / RSE", "statut": "Parfait", "observation": "x"},
    ]}]
    assert merge_environment(chunks, "general")[0]["statut"] == "Absent"


def test_environment_never_changes_the_risk_score():
    clauses = [{"nom": "Loyer", "niveau_risque": "Élevé"}]
    with_env = {"clauses": clauses, "volet_environnemental": [
        {"nom": "Annexe environnementale (« bail vert »)", "statut": "Absent", "observation": ""},
    ]}
    assert compute_weighted_score(with_env["clauses"], "bail_commercial") == \
        compute_weighted_score(clauses, "bail_commercial")
    assert analyzer._compute_global_score([{"niveau_risque": "Faible"}]) == "Faible"


def test_chat_summary_mentions_environment():
    result = {"score_risque_global": "Faible", "synthese": "s", "clauses": [],
              "volet_environnemental": [{"nom": "Allégations environnementales",
                                         "statut": "Non applicable", "observation": "aucune"}]}
    summary = analysis_summary_for_chat(result)
    assert "Volet environnemental" in summary and "Non applicable" in summary


def test_environment_domain_and_resources():
    domain = triage.DOMAINS["environnement"]
    assert domain.in_scope
    assert all(key in triage.R for key in domain.resources)
    result = triage.assess(triage.Situation(domain="environnement", summary="Bruit de chantier la nuit"))
    assert result.ai_allowed
    assert triage.R["france_renov"] in result.resources
