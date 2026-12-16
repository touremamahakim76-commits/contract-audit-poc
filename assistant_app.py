"""
Assistant juridique PUBLIC — information générale et orientation.

    streamlit run assistant_app.py

Parcours :
    1. Consentement + transparence IA (legal_gate, compliance)
    2. Cadrage de la situation (triage) — détection des urgences
    3. Orientation : critique → numéros d'urgence, IA bloquée
                     urgent   → professionnel d'abord, IA après confirmation
                     hors périmètre → orientation seule
    4. Assistant : analyse d'un contrat + questions sur ce contrat (V1),
                   questions générales ancrées sur Légifrance (V2)

Aucun compte : protection par quotas (usage_limits). Aucune conversation ni
aucun contrat n'est écrit sur disque ; le journal ne contient que des
métadonnées (IP hachée, type d'événement).

Les versions existantes ne changent pas de rôle : app.py (outil pro avec
comptes) et demo_app.py (démo commerciale).
"""

import os
import time

import streamlit as st
from dotenv import load_dotenv

import audit_log
import compliance
import contract_type_detector
import environment_view
import guide
import legal_gate
import quality_filter
import security
import triage
import ui_theme
import usage_limits
from analyzer import CONTRACT_TYPES, AnalyzerError, ContractAnalyzer
from chat_assistant import ChatAssistant, ChatContext, ChatError, analysis_summary_for_chat
from legifrance import LegifranceClient
from pdf_processor import PDFProcessingError, extract_text_from_pdf
from security import SecurityError

load_dotenv()

st.set_page_config(page_title="Assistant juridique", page_icon="⚖️", layout="centered")

PUBLIC_MAX_PDF_BYTES = 5 * 1024 * 1024
PUBLIC_MAX_PAGES = 15

RISK_EMOJI = {"Élevé": "🔴", "Moyen": "🟡", "Faible": "🟢"}
CONFIDENCE_LABEL = {
    "haute": "🟢 Confiance haute",
    "moyenne": "🟡 Confiance moyenne",
    "faible": "🔴 Confiance faible — à vérifier absolument",
}
CONTRACT_TYPE_KEYS = list(CONTRACT_TYPES.keys())

# Toutes les clés de session de l'assistant commencent par "a_" : un seul
# préfixe à effacer lors d'une réinitialisation ou d'une expiration.
_PREFIX = "a_"


# --------------------------------------------------------------------------
# Session
# --------------------------------------------------------------------------

def reset_session(keep_consent: bool = True) -> None:
    for key in [k for k in st.session_state if k.startswith(_PREFIX)]:
        del st.session_state[key]
    if not keep_consent:
        st.session_state.pop(legal_gate.CONSENT_KEY, None)


def client_hash() -> str:
    ip = None
    try:
        xff = st.context.headers.get("X-Forwarded-For")
        ip = xff.split(",")[0].strip() if xff else st.context.ip_address
    except Exception:
        pass
    return security.hash_ip(ip)


def log(action: str, **fields) -> None:
    audit_log.log_event("public", action, ip=client_hash(), **fields)


@st.cache_resource
def get_legifrance() -> LegifranceClient | None:
    return LegifranceClient.from_env()


def get_assistant() -> ChatAssistant:
    return ChatAssistant(api_key=os.getenv("GEMINI_API_KEY", ""), legifrance=get_legifrance())


# --------------------------------------------------------------------------
# Composants
# --------------------------------------------------------------------------

def render_resources(resources: list[triage.Resource]) -> None:
    for r in resources:
        line = f"**{r.name}**"
        if r.contact:
            line += f" — 📞 {r.contact}"
        st.markdown(line)
        detail = r.description + (f" · [{r.url.removeprefix('https://')}]({r.url})" if r.url else "")
        st.caption(detail)


def render_sidebar() -> None:
    with st.sidebar:
        ui_theme.render_brand()
        compliance.render_ai_badge()
        used = usage_limits.used_today(client_hash())
        st.caption(f"Réponses utilisées aujourd'hui : {used} / {usage_limits.MAX_DAILY_AI_CALLS_PER_CLIENT}")
        st.divider()
        compliance.render_lawyer_button()
        with st.expander("Aide juridique gratuite"):
            render_resources([triage.R["point_justice"], triage.R["service_public"],
                              triage.R["aide_juridictionnelle"]])
        st.divider()
        if st.button("📖 Guide d'utilisation", use_container_width=True):
            st.session_state["a_view"] = "guide"
            st.rerun()
        if st.button("🔄 Recommencer", use_container_width=True):
            reset_session()
            st.rerun()
        if st.button("🔒 Confidentialité et mentions légales", use_container_width=True):
            st.session_state["a_view"] = "privacy"
            st.rerun()


