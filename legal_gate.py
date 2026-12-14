"""
legal_gate.py — Barrière de consentement légal obligatoire, partagée par la
version démo (demo_app.py) et la version complète (app.py).

Au premier accès d'une session, l'utilisateur doit cocher explicitement une
case reconnaissant que l'outil est une aide à l'analyse et ne constitue pas
un avis juridique. Tant que la case n'est pas cochée, aucun autre contenu de
l'application n'est affiché.
"""

import streamlit as st

# Clé de session mémorisant que le consentement a été donné. Elle est effacée
# à l'expiration de session (voir demo_app.py / app.py), ce qui force un
# nouveau consentement après 30 minutes d'inactivité.
CONSENT_KEY = "legal_consent"

_TITLE = "Avant de commencer — information importante"

_BODY = """
🤖 **Vous allez utiliser un système d'intelligence artificielle**, et non
échanger avec un avocat ou un juriste.

Cet outil réalise une **analyse automatisée assistée par intelligence
artificielle**. Il compare les clauses d'un contrat à une grille de contrôle
et signale des points d'attention.

**Ce n'est pas un avis juridique.** Les résultats :
- peuvent contenir des erreurs ou des omissions ;
- ne tiennent pas compte de votre situation particulière ni de l'ensemble du
  contexte contractuel ;
- ne remplacent pas l'analyse d'un avocat ou d'un juriste.

Toute décision doit être validée par un professionnel du droit. L'éditeur de
l'outil décline toute responsabilité quant à l'usage fait des résultats.
"""

_CHECKBOX_LABEL = (
    "Je comprends que cet outil est une aide à l'analyse et ne constitue pas "
    "un avis juridique"
)


def require_consent() -> bool:
    """
    Affiche la barrière de consentement si l'utilisateur n'a pas encore
    accepté dans cette session.

    À appeler tout au début de ``main()``.

    Returns:
        True  : le consentement a déjà été donné → l'appelant continue.
        False : la barrière est affichée → l'appelant DOIT arrêter le rendu
                (``return`` immédiatement).
    """
    if st.session_state.get(CONSENT_KEY) is True:
        return True

    st.title(_TITLE)
    st.warning(_BODY)

    accepted = st.checkbox(_CHECKBOX_LABEL, key="_legal_consent_checkbox")

    # Le bouton reste désactivé tant que la case n'est pas cochée : impossible
    # d'accéder à l'application sans consentement explicite.
    if st.button(
        "Accéder à l'application", type="primary", disabled=not accepted
    ):
        st.session_state[CONSENT_KEY] = True
        st.rerun()

    if not accepted:
        st.caption("Cochez la case ci-dessus pour activer le bouton d'accès.")

    return False
