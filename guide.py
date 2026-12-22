"""
guide.py — Accueil et guide d'utilisation de l'assistant public.

Accueil (une fois, après le consentement) : une accroche, trois exemples
cliquables et les catégories de vie. Un clic remplit le questionnaire de
cadrage, et l'exemple est posé automatiquement à l'assistant ensuite.
Le guide complet reste accessible depuis la barre latérale.
Contenu statique : aucun appel IA.
"""

import re

import streamlit as st

import categories
import usage_limits
from ui_theme import esc, glass_stack, glass_tile, icon

# Clé sans le préfixe "a_" : reset_session() ne la touche pas ; go_home() la retire.
GUIDE_SEEN_KEY = "guide_seen"

# Valeurs de départ du questionnaire (préfixe "a_" : effacées au retour à l'accueil).
PREFILL_DOMAIN_KEY = "a_prefill_domain"
PREFILL_SUMMARY_KEY = "a_prefill_summary"
PENDING_QUESTION_KEY = "a_pending_question"

_STEPS = [
    ("Décrivez", "Votre situation en quelques phrases. L'assistant repère d'abord une "
                 "éventuelle urgence."),
    ("Comprenez", "Ce que prévoit la loi, en clair, avec les textes officiels quand ils "
                  "sont disponibles."),
    ("Agissez", "Les démarches possibles, de la plus simple à la plus lourde, et les outils "
                "pour les faire : courriers, délais, aide gratuite."),
]

_LIMITS = [
    "**Il ne remplace pas un avocat** : il donne de l'information générale, pas un "
    "avis sur votre cas, et ne prédit jamais l'issue d'un litige.",
    "**Famille, pénal, étrangers, successions et impôts** : il vous oriente directement "
    "vers les bons interlocuteurs.",
    "**Il ne garde rien** : ni conversation, ni document. Tout est effacé après 30 "
    "minutes d'inactivité.",
]

_GUIDE_SECTIONS = [
    ("message", "L'assistant",
     "Décrivez votre situation ou posez une question. La réponse commence par l'essentiel, "
     "puis propose des solutions concrètes et une prochaine étape. S'il manque une "
     "information, l'assistant vous la demande."),
    ("file", "Analyser un document",
     "Déposez un contrat en PDF ou en photos (bail, contrat de travail, devis, CGV…). "
     "L'assistant repère les clauses à surveiller, puis répond à vos questions dessus."),
    ("compass", "Les outils",
     "Calculs de délais, modèles de courriers et lieux d'aide gratuite près de chez vous. "
     "Ils s'ouvrent aussi directement depuis une réponse, déjà remplis avec vos informations."),
    ("book", "Votre dossier",
     "Les dates et montants que vous donnez sont retenus pendant la session pour remplir "
     "les courriers. Téléchargez la fiche récapitulative pour la montrer à un professionnel."),
]


def _md_bold(text: str) -> str:
    """Échappe le texte puis convertit **gras** en <strong>."""
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc(text))


def _band() -> str:
    return ('<div class="aj-band">Gratuit <span>·</span> droit français '
            "<span>·</span> aucune donnée conservée</div>")


def _hero() -> str:
    art = glass_stack(["Votre situation", "Ce que dit la loi", "Vos solutions"])
    return (
        '<section class="aj-hero"><div>'
        "<h1>Vos droits, expliqués.<br>Vos solutions, à portée de main.</h1>"
        "<p>Décrivez votre situation : l'assistant vous dit ce que prévoit la loi, les "
        "démarches possibles et vous donne les outils pour agir.</p>"
        f'</div><img src="{art}" alt=""></section>'
    )


def _stats() -> str:
    items = [("0 €", "entièrement gratuit"), ("0", "donnée conservée"),
             (str(len(categories.CATEGORIES)), "domaines du quotidien")]
    inner = "".join(f'<div class="aj-stat"><b>{esc(v)}</b><span>{esc(t)}</span></div>' for v, t in items)
    return f'<div class="aj-stats">{inner}</div>'


