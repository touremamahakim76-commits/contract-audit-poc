"""Guide d'utilisation : accueil après consentement, accès depuis la barre latérale."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "assistant_app.py")


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("APP_ENV", raising=False)
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.checkbox(key="_legal_consent_checkbox").check().run()
    next(b for b in at.button if b.label == "Accéder à l'application").click().run()
    return at


def _titles(at) -> list[str]:
    return [t.value for t in at.title]


def test_guide_is_the_welcome_page_then_questionnaire(app):
    assert not app.exception
    assert "⚖️ Bienvenue sur l'assistant juridique" in _titles(app)
    next(b for b in app.button if b.label == "Commencer →").click().run()
    assert not app.exception
    assert "Décrivez votre situation" in _titles(app)


def test_guide_reachable_from_sidebar_and_back(app):
    next(b for b in app.button if b.label == "Commencer →").click().run()
    next(b for b in app.sidebar.button if b.label == "📖 Guide d'utilisation").click().run()
    assert "⚖️ Bienvenue sur l'assistant juridique" in _titles(app)
    next(b for b in app.button if b.label == "← Retour à l'assistant").click().run()
    assert "Décrivez votre situation" in _titles(app)
