"""Réponses structurées : en bref, solutions prouvées, prochaine étape, dossier."""

import json
from pathlib import Path
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

import tools_view
from chat_assistant import ChatAssistant, ChatContext, ChatResponse, _validated_ref
from legifrance import Source

APP = str(Path(__file__).resolve().parent.parent / "assistant_app.py")
ART22 = Source(ref="Code de la consommation, art. L221-18", code="Code de la consommation",
               num="L221-18", text="Le consommateur dispose d'un délai de quatorze jours…",
               url="https://www.legifrance.gouv.fr/x")


class FakeGemini:
    def __init__(self, replies):
        self.replies, self.prompts, self.schemas = list(replies), [], []
        self.models = self

    def generate_content(self, model, contents, config):
        self.prompts.append(contents)
        self.schemas.append(config.response_json_schema)
        return SimpleNamespace(text=json.dumps(self.replies.pop(0)),
                               candidates=[SimpleNamespace(finish_reason="STOP")])


class FakeLegifrance:
    def search_articles(self, query, max_results=4):
        return [ART22]

    def verify_article(self, code, num):
        return None


def structured(**over):
    base = {
        "reponse": "En général, la loi prévoit un délai de rétractation de quatorze jours.",
        "confiance": "haute", "orienter_professionnel": False, "hors_perimetre": False,
        "sources_utilisees": ["Code de la consommation, art. L221-18"],
        "en_bref": "Vous disposez en principe de 14 jours pour vous rétracter.",
        "question_precision": "Le contrat a-t-il été signé à domicile ?",
        "solutions": [
            {"titre": "Envoyer la rétractation", "explication": "Envoyer le formulaire au vendeur.",
             "base_legale": "Code de la consommation, art. L221-18", "cout": "gratuit",
             "delai": "14 jours", "action": "courrier_retractation"},
            {"titre": "Saisir le médiateur", "explication": "Saisir le médiateur de la consommation.",
             "base_legale": "Code de la consommation, art. L612-1", "cout": "gratuit", "delai": "",
             "action": "action_inventee"},
        ],
        "prochaine_etape": "Retrouver la date de la commande.",
        "faits": [{"cle": "date_contrat", "valeur": "03/12/2026"},
                  {"cle": "objet", "valeur": "IBAN FR76 3000 6000 0112 3456 7890 189"},
                  {"cle": "inconnue", "valeur": "x"}],
    }
    base.update(over)
    return base


def test_structured_answer_is_parsed_and_proven():
    fake = FakeGemini([structured()])
    resp = ChatAssistant(client=fake, legifrance=FakeLegifrance()).answer(
        "Puis-je annuler un achat en ligne ?", ChatContext())
    assert resp.summary.startswith("Vous disposez")
    assert resp.clarifying and resp.next_step
    first, second = resp.solutions
    # Base légale présente dans les sources Légifrance : gardée, avec le lien officiel.
    assert first["base_legale"] == ART22.ref and first["url"] == ART22.url
    assert first["action"] == "courrier_retractation"
    # Article absent des sources : jamais affiché ; action inconnue neutralisée.
    assert second["base_legale"] == "" and second["action"] == "aucune"
    # Dossier : identifiant personnel et clé inconnue écartés.
    assert resp.facts == {"date_contrat": "03/12/2026"}


def test_prescriptive_solution_triggers_rewrite():
    bad = structured(solutions=[{"titre": "Payer", "explication": "Vous devez payer tout de suite.",
                                 "base_legale": "", "cout": "", "delai": "", "action": "aucune"}])
    fake = FakeGemini([bad, structured()])
    resp = ChatAssistant(client=fake, legifrance=FakeLegifrance()).answer("Que faire ?", ChatContext())
    assert len(fake.prompts) == 2 and resp.regenerated


def test_legacy_reply_still_works():
    fake = FakeGemini([{"reponse": "En général, oui.", "confiance": "moyenne",
                        "orienter_professionnel": False, "hors_perimetre": False, "sources_utilisees": []}])
    resp = ChatAssistant(client=fake).answer("Question ?", ChatContext())
    assert resp.text == "En général, oui." and resp.solutions == [] and resp.summary == ""


def test_schema_refused_falls_back_to_legacy():
    from google.genai import errors as genai_errors

    class Refusing(FakeGemini):
        def generate_content(self, model, contents, config):
            if "solutions" in config.response_json_schema["properties"]:
                raise genai_errors.ClientError(400, {"error": {"message": "schema too complex"}})
            return super().generate_content(model, contents, config)

    fake = Refusing([{"reponse": "En général, oui.", "confiance": "moyenne",
                      "orienter_professionnel": False, "hors_perimetre": False, "sources_utilisees": []}])
    assert ChatAssistant(client=fake).answer("Question ?", ChatContext()).text == "En général, oui."


def test_validated_ref_accepts_document_articles():
    assert _validated_ref("article 7 du contrat", [], ["Article 7 — Résiliation"]) == ("article 7 du contrat", "")
    assert _validated_ref("Code civil, art. 1104", [], []) == ("", "")


def test_letter_prefill_from_facts():
    assert tools_view.fact_date({"date_remise_cles": "10/09/2026"}, "date_remise_cles").isoformat() == "2026-09-10"
    assert tools_view.LETTER_PREFILL["depot_garantie"]["montant"] == "montant_depot"


def test_structured_message_renders_with_action_button(monkeypatch):
    import guide
    import legal_gate
    import triage

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("APP_ENV", raising=False)
    situation = triage.Situation("particulier", "consommation", "Achat en ligne.")
    resp = ChatAssistant(client=FakeGemini([structured()]), legifrance=FakeLegifrance()).answer(
        "Puis-je annuler ?", ChatContext())
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state[legal_gate.CONSENT_KEY] = True
    at.session_state[guide.GUIDE_SEEN_KEY] = True
    at.session_state["a_situation"] = situation
    at.session_state["a_triage"] = triage.assess(situation)
    at.session_state["a_step"] = "orientation"
    at.session_state["a_facts"] = resp.facts
    at.session_state["a_chat_general"] = [
        {"role": "user", "content": "Puis-je annuler ?"},
        {"role": "assistant", "content": resp.summary, "text": resp.text, "summary": resp.summary,
         "clarifying": resp.clarifying, "solutions": resp.solutions, "next_step": resp.next_step,
         "confidence": resp.confidence, "warnings": [], "sources": resp.sources, "resources": [],
         "orient": False, "language": "fr"},
    ]
    at.run()
    assert not at.exception
    labels = [b.label for b in at.button]
    assert "Rédiger ma lettre de rétractation" in labels
    assert any("Date de signature" in m.value for m in at.sidebar.markdown)
    assert isinstance(resp, ChatResponse)