# --------------------------------------------------------------------------
# Étape 2 : cadrage
# --------------------------------------------------------------------------

def render_cadrage() -> None:
    st.title("Décrivez votre situation")
    st.write(
        "Quelques questions pour comprendre votre besoin, repérer une éventuelle "
        "urgence et vous orienter vers le bon interlocuteur. Comptez 1 minute."
    )
    st.info(compliance.POSITIONING)

    with st.form("cadrage"):
        profile = st.radio("Vous êtes", list(triage.PROFILES), format_func=triage.PROFILES.get, horizontal=True)
        domain = st.selectbox("Votre question concerne", list(triage.DOMAINS),
                              format_func=lambda k: triage.DOMAINS[k].label)
        summary = st.text_area(
            "En quelques phrases, que se passe-t-il ?",
            max_chars=triage.MAX_SUMMARY_CHARS,
            placeholder="Ex. : mon bailleur commercial veut augmenter le loyer de 20 % au bout de 3 ans.",
            help="N'indiquez ni nom, ni adresse, ni numéro (sécurité sociale, IBAN…).",
        )
        has_document = st.radio("Avez-vous un contrat ou un document écrit ?", ["Oui", "Non"],
                                index=1, horizontal=True) == "Oui"
        stakes = st.selectbox("Enjeu financier approximatif", list(triage.STAKES), format_func=triage.STAKES.get,
                              index=list(triage.STAKES).index("inconnu"))
        deadline = st.selectbox("Avez-vous reçu un courrier ou un acte avec une date limite ?",
                                list(triage.DEADLINES), format_func=triage.DEADLINES.get)
        st.markdown("**Une de ces situations vous concerne-t-elle ?**")
        flags = [key for key, (label, _, _) in triage.URGENT_FLAGS.items() if st.checkbox(label, key=f"a_flag_{key}")]
        submitted = st.form_submit_button("Continuer", type="primary")

    if not submitted:
        return

    if security.detect_prompt_injection(summary):
        st.error("Votre description contient des formulations non acceptées. Reformulez-la simplement.")
        return

    clean_summary, _ = quality_filter.redact_personal_data(summary)
    situation = triage.Situation(profile, domain, clean_summary, has_document, stakes, deadline, flags)
    result = triage.assess(situation)
    st.session_state["a_situation"] = situation
    st.session_state["a_triage"] = result
    st.session_state["a_step"] = "orientation"
    log("triage_completed", level=result.level, domain=domain, in_scope=result.in_scope)
    st.rerun()


# --------------------------------------------------------------------------
# Étape 3 : orientation
# --------------------------------------------------------------------------

def render_orientation() -> bool:
    """Affiche l'orientation. Retourne True si l'assistant IA peut s'ouvrir."""
    result: triage.TriageResult = st.session_state["a_triage"]

    if result.level == "critique":
        st.error("### ⚠️ Votre situation nécessite une aide humaine immédiate")
        for reason in result.reasons:
            st.markdown(f"- {reason}")
        st.markdown("#### Contactez sans attendre")
        render_resources(result.resources)
        st.caption("L'assistant automatique est désactivé pour ce type de situation : "
                   "il ne pourrait pas vous aider assez vite ni assez sûrement.")
        return False

    if not result.in_scope:
        st.warning("### Cette situation dépasse ce que l'assistant peut traiter")
        for reason in result.reasons:
            st.markdown(f"- {reason}")
        st.markdown("#### Ces interlocuteurs peuvent vous aider, souvent gratuitement")
        render_resources(result.resources)
        compliance.render_lawyer_button()
        return False

    if result.level == "urgent":
        st.warning("### ⏱️ Priorité : contacter un professionnel")
        for reason in result.reasons:
            st.markdown(f"- {reason}")
        st.markdown("Dans votre situation, un délai ou une procédure est en jeu. Un professionnel "
                    "peut agir à temps ; une information générale ne le peut pas.")
        render_resources(result.resources)
        compliance.render_lawyer_button()
        st.divider()
        ack = st.checkbox(
            "J'ai noté qu'il faut contacter un professionnel rapidement. Je souhaite "
            "quand même une information générale en attendant.",
            key="a_ack_urgent",
        )
        return result.ai_allowed_after_ack and ack

    with st.expander("✅ Votre situation peut faire l'objet d'une information générale — "
                     "interlocuteurs utiles", expanded=False):
        render_resources(result.resources)
    return True


# --------------------------------------------------------------------------
# Chat
# --------------------------------------------------------------------------

