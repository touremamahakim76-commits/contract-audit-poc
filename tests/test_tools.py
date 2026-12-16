"""Outils sans IA : calculateurs, courriers, aide proche, fiche PDF, statistiques."""

import io
import json
from datetime import date

import pytest

import calculators as c
import letters
import nearby
import recap
import stats
import triage


# --------------------------------------------------------------- calculateurs

@pytest.mark.parametrize("year,expected", [(2024, date(2024, 3, 31)), (2025, date(2025, 4, 20)),
                                           (2026, date(2026, 4, 5)), (2027, date(2027, 3, 28))])
def test_easter(year, expected):
    assert c.easter(year) == expected


def test_holidays_2027_include_moveable_feasts():
    h = c.public_holidays(2027)
    assert h[date(2027, 3, 29)] == "Lundi de Pâques"
    assert h[date(2027, 5, 6)] == "Ascension"
    assert h[date(2027, 5, 17)] == "Lundi de Pentecôte"
    assert len(h) == 11
    assert len(c.public_holidays(2027, alsace_moselle=True)) == 13


def test_withdrawal_plain_weekday():
    r = c.withdrawal_deadline(date(2026, 12, 1))       # 14e jour : mardi 15/12
    assert r.date == date(2026, 12, 15)


def test_withdrawal_extended_over_weekend():
    r = c.withdrawal_deadline(date(2027, 1, 2))        # 14e jour : samedi 16/01
    assert r.date == date(2027, 1, 18)
    assert any("samedi" in d for d in r.details)


def test_withdrawal_extended_over_christmas_and_weekend():
    r = c.withdrawal_deadline(date(2027, 12, 11))      # 25/12/2027 : samedi + Noël
    assert r.date == date(2027, 12, 27)


def test_withdrawal_alsace_moselle_26_december():
    # 14e jour : dimanche 26/12/2027 ; lundi 27 ouvrable partout.
    assert c.withdrawal_deadline(date(2027, 12, 12), alsace_moselle=True).date == date(2027, 12, 27)
    # 14e jour : vendredi 26/12/2025 : férié seulement en Alsace-Moselle.
    assert c.withdrawal_deadline(date(2025, 12, 12)).date == date(2025, 12, 26)
    assert c.withdrawal_deadline(date(2025, 12, 12), alsace_moselle=True).date == date(2025, 12, 29)


def test_tenant_notice_durations():
    assert c.tenant_notice(date(2026, 11, 30), furnished=False).date == date(2027, 2, 28)
    assert c.tenant_notice(date(2027, 1, 31), furnished=True).date == date(2027, 2, 28)
    reduced = c.tenant_notice(date(2026, 12, 16), furnished=False, reason="zone_tendue")
    assert reduced.date == date(2027, 1, 16)
    assert any("justificatif" in w for w in reduced.warnings)


def test_rent_revision():
    r = c.rent_revision(800, 140.0, 143.5)
    assert r.amount == 820.0
    blocked = c.rent_revision(800, 140.0, 143.5, dpe_class="g")
    assert blocked.amount == 800
    with pytest.raises(ValueError):
        c.rent_revision(800, 0, 143.5)


def test_deposit_return_and_penalty():
    r = c.deposit_return(date(2026, 9, 10), conforming=True, monthly_rent=700, today=date(2026, 10, 1))
    assert r.date == date(2026, 10, 10) and r.amount is None
    late = c.deposit_return(date(2026, 9, 10), conforming=False, monthly_rent=700, today=date(2026, 12, 16))
    assert late.date == date(2026, 11, 10)
    assert late.amount == 140.0                        # 2 mois commencés × 10 % × 700


# ------------------------------------------------------------------- courriers

def test_every_letter_renders_and_flags_missing_fields():
    for tpl in letters.TEMPLATES.values():
        text = letters.render_text(tpl, {}, "16 décembre 2026")
        assert tpl.subject in text
        assert "{" not in text
        assert letters.missing_fields(tpl, {})


