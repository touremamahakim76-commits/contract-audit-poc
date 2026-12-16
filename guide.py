"""
guide.py — Guide d'utilisation de l'assistant public (assistant_app.py).

Affiché une fois en page d'accueil (après le consentement), puis accessible à
tout moment depuis la barre latérale. Contenu statique : aucun appel IA.
"""

import streamlit as st

import usage_limits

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
        "L'assistant repère les clauses à surveiller 🔴🟡🟢, vérifie le volet "
        "environnemental 🌱, puis répond à vos questions sur ce contrat.",
    ),
    (
        "🧭", "Trouver le bon interlocuteur",
        "Selon votre situation, il vous indique qui peut vous aider gratuitement "
        "(point-justice, ADIL, France Rénov'…) et, en cas d'urgence, les bons numéros.",
    ),
]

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
        "🟢 haute, 🟡 moyenne, 🔴 faible : à vérifier absolument. Les sources "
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


def render_guide(intro: bool) -> None:
    """Affiche le guide. intro=True : page d'accueil avec bouton « Commencer »."""
    st.title("⚖️ Bienvenue sur l'assistant juridique")
    st.markdown("##### Comprendre vos droits en quelques minutes : gratuit, anonyme, sans compte.")

    st.subheader("À quoi sert l'assistant ?")
    for col, (icon, title, text) in zip(st.columns(len(_FEATURES)), _FEATURES):
        with col.container(border=True):
            st.markdown(f"### {icon}")
            st.markdown(f"**{title}**")
            st.caption(text)

    st.subheader("Comment ça marche ?")
    for number, (title, text) in enumerate(_STEPS, start=1):
        st.markdown(f"**{number}. {title}**  \n{text}")

    with st.expander("💡 Exemples de questions"):
        for example in _EXAMPLES:
            st.markdown(f"- « {example} »")

    with st.expander("🚫 Ce que l'assistant ne fait pas"):
        for limit in _LIMITS:
            st.markdown(f"- {limit}")

    with st.expander("✅ Conseils pour de bonnes réponses"):
        st.markdown(
            "- Soyez précis : dates, montants, ce que dit le contrat.\n"
            "- **N'indiquez ni nom, ni adresse, ni numéro de sécurité sociale ou IBAN** "
            "(ils sont masqués automatiquement si vous en tapez).\n"
            f"- Jusqu'à {usage_limits.MAX_DAILY_AI_CALLS_PER_CLIENT} réponses par jour.\n"
            "- Contrat : PDF de 15 pages et 5 Mo maximum."
        )

    st.divider()
    if intro:
        if st.button("Commencer →", type="primary", use_container_width=True):
            st.session_state[GUIDE_SEEN_KEY] = True
            st.rerun()
    elif st.button("← Retour à l'assistant", use_container_width=True):
        st.session_state.pop("a_view", None)
        st.rerun()