def render_assistant_message(msg: dict) -> None:
    st.markdown(msg["content"])
    if msg.get("blocked"):
        if msg.get("resources"):
            render_resources(msg["resources"])
        return
    st.caption(CONFIDENCE_LABEL.get(msg.get("confidence", "faible"), ""))
    for w in msg.get("warnings", []):
        st.warning(w, icon="⚠️")
    if msg.get("sources"):
        with st.expander("Sources officielles"):
            for s in msg["sources"]:
                st.markdown(f"- [{s.ref}]({s.url})")
    if msg.get("resources"):
        render_resources(msg["resources"])
    if msg.get("orient"):
        st.info("Pour une réponse adaptée à votre cas, adressez-vous à un professionnel.", icon="👩‍⚖️")
    st.caption(compliance.ANSWER_FOOTER)


def render_chat(key: str, ctx: ChatContext, placeholder: str) -> None:
    history_key = f"a_chat_{key}"
    messages = st.session_state.setdefault(history_key, [])

    for msg in messages:
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.markdown(msg["content"])
            else:
                render_assistant_message(msg)

    question = st.chat_input(placeholder, key=f"a_input_{key}", max_chars=quality_filter.MAX_QUESTION_CHARS)
    if not question:
        return

    pre = quality_filter.precheck_question(question)
    model_history = [
        {"role": m["role"], "content": m.get("model_content", m["content"])} for m in messages
    ]
    messages.append({"role": "user", "content": question, "model_content": pre.text or question})

    if not pre.allowed:
        log("question_blocked", mode=key, kind=pre.kind)
        messages.append({"role": "assistant", "content": pre.message, "blocked": True,
                         "resources": pre.resources})
        st.rerun()

    decision = usage_limits.consume(client_hash())
    if not decision.allowed:
        log("quota_refused", mode=key, reason=decision.reason)
        messages.append({"role": "assistant", "content": decision.message, "blocked": True,
                         "resources": [triage.R["point_justice"]]})
        st.rerun()

    with st.spinner("Recherche dans les textes et rédaction de la réponse…"):
        try:
            response = get_assistant().answer(question, ctx, model_history)
        except ChatError as e:
            log("question_failed", mode=key)
            messages.append({"role": "assistant", "content": str(e), "blocked": True})
            st.rerun()

    log("question_answered", mode=key, confidence=response.confidence,
        regenerated=response.regenerated, sources=len(response.sources), orient=response.orient_professional)
    messages.append({
        "role": "assistant",
        "content": response.text,
        "blocked": response.blocked,
        "confidence": response.confidence,
        "warnings": response.warnings,
        "sources": response.sources,
        "resources": response.resources,
        "orient": response.orient_professional,
    })
    st.rerun()


# --------------------------------------------------------------------------
# Contrat
# --------------------------------------------------------------------------

def extract_public_pdf(uploaded_file) -> str:
    security.sanitize_filename(uploaded_file.name)
    security.check_pdf_size(uploaded_file, PUBLIC_MAX_PDF_BYTES)
    pages = security.inspect_pdf(uploaded_file)
    if pages > PUBLIC_MAX_PAGES:
        raise SecurityError(f"Document trop long ({pages} pages, maximum {PUBLIC_MAX_PAGES}).")
    text = security.sanitize_extracted_text(extract_text_from_pdf(uploaded_file))
    if security.detect_prompt_injection(text):
        raise SecurityError("Le contenu de ce PDF ressemble à une tentative de manipulation de l'outil.")
    return text


def get_public_pdf_text(uploaded_file) -> tuple[str | None, Exception | None]:
    """Extraction mise en cache par fichier : chaque rerun Streamlit ne re-parse pas le PDF."""
    cached = st.session_state.get("a_pdf_cache")
    if cached and cached[0] == uploaded_file.file_id:
        return cached[1], cached[2]
    try:
        entry = (uploaded_file.file_id, extract_public_pdf(uploaded_file), None)
    except (SecurityError, PDFProcessingError) as e:
        entry = (uploaded_file.file_id, None, e)
    st.session_state["a_pdf_cache"] = entry
    return entry[1], entry[2]


