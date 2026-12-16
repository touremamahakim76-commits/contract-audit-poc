"""Grilles particuliers, photos, lisibilité, langues, marque partenaire, interface."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import analyzer
import contract_type_detector
import photo_ocr
import ui_theme
from chat_assistant import ChatAssistant, ChatContext, style_instructions

APP = str(Path(__file__).resolve().parent.parent / "assistant_app.py")
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


# ------------------------------------------------------------ nouvelles grilles

@pytest.mark.parametrize("ct", ["bail_habitation", "contrat_travail", "devis_travaux"])
def test_private_grids_are_complete(ct):
    spec = analyzer.CONTRACT_TYPES[ct]
    assert sum(spec["weights"].values()) == 100
    assert set(spec["weights"]) == set(spec["playbook"])
    assert all(p["display"] and p["rule"] for p in spec["playbook"].values())


@pytest.mark.parametrize("text,ct", [
    ("Bail d'habitation soumis à la loi du 6 juillet 1989. Le locataire verse un dépôt de garantie.",
     "bail_habitation"),
    ("Contrat de travail à durée indéterminée. Le salarié est soumis à une période d'essai.",
     "contrat_travail"),
    ("Devis n° 12 — chantier salle de bain, acompte 30 %, assurance décennale, validité du devis 1 mois.",
     "devis_travaux"),
])
def test_detector_recognises_private_contracts(text, ct):
    assert contract_type_detector.detect(text).contract_type == ct


def test_environment_points_for_housing_and_works():
    s = analyzer._build_rapide_schema("bail_habitation")
    assert "volet_environnemental" in s["required"]
    assert "Gestion des déchets de chantier" in analyzer.ENVIRONMENT_POINTS["devis_travaux"]
    assert "contrat_travail" not in analyzer.ENVIRONMENT_POINTS
    assert "B2B" not in analyzer.SYSTEM_PROMPT


# --------------------------------------------------------------------- photos

def test_photo_checks_signature_and_size():
    photo_ocr.check_image(PNG, "image/png")
    with pytest.raises(photo_ocr.PhotoError):
        photo_ocr.check_image(b"not an image", "image/png")
    with pytest.raises(photo_ocr.PhotoError):
        photo_ocr.check_image(PNG, "image/gif")
    with pytest.raises(photo_ocr.PhotoError):
        photo_ocr.check_image(PNG + b"0" * photo_ocr.MAX_IMAGE_BYTES, "image/png")


class _FakeClient:
    def __init__(self, text):
        self.calls = []
        self.models = SimpleNamespace(generate_content=self._gen)
        self._text = text

    def _gen(self, model, contents, config):
        self.calls.append(contents)
        return SimpleNamespace(text=self._text)


def test_transcribe_sends_images_in_order_with_prompt():
    client = _FakeClient("ARTICLE 1 — Objet")
    assert photo_ocr.transcribe([(PNG, "image/png"), (PNG, "image/png")], client=client) == "ARTICLE 1 — Objet"
    contents = client.calls[0]
    assert len(contents) == 3 and contents[-1] == photo_ocr.PROMPT


def test_transcribe_rejects_empty_and_too_many():
    with pytest.raises(photo_ocr.PhotoError):
        photo_ocr.transcribe([(PNG, "image/png")], client=_FakeClient("AUCUN_TEXTE"))
    with pytest.raises(photo_ocr.PhotoError):
        photo_ocr.transcribe([(PNG, "image/png")] * (photo_ocr.MAX_IMAGES + 1), client=_FakeClient("x"))


# ---------------------------------------------------------- lisibilité, langue

def test_style_instructions_reach_the_prompt():
    assert style_instructions(ChatContext()) == []
    ctx = ChatContext(easy_read=True, language="en")
    out = style_instructions(ctx)
    assert any("FACILE À LIRE" in o for o in out) and any("English" in o for o in out)
    prompt = ChatAssistant(client=object())._build_prompt("Question ?", ctx, [], [])
    assert prompt.rstrip().endswith(out[-1])
    assert style_instructions(ChatContext(language="xx")) == []


def test_speech_text_strips_markdown():
    assert ui_theme.speech_text("**Gras** et [lien](https://a.b) `code`\n\n# T") == "Gras et lien code T"


# ------------------------------------------------------------- marque blanche

def test_partner_branding(monkeypatch, tmp_path):
    logo = tmp_path / "logo.png"
    logo.write_bytes(PNG)
    monkeypatch.setenv("PARTNER_NAME", "Mairie <test>")
    monkeypatch.setenv("PARTNER_LOGO_PATH", str(logo))
    p = ui_theme.partner()
    assert p["name"] == "Mairie <test>" and p["logo"].startswith("data:image/png;base64,")
    monkeypatch.setenv("PARTNER_LOGO_PATH", str(tmp_path / "absent.png"))
    assert ui_theme.partner()["logo"] == ""
    monkeypatch.setenv("PARTNER_LOGO_PATH", str(tmp_path / "logo.exe"))
    assert ui_theme.partner()["logo"] == ""


# ------------------------------------------------------------------ interface

@pytest.fixture
def assistant(monkeypatch):
    """Assistant ouvert directement après un cadrage « particulier / logement »."""
    import guide
    import legal_gate
    import triage

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("STATS_TOKEN", raising=False)
    situation = triage.Situation("particulier", "logement", "Mon dépôt de garantie n'est pas rendu.")
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state[legal_gate.CONSENT_KEY] = True
    at.session_state[guide.GUIDE_SEEN_KEY] = True
    at.session_state["a_situation"] = situation
    at.session_state["a_triage"] = triage.assess(situation)
    at.session_state["a_step"] = "orientation"
    return at.run()


def test_tools_tabs_and_preferences_appear(assistant):
    at = assistant
    assert not at.exception
    labels = [t.label for t in at.tabs]
    assert labels[2:] == ["🧮 Calculs", "✉️ Courriers", "📍 Aide près de chez moi"]
    assert at.sidebar.toggle(key="a_easy") is not None
    assert at.sidebar.selectbox(key="a_lang").value == "fr"
    assert any(b.label.startswith("📄 Télécharger ma fiche") for b in at.sidebar.get("download_button"))


def test_calculator_runs_without_ai(assistant):
    at = assistant
    next(b for b in at.button if b.key == "a_calc_go1").click().run()
    assert not at.exception
    assert any("Vous pouvez vous rétracter jusqu'au" in s.value for s in at.success)


def test_contract_tab_offers_photos_and_private_grids(assistant):
    at = assistant
    assert at.radio(key="a_source").options == ["PDF", "Photos du document"]
    assert any("bail d'habitation" in c.value for c in at.caption)


def test_stats_page_requires_token(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("STATS_TOKEN", "x" * 20)
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["stats"] = "x" * 20
    at.run()
    assert not at.exception
    assert at.title[0].value == "Statistiques d'usage (anonymes)"
    bad = AppTest.from_file(APP, default_timeout=60)
    bad.query_params["stats"] = "wrong"
    bad.run()
    assert all(t.value != "Statistiques d'usage (anonymes)" for t in bad.title)
