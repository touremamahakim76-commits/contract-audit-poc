"""Accueil (exemples, catégories) et guide d'utilisation."""

import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import categories
import guide
import triage
import ui_theme

APP = str(Path(__file__).resolve().parent.parent / "assistant_app.py")


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("STATS_TOKEN", raising=False)
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.checkbox(key="_legal_consent_checkbox").check().run()
    next(b for b in at.button if b.label == "Accéder à l'application").click().run()
    return at


def _titles(at) -> list[str]:
    return [t.value for t in at.title]


def test_home_then_questionnaire(app):
    assert not app.exception
    assert app.button(key="home_start") is not None
    assert "Décrivez votre situation" not in _titles(app)
    app.button(key="home_start").click().run()
    assert not app.exception
    assert "Décrivez votre situation" in _titles(app)


def test_example_prefills_questionnaire_and_queues_question(app):
    app.button(key="ex_0").click().run()
    assert not app.exception
    text = categories.FEATURED_EXAMPLES[0][1]
    assert app.text_area[0].value == text
    assert app.selectbox[0].value == "logement"
    assert app.session_state[guide.PENDING_QUESTION_KEY] == text


def test_category_preselects_domain(app):
    app.button(key="cat_projets").click().run()
    assert app.selectbox[0].value == "urbanisme"


@pytest.mark.parametrize("key", ["a_home_top", "a_home_side"])
def test_home_button_returns_to_home_and_clears_prefill(app, key):
    app.button(key="ex_0").click().run()
    assert "Décrivez votre situation" in _titles(app)
    app.button(key=key).click().run()
    assert not app.exception
    assert app.button(key="home_start") is not None
    assert guide.PENDING_QUESTION_KEY not in app.session_state
    app.button(key="home_start").click().run()
    assert app.text_area[0].value == ""


def test_guide_reachable_from_sidebar_and_back(app):
    app.button(key="home_start").click().run()
    next(b for b in app.sidebar.button if b.label == "📖 Guide d'utilisation").click().run()
    assert "Guide d'utilisation" in _titles(app)
    next(b for b in app.button if b.label == "← Retour à l'assistant").click().run()
    assert "Décrivez votre situation" in _titles(app)


def test_categories_map_to_existing_domains():
    for c in categories.CATEGORIES:
        assert c.domain in triage.DOMAINS
        assert c.icon in ui_theme.ICONS
    assert triage.DOMAINS["urbanisme"].in_scope
    assert categories.is_orientation_only(categories.BY_KEY["justice"])


def test_home_html_is_escaped():
    page = guide._hero() + guide._steps() + guide._limits() + guide._stats()
    assert "**" not in page
    assert "<strong>Il ne remplace pas un avocat</strong>" in page


def test_css_has_no_tag_like_text():
    """Un « <mot> » dans la feuille de style fait supprimer TOUTE la feuille par le
    filtre HTML de Streamlit (incident du 22/12/2026)."""
    body = ui_theme._CSS.replace("<style>", "").replace("</style>", "")
    assert re.findall(r"<[^>]*>", body) == []
    assert re.findall(r"<[^>]*>", guide._category_css().replace("<style>", "").replace("</style>", "")) == []
