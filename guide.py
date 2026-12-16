"""
guide.py — Guide d'utilisation de l'assistant public (assistant_app.py).

Affiché une fois en page d'accueil (après le consentement), puis accessible à
tout moment depuis la barre latérale. Contenu statique : aucun appel IA.
"""

import re

import streamlit as st

import usage_limits
from ui_theme import ACCENT, BLUE, esc, icon

# Clé sans le préfixe "a_" : « Recommencer » ne réaffiche pas l'accueil.
GUIDE_SEEN_KEY = "guide_seen"

_FEATURES = [
    (
        "💬", "Comprendre vos droits",
        "Posez une question sur un contrat, un logement, un achat, votre travail ou "
        "l'environnement. Réponse en français simple, avec les articles de loi "
        "officiels (Légifrance) quand ils existent.",
    ),
    (
        "📄", "Analyser un contrat",
        "Déposez un PDF (bail commercial, prestation, confidentialité, CGV). "
        "L'assistant repère les clauses à surveiller, vérifie le volet "
        "environnemental, puis répond à vos questions sur ce contrat.",
    ),
    (
        "🧭", "Trouver le bon interlocuteur",
        "Selon votre situation, il vous indique qui peut vous aider gratuitement "
        "(point-justice, ADIL, France Rénov'…) et, en cas d'urgence, les bons numéros.",
    ),
]

# (icône, couleur de fond) de chaque carte, dans l'ordre de _FEATURES.
_FEATURE_ICONS = [("message", BLUE), ("file", ACCENT), ("compass", "#1F7A5A")]

_STEPS = [
    (
        "Décrivez votre situation",
        "Un court questionnaire (1 minute) : qui vous êtes, le sujet, ce qui se "
        "passe, l'enjeu et une éventuelle date limite.",
    ),
    (
        "L'assistant vérifie s'il y a urgence",
        "Danger immédiat → numéros d'urgence. Délai ou procédure en cours → "
        "professionnel d'abord. Sujet hors de son domaine → orientation directe.",
    ),
    (
        "Posez vos questions ou analysez votre contrat",
        "Onglet « Question générale » pour vos questions, onglet « Contrat » pour "
        "déposer un PDF et l'interroger.",
    ),
    (
        "Lisez la réponse avec son niveau de confiance",
        "Confiance haute, moyenne ou faible (à vérifier absolument). Les sources "
        "officielles sont cliquables, et l'assistant vous dit quand il faut voir un "
        "professionnel.",
    ),
]

_EXAMPLES = [
    "Mon bailleur commercial peut-il augmenter le loyer au bout de 3 ans ?",
    "Mon logement est classé G au DPE : peut-on encore me le louer ?",
    "Un site refuse de me rembourser un achat en ligne : que prévoit la loi ?",
    "Qu'est-ce qu'une clause de non-concurrence ?",
    "Une marque écrit « 100 % écologique » sur ses produits : est-ce autorisé ?",
]

_LIMITS = [
    "**Il ne remplace pas un avocat** : il donne de l'information générale, pas un "
    "avis sur votre cas, et ne prédit jamais l'issue d'un litige.",
    "**Il ne traite pas** le pénal, la famille, le droit des étrangers, les "
    "successions ni les impôts : il vous oriente vers les bons interlocuteurs.",
    "**Il ne garde rien** : ni conversation, ni contrat. Tout est effacé après 30 "
    "minutes d'inactivité.",
]


def _md_bold(text: str) -> str:
    """Échappe le texte puis convertit **gras** en <strong>."""
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc(text))


def _hero() -> str:
    pills = "".join(
        f'<span class="aj-pill">{p}</span>'
        for p in ("Gratuit", "Anonyme", "Sans compte", "Droit français", "Sources officielles")
    )
    return (
        '<section class="aj-hero">'
        f'<div class="aj-hero-mark">{icon("scale", 190)}</div>'
        f'<span class="aj-eyebrow">{icon("scale", 15)} Assistant juridique</span>'
        "<h1>Vos droits, expliqués simplement.</h1>"
        "<p>Une question sur un contrat, un logement, un achat, votre travail ou "
        "l'environnement ? Obtenez une information claire en quelques minutes, et "
        "sachez vers qui vous tourner.</p>"
        f'<div class="aj-pills">{pills}</div>'
        "</section>"
    )


def _features() -> str:
    cards = "".join(
        '<div class="aj-card">'
        f'<div class="aj-card-icon" style="background:{color}">{icon(name)}</div>'
        f"<h4>{esc(title)}</h4><p>{esc(text)}</p></div>"
        for (name, color), (_, title, text) in zip(_FEATURE_ICONS, _FEATURES)
    )
    return f'<div class="aj-section">À quoi sert l\'assistant ?</div><div class="aj-grid">{cards}</div>'


def _steps() -> str:
    steps = "".join(
        f'<div class="aj-step"><div class="aj-step-num">ÉTAPE {n}</div>'
        f"<h5>{esc(title)}</h5><p>{esc(text)}</p></div>"
        for n, (title, text) in enumerate(_STEPS, start=1)
    )
    return f'<div class="aj-section">Comment ça marche ?</div><div class="aj-steps">{steps}</div>'


def _examples() -> str:
    chips = "".join(f'<span class="aj-chip">« {esc(e)} »</span>' for e in _EXAMPLES)
    return f'<div class="aj-section">Exemples de questions</div><div class="aj-chips">{chips}</div>'


def _trust() -> str:
    items = [
        ("lock", "Rien n'est conservé : conversation et contrat effacés après 30 minutes."),
        ("book", "Réponses appuyées sur les textes officiels (Légifrance) quand ils existent."),
        ("users", "Orientation vers des professionnels et des services gratuits."),
    ]
    inner = "".join(
        f'<div class="aj-trust-item">{icon(name, 20)}<span>{esc(text)}</span></div>'
        for name, text in items
    )
    return f'<div class="aj-trust">{inner}</div>'


def _limits() -> str:
    items = "".join(f"<li>{_md_bold(limit)}</li>" for limit in _LIMITS)
    return (
        f'<div class="aj-note">{icon("alert", 20)}<div><strong>Ce que l\'assistant ne '
        f"fait pas</strong><ul>{items}</ul></div></div>"
    )


def render_guide(intro: bool) -> None:
    """Affiche le guide. intro=True : page d'accueil avec bouton « Commencer »."""
    st.html(_hero() + _features() + _steps() + _examples() + _trust() + _limits())

    with st.expander("Conseils pour de bonnes réponses"):
        st.markdown(
            "- Soyez précis : dates, montants, ce que dit le contrat.\n"
            "- **N'indiquez ni nom, ni adresse, ni numéro de sécurité sociale ou IBAN** "
            "(ils sont masqués automatiquement si vous en tapez).\n"
            f"- Jusqu'à {usage_limits.MAX_DAILY_AI_CALLS_PER_CLIENT} réponses par jour.\n"
            "- Contrat : PDF de 15 pages et 5 Mo maximum."
        )

    st.write("")
    if intro:
        if st.button("Commencer →", type="primary", use_container_width=True):
            st.session_state[GUIDE_SEEN_KEY] = True
            st.rerun()
    elif st.button("← Retour à l'assistant", use_container_width=True):
        st.session_state.pop("a_view", None)
        st.rerun()
