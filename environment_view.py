"""
environment_view.py — Affichage du volet environnemental d'une analyse.

Partagé par assistant_app.py (public) et app.py (outil pro). Le volet est
INFORMATIF : il n'entre pas dans le score de risque (voir analyzer.py,
ENVIRONMENT_POINTS).
"""

import streamlit as st

ENV_STATUS_EMOJI = {
    "Traité": "🟢",
    "Incomplet": "🟡",
    "Absent": "🟠",
    "Non applicable": "⚪",
}

ENV_CAPTION = (
    "Volet informatif : il n'entre pas dans le niveau de vigilance. Beaucoup de "
    "ces obligations dépendent d'un seuil (surface, type de produit) : « Absent » "
    "signifie « à vérifier », pas forcément « manquement »."
)


def render_environment(result: dict, expanded: bool = False) -> None:
    items = result.get("volet_environnemental", [])
    if not items:
        return
    with st.expander("🌱 Volet environnemental", expanded=expanded):
        st.caption(ENV_CAPTION)
        for item in items:
            statut = item.get("statut", "?")
            st.markdown(
                f"{ENV_STATUS_EMOJI.get(statut, '⚪')} **{item.get('nom', 'Point')}** — {statut}"
            )
            if item.get("observation"):
                st.caption(item["observation"])