def _steps() -> str:
    steps = "".join(
        f'<div class="aj-step"><div class="aj-step-num">0{n}</div>'
        f"<h5>{esc(title)}</h5><p>{esc(text)}</p></div>"
        for n, (title, text) in enumerate(_STEPS, start=1)
    )
    return f'<div class="aj-steps">{steps}</div>'


def _limits() -> str:
    items = "".join(f"<li>{_md_bold(limit)}</li>" for limit in _LIMITS)
    return (
        f'<div class="aj-note">{icon("alert", 20)}<div><strong>Ce que l\'assistant ne '
        f"fait pas</strong><ul>{items}</ul></div></div>"
    )


def _category_css() -> str:
    """Illustration de chaque carte-bouton de catégorie (fond CSS en data: URI)."""
    rules = "".join(
        f'.st-key-cat_{c.key} button {{ background-image: url("{glass_tile(c.icon)}"); }}'
        for c in categories.CATEGORIES
    )
    return (
        "<style>" + rules +
        ".st-key-cats { flex-wrap: wrap; }"
        ".st-key-cats > div { flex: 1 1 17%; min-width: 140px; }"
        "</style>"
    )


def _start(domain: str = "", example: str = "") -> None:
    st.session_state[GUIDE_SEEN_KEY] = True
    st.session_state.pop("a_view", None)
    if domain:
        st.session_state[PREFILL_DOMAIN_KEY] = domain
    if example:
        st.session_state[PREFILL_SUMMARY_KEY] = example
        st.session_state[PENDING_QUESTION_KEY] = example


def render_home() -> None:
    """Page d'accueil : accroche, exemples cliquables, catégories."""
    st.html(_band() + _hero())
    if st.button("Décrire ma situation", type="primary", key="home_start"):
        _start()
        st.rerun()

    st.html('<div class="aj-kicker">Essayez un exemple</div>')
    for i, (cat_key, text) in enumerate(categories.FEATURED_EXAMPLES):
        if st.button(f"« {text} »", key=f"ex_{i}", use_container_width=True):
            _start(categories.BY_KEY[cat_key].domain, text)
            st.rerun()

    st.html('<div class="aj-kicker">Ou choisissez votre situation</div>' + _category_css())
    with st.container(horizontal=True, key="cats"):
        for c in categories.CATEGORIES:
            hint = c.branch + (" — orientation vers un professionnel"
                               if categories.is_orientation_only(c) else "")
            if st.button(c.title, key=f"cat_{c.key}", help=hint):
                _start(c.domain)
                st.rerun()

    st.html(_stats() + '<div class="aj-kicker">Comment ça marche</div>' + _steps())
    st.write("")
    st.html(_limits())


def render_guide(intro: bool) -> None:
    """intro=True : accueil. Sinon : guide complet, ouvert depuis la barre latérale."""
    if intro:
        render_home()
        return

    st.title("Guide d'utilisation")
    st.html(_steps())
    st.html('<div class="aj-kicker">Ce que vous pouvez faire</div>')
    for name, title, text in _GUIDE_SECTIONS:
        st.html(f'<div class="aj-note">{icon(name, 20)}<div><strong>{esc(title)}</strong>'
                f"<br>{esc(text)}</div></div>")
    with st.expander("Conseils pour de bonnes réponses"):
        st.markdown(
            "- Soyez précis : dates, montants, ce que dit le contrat.\n"
            "- **N'indiquez ni nom, ni adresse, ni numéro de sécurité sociale ou IBAN** "
            "(ils sont masqués automatiquement si vous en tapez).\n"
            f"- Jusqu'à {usage_limits.MAX_DAILY_AI_CALLS_PER_CLIENT} réponses par jour.\n"
            "- Document : PDF de 15 pages et 5 Mo maximum, ou jusqu'à 6 photos."
        )
    st.html(_limits())
    st.write("")
    if st.button("← Retour à l'assistant", use_container_width=True):
        st.session_state.pop("a_view", None)
        st.rerun()
