"""
Écrans des outils sans IA de l'assistant public : calculateurs de délais,
modèles de courriers, lieux d'aide gratuite proches.

Aucun de ces outils ne consomme de quota IA ni n'enregistre de donnée.
`log` est la fonction de journalisation de l'application (métadonnées seules).
"""

from __future__ import annotations

from datetime import date
from typing import Callable

import streamlit as st

import calculators
import letters
import nearby


def _show(result: calculators.CalcResult) -> None:
    st.success(result.value, icon="📅" if result.date else "💶")
    for d in result.details:
        st.caption(d)
    for w in result.warnings:
        st.markdown(f"- {w}")


# --------------------------------------------------------------------------
# Calculateurs
# --------------------------------------------------------------------------

def render_calculators(log: Callable) -> None:
    st.write("Des calculs simples, sans intelligence artificielle : la règle utilisée est "
             "affichée avec le résultat pour que vous puissiez la vérifier.")
    choice = st.radio(
        "Que voulez-vous calculer ?",
        ["retractation", "preavis", "irl", "depot"],
        format_func={
            "retractation": "Délai de rétractation (14 jours)",
            "preavis": "Fin du préavis de mon logement",
            "irl": "Révision de loyer (IRL)",
            "depot": "Restitution du dépôt de garantie",
        }.get,
        key="a_calc_choice",
    )

    if choice == "retractation":
        start = st.date_input("Date de signature (service) ou de réception (bien)",
                              value=date.today(), format="DD/MM/YYYY", key="a_calc_start")
        am = st.checkbox("J'habite en Alsace ou en Moselle (jours fériés locaux)", key="a_calc_am")
        if st.button("Calculer", key="a_calc_go1", type="primary"):
            log("tool_used", tool="calc_retractation")
            _show(calculators.withdrawal_deadline(start, am))

    elif choice == "preavis":
        receipt = st.date_input("Date de réception de votre lettre par le propriétaire",
                                value=date.today(), format="DD/MM/YYYY", key="a_calc_receipt")
        furnished = st.radio("Type de logement", ["Vide", "Meublé"], horizontal=True,
                             key="a_calc_furn") == "Meublé"
        reason = None
        if not furnished:
            reasons = ["aucun"] + list(calculators.REDUCED_NOTICE_REASONS)
            reason = st.selectbox(
                "Motif de préavis réduit (si vous en avez un)", reasons,
                format_func=lambda k: "Aucun" if k == "aucun" else calculators.REDUCED_NOTICE_REASONS[k],
                key="a_calc_reason",
            )
            reason = None if reason == "aucun" else reason
        if st.button("Calculer", key="a_calc_go2", type="primary"):
            log("tool_used", tool="calc_preavis")
            _show(calculators.tenant_notice(receipt, furnished, reason))

    elif choice == "irl":
        st.caption("Les indices de référence des loyers (IRL) sont publiés chaque trimestre par "
                   "l'Insee : [insee.fr](https://www.insee.fr/fr/statistiques/serie/001515333).")
        rent = st.number_input("Loyer actuel hors charges (€)", min_value=0.0, step=10.0, key="a_calc_rent")
        c1, c2 = st.columns(2)
        old = c1.number_input("IRL de référence (dans le bail ou dernière révision)",
                              min_value=0.0, step=0.01, format="%.2f", key="a_calc_old")
        new = c2.number_input("Nouvel IRL (même trimestre, un an plus tard)",
                              min_value=0.0, step=0.01, format="%.2f", key="a_calc_new")
        dpe = st.selectbox("Classe énergie du logement (DPE)", ["Je ne sais pas", "A", "B", "C", "D", "E", "F", "G"],
                           key="a_calc_dpe")
        if st.button("Calculer", key="a_calc_go3", type="primary"):
            try:
                result = calculators.rent_revision(rent, old, new, "" if dpe.startswith("Je") else dpe)
            except ValueError as e:
                st.error(str(e))
            else:
                log("tool_used", tool="calc_irl")
                _show(result)

    else:
        keys = st.date_input("Date de remise des clés", value=date.today(), format="DD/MM/YYYY", key="a_calc_keys")
        conforming = st.radio("L'état des lieux de sortie est-il identique à celui d'entrée ?",
                              ["Oui", "Non"], horizontal=True, key="a_calc_conf") == "Oui"
        rent = st.number_input("Loyer mensuel hors charges (€) — pour la pénalité de retard",
                               min_value=0.0, step=10.0, key="a_calc_rent2")
        if st.button("Calculer", key="a_calc_go4", type="primary"):
            log("tool_used", tool="calc_depot")
            _show(calculators.deposit_return(keys, conforming, rent))