def render_contract_tab(situation: triage.Situation) -> None:
    contract = st.session_state.get("a_contract")

    if contract is None:
        st.write("Téléversez votre contrat (PDF, 15 pages maximum) : l'assistant repère les "
                 "clauses sensibles, puis vous pouvez lui poser des questions dessus.")
        if situation.profile == "particulier":
            st.caption("Les grilles d'analyse sont conçues pour des contrats professionnels (bail "
                       "commercial, prestation, confidentialité, CGV). Pour un bail d'habitation, "
                       "l'ADIL de votre département vous conseille gratuitement.")
        uploaded = st.file_uploader("Votre contrat (PDF)", type=["pdf"], key="a_upload")
        if uploaded is None:
            return
        text, error = get_public_pdf_text(uploaded)
        if error is not None:
            log("pdf_rejected", reason=type(error).__name__)
            st.error(str(error))
            return

        detection = contract_type_detector.detect(text)
        contract_type = st.selectbox(
            "Type de contrat", CONTRACT_TYPE_KEYS, format_func=lambda k: CONTRACT_TYPES[k]["label"],
            index=CONTRACT_TYPE_KEYS.index(detection.contract_type),
        )
        if not st.button("Analyser le contrat", type="primary"):
            return
        decision = usage_limits.consume(client_hash())
        if not decision.allowed:
            st.error(decision.message)
            return
        with st.spinner("Analyse du contrat (environ 30 secondes)…"):
            try:
                result = ContractAnalyzer(api_key=os.getenv("GEMINI_API_KEY", "")).analyze(
                    text, depth="rapide", contract_type=contract_type
                )
            except AnalyzerError as e:
                log("analysis_failed", reason=type(e).__name__)
                st.error(f"L'analyse a échoué : {e}")
                return
        log("analysis_completed", contract_type=contract_type, score=result.get("score_risque_global"))
        st.session_state["a_contract"] = {
            "filename": uploaded.name, "type": contract_type, "text": text, "result": result,
        }
        st.session_state.pop("a_pdf_cache", None)
        st.rerun()

    result = contract["result"]
    score = result.get("score_risque_global", "?")
    st.markdown(f"**{contract['filename']}** — {CONTRACT_TYPES[contract['type']]['label']}")
    st.metric("Niveau de vigilance global", f"{RISK_EMOJI.get(score, '⚪')} {score}")
    st.write(result.get("synthese", ""))
    with st.expander("Points contrôlés"):
        for c in result.get("clauses", []):
            statut = "trouvée" if c.get("clause_trouvee", True) else "absente"
            st.markdown(f"{RISK_EMOJI.get(c.get('niveau_risque'), '⚪')} **{c.get('nom')}** — "
                        f"{c.get('niveau_risque')} ({statut})")
    environment_view.render_environment(result)
    st.caption("Le contrat reste en mémoire pendant votre session pour répondre à vos questions, "
               "puis il est effacé. Il n'est jamais enregistré sur disque.")
    if st.button("Changer de contrat"):
        st.session_state.pop("a_contract", None)
        st.session_state.pop("a_chat_contrat", None)
        st.rerun()

    st.divider()
    st.subheader("Questions sur ce contrat")
    ctx = ChatContext(
        mode="contrat",
        situation=triage.situation_context(situation),
        document_text=contract["text"],
        contract_type=contract["type"],
        analysis_summary=analysis_summary_for_chat(result),
    )
    render_chat("contrat", ctx, "Ex. : que se passe-t-il si je veux résilier avant la fin ?")


def render_general_tab(situation: triage.Situation) -> None:
    if get_legifrance() is None:
        st.caption("Mode limité : les textes officiels ne sont pas connectés, l'assistant répond "
                   "sans citer d'article de loi.")
    ctx = ChatContext(mode="general", situation=triage.situation_context(situation))
    render_chat("general", ctx, "Posez votre question juridique…")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main() -> None:
    ui_theme.apply_theme()
    now = time.time()
    if security.is_session_expired(st.session_state.get("_last_activity"), now):
        reset_session(keep_consent=False)
        st.session_state["_expired_notice"] = True
    st.session_state["_last_activity"] = now

    if not compliance.enforce_deployment_compliance():
        return
    if not st.session_state.get(legal_gate.CONSENT_KEY):
        ui_theme.render_brand()
    if not legal_gate.require_consent():
        return
    if st.session_state.pop("_expired_notice", False):
        st.info("Session expirée après 30 minutes d'inactivité : vos données ont été effacées.")

    render_sidebar()

    if st.session_state.get("a_view") == "privacy":
        if st.button("← Retour"):
            st.session_state.pop("a_view")
            st.rerun()
        compliance.render_privacy_page()
        return
    if st.session_state.get("a_view") == "guide":
        guide.render_guide(intro=False)
        return
    if not st.session_state.get(guide.GUIDE_SEEN_KEY):
        guide.render_guide(intro=True)
        return

    if not os.getenv("GEMINI_API_KEY"):
        st.error("Le service n'est pas configuré (clé API manquante). Contactez l'éditeur.")
        return

    st.caption(compliance.AI_DISCLOSURE)

    if st.session_state.get("a_step") != "orientation":
        render_cadrage()
        return

    situation: triage.Situation = st.session_state["a_situation"]
    if not render_orientation():
        return

    st.title("Votre assistant")
    if situation.has_document:
        tab_contract, tab_general = st.tabs(["📄 Mon contrat", "💬 Question générale"])
    else:
        tab_general, tab_contract = st.tabs(["💬 Question générale", "📄 Analyser un contrat"])
    with tab_contract:
        render_contract_tab(situation)
    with tab_general:
        render_general_tab(situation)


if __name__ == "__main__":
    main()
