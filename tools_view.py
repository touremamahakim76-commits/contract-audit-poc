"""
Écrans des outils sans IA de l'assistant public : calculateurs de délais,
modèles de courriers, lieux d'aide gratuite proches.

Aucun de ces outils ne consomme de quota IA ni n'enregistre de donnée.
`log` est la fonction de journalisation de l'application (métadonnées seules).
"""

from __future__ import annotations

from datetime import date
from typing import Callable

import re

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
# Faits du dossier → valeurs de départ des formulaires
# --------------------------------------------------------------------------

def fact_date(facts: dict | None, key: str) -> date:
    """Date JJ/MM/AAAA retenue par l'assistant, sinon aujourd'hui."""
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", (facts or {}).get(key, ""))
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            pass
    return date.today()


def fact_amount(facts: dict | None, key: str) -> float:
    m = re.search(r"\d[\d\s.]*(?:,\d+)?", (facts or {}).get(key, ""))
    if not m:
        return 0.0
    raw = m.group(0).replace(" ", "").replace("\u202f", "")
    if "," in raw or re.fullmatch(r"\d{1,3}(\.\d{3})+", raw):
        raw = raw.replace(".", "")  # séparateur de milliers à la française
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return 0.0


CALC_LABELS = {
    "retractation": "Délai de rétractation (14 jours)",
    "preavis": "Fin du préavis de mon logement",
    "irl": "Révision de loyer (IRL)",
    "depot": "Restitution du dépôt de garantie",
}


# --------------------------------------------------------------------------
# Calculateurs
# --------------------------------------------------------------------------

def render_calculators(log: Callable, choice: str | None = None, facts: dict | None = None,
                       prefix: str = "a_calc") -> None:
    """choice imposé (ouverture depuis une réponse) ou choisi par l'utilisateur."""
    st.write("Des calculs simples, sans intelligence artificielle : la règle utilisée est "
             "affichée avec le résultat pour que vous puissiez la vérifier.")
    if choice is None:
        choice = st.radio("Que voulez-vous calculer ?", list(CALC_LABELS),
                          format_func=CALC_LABELS.get, key=f"{prefix}_choice")

    if choice == "retractation":
        start = st.date_input("Date de signature (service) ou de réception (bien)",
                              value=fact_date(facts, "date_reception_bien" if (facts or {}).get(
                                  "date_reception_bien") else "date_contrat"), format="DD/MM/YYYY", key=f"{prefix}_start")
        am = st.checkbox("J'habite en Alsace ou en Moselle (jours fériés locaux)", key=f"{prefix}_am")
        if st.button("Calculer", key=f"{prefix}_go1", type="primary"):
            log("tool_used", tool="calc_retractation")
            _show(calculators.withdrawal_deadline(start, am))

    elif choice == "preavis":
        receipt = st.date_input("Date de réception de votre lettre par le propriétaire",
                                value=fact_date(facts, "date_reception_lettre"), format="DD/MM/YYYY", key=f"{prefix}_receipt")
        furnished = st.radio("Type de logement", ["Vide", "Meublé"], horizontal=True,
                             index=1 if "meubl" in (facts or {}).get("type_logement", "").lower() else 0,
                             key=f"{prefix}_furn") == "Meublé"
        reason = None
        if not furnished:
            reasons = ["aucun"] + list(calculators.REDUCED_NOTICE_REASONS)
            reason = st.selectbox(
                "Motif de préavis réduit (si vous en avez un)", reasons,
                format_func=lambda k: "Aucun" if k == "aucun" else calculators.REDUCED_NOTICE_REASONS[k],
                key=f"{prefix}_reason",
            )
            reason = None if reason == "aucun" else reason
        if st.button("Calculer", key=f"{prefix}_go2", type="primary"):
            log("tool_used", tool="calc_preavis")
            _show(calculators.tenant_notice(receipt, furnished, reason))

    elif choice == "irl":
        st.caption("Les indices de référence des loyers (IRL) sont publiés chaque trimestre par "
                   "l'Insee : [insee.fr](https://www.insee.fr/fr/statistiques/serie/001515333).")
        rent = st.number_input("Loyer actuel hors charges (€)", min_value=0.0, step=10.0,
                               value=fact_amount(facts, "loyer_mensuel"), key=f"{prefix}_rent")
        c1, c2 = st.columns(2)
        old = c1.number_input("IRL de référence (dans le bail ou dernière révision)",
                              min_value=0.0, step=0.01, format="%.2f", key=f"{prefix}_old")
        new = c2.number_input("Nouvel IRL (même trimestre, un an plus tard)",
                              min_value=0.0, step=0.01, format="%.2f", key=f"{prefix}_new")
        dpe = st.selectbox("Classe énergie du logement (DPE)", ["Je ne sais pas", "A", "B", "C", "D", "E", "F", "G"],
                           key=f"{prefix}_dpe")
        if st.button("Calculer", key=f"{prefix}_go3", type="primary"):
            try:
                result = calculators.rent_revision(rent, old, new, "" if dpe.startswith("Je") else dpe)
            except ValueError as e:
                st.error(str(e))
            else:
                log("tool_used", tool="calc_irl")
                _show(result)

    else:
        keys = st.date_input("Date de remise des clés", value=fact_date(facts, "date_remise_cles"), format="DD/MM/YYYY", key=f"{prefix}_keys")
        conforming = st.radio("L'état des lieux de sortie est-il identique à celui d'entrée ?",
                              ["Oui", "Non"], horizontal=True, key=f"{prefix}_conf") == "Oui"
        rent = st.number_input("Loyer mensuel hors charges (€) — pour la pénalité de retard",
                               min_value=0.0, step=10.0, value=fact_amount(facts, "loyer_mensuel"), key=f"{prefix}_rent2")
        if st.button("Calculer", key=f"{prefix}_go4", type="primary"):
            log("tool_used", tool="calc_depot")
            _show(calculators.deposit_return(keys, conforming, rent))