# --------------------------------------------------------------------------
# Courriers
# --------------------------------------------------------------------------

def render_letters(log: Callable) -> None:
    st.write("Choisissez un modèle, complétez les champs, puis téléchargez votre courrier. "
             "Rien n'est enregistré.")
    st.warning(letters.DISCLAIMER, icon="⚖️")
    key = st.selectbox("Modèle", list(letters.TEMPLATES),
                       format_func=lambda k: letters.TEMPLATES[k].title, key="a_letter_tpl")
    tpl = letters.TEMPLATES[key]
    st.caption(f"Quand l'utiliser : {tpl.when}")

    values = {}
    for f in tpl.fields:
        widget = st.text_area if f.multiline else st.text_input
        values[f.key] = widget(f.label, key=f"a_letter_{key}_{f.key}", help=f.help or None,
                               max_chars=1500 if f.multiline else 200)

    today = calculators.fr_date(date.today()).split(" ", 1)[1]
    text = letters.render_text(tpl, values, today)
    missing = letters.missing_fields(tpl, values)
    if missing:
        st.caption("À compléter : " + ", ".join(missing))
    with st.expander("Aperçu du courrier", expanded=not missing):
        st.text(text)
    c1, c2 = st.columns(2)
    if c1.download_button("⬇️ Word (.docx)", data=letters.render_docx(text),
                          file_name=f"courrier-{key}.docx", use_container_width=True,
                          mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"):
        log("tool_used", tool=f"letter_{key}")
    if c2.download_button("⬇️ Texte (.txt)", data=(text + "\n\n---\n" + letters.DISCLAIMER).encode("utf-8"),
                          file_name=f"courrier-{key}.txt", mime="text/plain", use_container_width=True):
        log("tool_used", tool=f"letter_{key}")
    st.caption(letters.SENDING_TIP)


# --------------------------------------------------------------------------
# Aide près de chez vous
# --------------------------------------------------------------------------

@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _cached_help(department_postcode: str):
    places, ok = nearby.find_help(department_postcode)
    return [p.__dict__ for p in places], ok


def render_nearby(log: Callable) -> None:
    st.write("Des lieux où un professionnel du droit vous reçoit gratuitement, dans votre "
             "département. Source : annuaire officiel de l'administration (service-public.fr).")
    with st.form("a_nearby_form"):
        postcode = st.text_input("Votre code postal", max_chars=5, placeholder="ex. : 44000")
        go = st.form_submit_button("Chercher", type="primary")
    if not go:
        return
    try:
        department = nearby.department_from_postcode(postcode)
    except ValueError as e:
        st.error(str(e))
        return
    # Le cache est indexé par département : seul ce code quitte le serveur.
    probe = {"2A": "20000", "2B": "20200"}.get(department, department.ljust(5, "0"))
    with st.spinner("Recherche dans l'annuaire officiel…"):
        places, ok = _cached_help(probe)
    log("tool_used", tool="nearby", found=len(places))
    if not places:
        st.info("Aucun lieu trouvé automatiquement." if ok else
                "L'annuaire officiel ne répond pas pour le moment.")
    for p in places:
        with st.container(border=True):
            st.markdown(f"**{p['name']}**")
            st.caption(p["kind_label"])
            lines = []
            if p["address"]:
                lines.append(f"📍 {p['address']}")
            if p["phone"]:
                lines.append(f"📞 {p['phone']}")
            if p["website"]:
                lines.append(f"🌐 [{p['website'].split('//', 1)[-1].rstrip('/')}]({p['website']})")
            if p["page"]:
                lines.append(f"[Horaires et adresse sur service-public.fr]({p['page']})")
            st.markdown("  \n".join(lines))
    st.markdown("**Autres annuaires**")
    for label, url in nearby.FALLBACK_LINKS:
        st.markdown(f"- [{label}]({url})")