def test_letter_fills_values_and_docx():
    tpl = letters.TEMPLATES["conge_locataire"]
    values = {f.key: "X" for f in tpl.fields} | {"preavis": "1 mois", "motif": "zone tendue"}
    text = letters.render_text(tpl, values, "16 décembre 2026")
    assert "Mon préavis est de 1 mois, en raison du motif suivant : zone tendue" in text
    assert not letters.missing_fields(tpl, values)
    assert letters.render_docx(text)[:2] == b"PK"


# ---------------------------------------------------------------- aide proche

@pytest.mark.parametrize("pc,dep", [("44000", "44"), ("20000", "2A"), ("20200", "2B"),
                                     ("97400", "974"), (" 75011 ", "75")])
def test_department_from_postcode(pc, dep):
    assert nearby.department_from_postcode(pc) == dep


@pytest.mark.parametrize("pc", ["", "4400", "ABCDE", "00100"])
def test_invalid_postcodes(pc):
    with pytest.raises(ValueError):
        nearby.department_from_postcode(pc)


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_find_help_parses_records_and_sends_only_department():
    seen = []

    def opener(req, timeout):
        seen.append(req.full_url)
        rec = {"nom": "ADIL  test", "adresse": json.dumps([{"numero_voie": "1 rue A", "code_postal": "44000",
                                                            "nom_commune": "Nantes"}]),
               "telephone": json.dumps([{"valeur": "02 00 00 00 00"}]),
               "site_internet": json.dumps([{"valeur": "www.adil.test"}]), "url_service_public": "https://x"}
        return _Resp(json.dumps({"results": [rec]}).encode())

    places, ok = nearby.find_help("44100", opener=opener)
    assert ok and len(places) == 3
    p = places[0]
    assert p.name == "ADIL test" and p.address == "1 rue A, 44000 Nantes"
    assert p.website == "https://www.adil.test" and p.phone == "02 00 00 00 00"
    assert all("44100" not in u for u in seen)


def test_find_help_never_raises_on_network_error():
    def opener(req, timeout):
        raise OSError("down")

    places, ok = nearby.find_help("44000", opener=opener)
    assert places == [] and ok is False


# ------------------------------------------------------------------ fiche PDF

def test_recap_pdf_contains_all_sections():
    pdf = recap.build_recap_pdf(
        situation_text="Profil : Particulier\nDescription : loyer augmenté",
        level="normal",
        resources=[triage.R["adil"]],
        analysis={"score_risque_global": "Moyen", "synthese": "Ok",
                  "clauses": [{"nom": "Loyer", "niveau_risque": "Moyen"}],
                  "volet_environnemental": [{"nom": "DPE", "statut": "Traité"}]},
        contract_label="Bail d'habitation",
        conversations={"general": [{"role": "user", "content": "Q <b>?"},
                                   {"role": "assistant", "content": "R & fin"}]},
    )
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1500


# ----------------------------------------------------------------- statistiques

def test_stats_summary_is_anonymous_aggregate():
    lines = [
        "2026-12-15 10:00:00,001 | user=public action=triage_completed ip=a level=normal domain=logement in_scope=True",
        "2026-12-15 10:01:00,001 | user=public action=question_answered ip=a mode=general confidence=haute",
        "2026-12-16 09:00:00,001 | user=public action=answer_feedback ip=b mode=general value=up confidence=haute",
        "2026-12-16 09:00:01,001 | user=public action=answer_feedback ip=b mode=general value=down confidence=faible",
        "2026-12-16 09:00:02,001 | user=public action=answer_feedback ip=c mode=contrat value=up confidence=haute",
        "2026-12-16 09:00:03,001 | user=alice action=login_success",
        "ligne illisible",
    ]
    s = stats.summarize(lines)
    assert s.unique_clients == 3
    assert s.events["answer_feedback"] == 3 and "login_success" not in s.events
    assert s.satisfaction == 66.7
    assert (s.first_day, s.last_day) == ("2026-12-15", "2026-12-16")
    text = stats.format_summary(s)
    assert "ip=" not in text and "level=" not in text
    assert "triage_completed.level : normal=1" in text