# --------------------------------------------------------------------------
# Courriers
# --------------------------------------------------------------------------

# Champs des courriers pré-remplis à partir des faits du dossier.
LETTER_PREFILL = {
    "retractation": {"date_contrat": "date_contrat", "objet": "objet"},
    "remboursement": {"montant": "montant_litige", "objet": "objet"},
    "depot_garantie": {"date_cles": "date_remise_cles", "montant": "montant_depot"},
}


def render_letters(log: Callable, template: str | None = None, facts: dict | None = None,
                   prefix: str = "a_letter") -> None:
    st.write("Complétez les champs, puis téléchargez votre courrier. Rien n'est enregistré.")
    st.caption("⚖️ " + letters.DISCLAIMER)
    if template is None:
        key = st.selectbox("Modèle", list(letters.TEMPLATES),
                           format_func=lambda k: letters.TEMPLATES[k].title, key=f"{prefix}_tpl")
    else:
        key = template
    tpl = letters.TEMPLATES[key]
    prefill = {field: (facts or {}).get(fact, "") for field, fact in LETTER_PREFILL.get(key, {}).items()}
    st.caption(f"Quand l'utiliser : {tpl.when}")

    values = {}
    for f in tpl.fields:
        widget = st.text_area if f.multiline else st.text_input
        values[f.key] = widget(f.label, key=f"{prefix}_{key}_{f.key}", help=f.help or None,
                               value=prefill.get(f.key, ""), max_chars=1500 if f.multiline else 200)

    today = calculators.fr_date(date.today()).split(" ", 1)[1]
    text = letters.render_text(tpl, values, today)
    missing = letters.missing_fields(tpl, values)
    if missing:
        st.caption("À compléter : " + ", ".join(missing))
    with st.expander("Aperçu du courrier", expanded=not missing):
        st.text(text)
    c1, c2 = st.columns(2)
    if c1.download_button("⬇️ Word (.docx)", data=letters.render_docx(text),
                          file_name=f"courrier-{key}.docx", use_container_width=True, key=f"{prefix}_{key}_docx",
                          mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"):
        log("tool_used", tool=f"letter_{key}")
    if c2.download_button("⬇️ Texte (.txt)", data=(text + "\n\n---\n" + letters.DISCLAIMER).encode("utf-8"),
                          file_name=f"courrier-{key}.txt", mime="text/plain", use_container_width=True,
                          key=f"{prefix}_{key}_txt"):
        log("tool_used", tool=f"letter_{key}")
    st.caption(letters.SENDING_TIP)


# --------------------------------------------------------------------------
# Aide près de chez vous
# --------------------------------------------------------------------------

@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _cached_help(department_postcode: str):
    places, ok = nearby.find_help(department_postcode)
    return [p.__dict__ for p in places], ok


def render_nearby(log: Callable, prefix: str = "a_nearby") -> None:
    st.write("Des lieux où un professionnel du droit vous reçoit gratuitement, dans votre "
             "département. Source : annuaire officiel de l'administration (service-public.fr).")
    with st.form(f"{prefix}_form"):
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
