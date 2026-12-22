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

import hmac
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
import photo_ocr
import quality_filter
import recap
import security
import stats
import tools_view
import triage
import ui_theme
from ui_theme import esc, icon
import usage_limits
from analyzer import CONTRACT_TYPES, AnalyzerError, ContractAnalyzer
from chat_assistant import (ACTIONS, FACT_KEYS, LANGUAGES, ChatAssistant, ChatContext, ChatError,
                            analysis_summary_for_chat)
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
PRIVATE_TYPES = ("bail_habitation", "contrat_travail", "devis_travaux", "cgv_cgu", "general")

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
        if st.session_state.get("a_situation") is not None:
            with st.expander("🗂️ Mon dossier", expanded=bool(st.session_state.get("a_facts"))):
                render_dossier()
        with st.expander("⚙️ Préférences"):
            st.toggle("Facile à lire", key="a_easy",
                      help="Phrases courtes, mots simples, termes juridiques expliqués.")
            lang = st.selectbox("Langue des réponses", list(LANGUAGES), format_func=LANGUAGES.get,
                                key="a_lang")
            if lang != "fr":
                st.caption("La détection des situations urgentes fonctionne mieux si vous décrivez "
                           "votre situation en français.")
        st.divider()
        compliance.render_lawyer_button()
        with st.expander("Aide juridique gratuite"):
            render_resources([triage.R["point_justice"], triage.R["service_public"],
                              triage.R["aide_juridictionnelle"]])
        st.divider()
        if st.button("📖 Guide d'utilisation", use_container_width=True):
            st.session_state["a_view"] = "guide"
            st.rerun()
        if st.button("🏠 Accueil · nouvelle question", use_container_width=True, key="a_home_side",
                     help="Revenir à l'accueil. La conversation en cours est effacée."):
            go_home()
        if st.button("🔒 Confidentialité et mentions légales", use_container_width=True):
            st.session_state["a_view"] = "privacy"
            st.rerun()


def render_dossier() -> None:
    """Faits retenus pendant la session (jamais conservés) + fiche récapitulative."""
    facts = st.session_state.get("a_facts", {})
    if facts:
        for k, v in facts.items():
            st.markdown(f"**{FACT_KEYS.get(k, k)}** : {v}")
        st.caption("Retenu pendant la session pour remplir vos courriers et calculs, puis effacé.")
        if st.button("Effacer ces informations", key="a_facts_clear"):
            st.session_state.pop("a_facts", None)
            st.rerun()
    else:
        st.caption("Les dates et montants que vous donnez à l'assistant apparaîtront ici.")
    render_recap_download()


def render_recap_download() -> None:
    """Fiche PDF de la session : générée à la demande, jamais conservée."""
    situation = st.session_state.get("a_situation")
    if situation is None:
        return
    triage_result = st.session_state.get("a_triage")
    contract = st.session_state.get("a_contract")
    pdf = recap.build_recap_pdf(
        situation_text=triage.situation_context(situation),
        level=getattr(triage_result, "level", "normal"),
        resources=getattr(triage_result, "resources", []),
        analysis=contract["result"] if contract else None,
        contract_label=CONTRACT_TYPES[contract["type"]]["label"] if contract else "",
        conversations={k: st.session_state.get(f"a_chat_{k}", []) for k in ("general", "contrat")},
        facts={FACT_KEYS.get(k, k): v for k, v in st.session_state.get("a_facts", {}).items()},
        partner_name=ui_theme.partner()["name"],
    )
    if st.download_button("📄 Télécharger ma fiche récapitulative", data=pdf,
                          file_name="fiche-recapitulative.pdf", mime="application/pdf",
                          use_container_width=True,
                          help="Votre situation, l'orientation et les réponses, à montrer à un "
                               "professionnel. Le fichier n'est pas conservé par le service."):
        log("tool_used", tool="recap_pdf")


# --------------------------------------------------------------------------
# Étape 2 : cadrage
# --------------------------------------------------------------------------

def go_home() -> None:
    """Retour à l'accueil : efface la session en cours (jamais conservée)."""
    reset_session()
    st.session_state.pop(guide.GUIDE_SEEN_KEY, None)
    st.rerun()


def render_cadrage() -> None:
    if st.button("← Accueil", key="a_home_top"):
        go_home()
    st.title("Décrivez votre situation")
    st.write(
        "Quelques questions pour comprendre votre besoin, repérer une éventuelle "
        "urgence et vous orienter vers le bon interlocuteur. Comptez 1 minute."
    )
    st.info(compliance.POSITIONING)

    with st.form("cadrage"):
        profile = st.radio("Vous êtes", list(triage.PROFILES), format_func=triage.PROFILES.get, horizontal=True)
        domains = list(triage.DOMAINS)
        prefill_domain = st.session_state.get(guide.PREFILL_DOMAIN_KEY)
        domain = st.selectbox("Votre question concerne", domains,
                              index=domains.index(prefill_domain) if prefill_domain in domains else 0,
                              format_func=lambda k: triage.DOMAINS[k].label)
        summary = st.text_area(
            "En quelques phrases, que se passe-t-il ?",
            value=st.session_state.get(guide.PREFILL_SUMMARY_KEY, ""),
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
        with st.expander("📍 Trouver une aide gratuite près de chez moi"):
            tools_view.render_nearby(log)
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

@st.dialog("Agir maintenant", width="large")
def tool_dialog(action: str) -> None:
    """Outil ouvert depuis une solution, pré-rempli avec le dossier de la session."""
    facts = st.session_state.get("a_facts", {})
    st.markdown(f"#### {ACTIONS.get(action, 'Outil')}")
    if action.startswith("courrier_"):
        tools_view.render_letters(log, template=action.removeprefix("courrier_"), facts=facts,
                                  prefix="a_dlg_letter")
    elif action.startswith("calcul_"):
        tools_view.render_calculators(log, choice=action.removeprefix("calcul_"), facts=facts,
                                      prefix="a_dlg_calc")
    else:
        tools_view.render_nearby(log, prefix="a_dlg_nearby")


def _solution_html(n: int, sol: dict) -> str:
    tags = "".join(f'<span class="aj-tag">{esc(t)}</span>' for t in (sol.get("cout"), sol.get("delai")) if t)
    if sol.get("base_legale"):
        ref = esc(sol["base_legale"])
        law = f'<a href="{esc(sol["url"])}" target="_blank">{ref}</a>' if sol.get("url") else ref
        tags += f'<span class="aj-tag law">📜 {law}</span>'
    return (
        f'<div class="aj-sol"><div class="aj-sol-head"><span class="aj-sol-num">0{n}</span>'
        f'<h6>{esc(sol.get("titre", ""))}</h6></div><p>{esc(sol.get("explication", ""))}</p>'
        f'<div class="aj-tags">{tags}</div></div>'
    )


def render_assistant_message(msg: dict, feedback_key: str | None = None, mode: str = "") -> None:
    if msg.get("blocked"):
        st.markdown(msg["content"])
        if msg.get("resources"):
            render_resources(msg["resources"])
        return

    if msg.get("summary"):
        st.html(f'<p class="aj-lead">{esc(msg["summary"])}</p>')
    if msg.get("clarifying"):
        st.html(f'<div class="aj-ask">{icon("message", 18)}<span><b>Pour être plus précis :</b> '
                f'{esc(msg["clarifying"])}</span></div>')
    st.markdown(msg.get("text", msg["content"]))
    for w in msg.get("warnings", []):
        st.warning(w, icon="⚠️")

    sources = msg.get("sources") or []
    if sources:
        with st.expander(f"📜 Ce que dit la loi — {len(sources)} texte{'s' if len(sources) > 1 else ''} officiel"
                         f"{'s' if len(sources) > 1 else ''}"):
            for src in sources:
                excerpt = src.text[:600] + ("…" if len(src.text) > 600 else "")
                st.html(f'<div class="aj-quote">« {esc(excerpt)} »<small><a href="{esc(src.url)}" '
                        f'target="_blank">{esc(src.ref)}</a> — version en vigueur, Légifrance</small></div>')

    solutions = msg.get("solutions") or []
    if solutions:
        st.markdown("**Vos solutions possibles**")
        for j, sol in enumerate(solutions, start=1):
            st.html(_solution_html(j, sol))
            action = sol.get("action", "aucune")
            if feedback_key and action in ACTIONS:
                if st.button(ACTIONS[action], key=f"{feedback_key}_act_{j}", icon=":material/bolt:"):
                    log("tool_opened", tool=action, mode=mode)
                    tool_dialog(action)
    if msg.get("next_step"):
        st.html(f'<div class="aj-next">{icon("arrow", 18)}<span><b>Prochaine étape :</b> '
                f'{esc(msg["next_step"])}</span></div>')

    if msg.get("orient"):
        st.info("Pour une réponse adaptée à votre cas, adressez-vous à un professionnel.", icon="👩‍⚖️")
    if msg.get("resources"):
        with st.expander("Qui peut vous aider"):
            render_resources(msg["resources"])

    spoken = " ".join(x for x in (msg.get("summary"), msg.get("text", msg["content"]), msg.get("next_step")) if x)
    ui_theme.listen_button(spoken, msg.get("language", "fr"))
    st.caption(CONFIDENCE_LABEL.get(msg.get("confidence", "faible"), "") + " · " + compliance.ANSWER_FOOTER)
    if feedback_key:
        render_feedback(msg, feedback_key, mode)


def render_feedback(msg: dict, key: str, mode: str) -> None:
    """👍/👎 anonyme : seuls le mode, l'avis et le niveau de confiance sont journalisés."""
    if msg.get("feedback"):
        st.caption("Merci pour votre avis." if msg["feedback"] == "up" else
                   "Merci : votre avis nous aide à améliorer l'assistant.")
        return
    st.caption("Cette réponse vous a-t-elle aidé ?")
    value = st.feedback("thumbs", key=key)
    if value is not None:
        msg["feedback"] = "up" if value == 1 else "down"
        log("answer_feedback", mode=mode, value=msg["feedback"], confidence=msg.get("confidence", "?"))
        st.rerun()


def render_chat(key: str, ctx: ChatContext, placeholder: str) -> None:
    history_key = f"a_chat_{key}"
    messages = st.session_state.setdefault(history_key, [])

    for i, msg in enumerate(messages):
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.markdown(msg["content"])
            else:
                render_assistant_message(msg, None if msg.get("blocked") else f"a_fb_{key}_{i}", key)

    question = st.chat_input(placeholder, key=f"a_input_{key}", max_chars=quality_filter.MAX_QUESTION_CHARS)
    if not question and key == "general":
        # Exemple choisi sur l'accueil : posé automatiquement une fois.
        question = st.session_state.pop(guide.PENDING_QUESTION_KEY, None)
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

    log("question_answered", mode=key, confidence=response.confidence, solutions=len(response.solutions),
        regenerated=response.regenerated, sources=len(response.sources), orient=response.orient_professional)
    if response.facts:
        st.session_state.setdefault("a_facts", {}).update(response.facts)
    messages.append({
        "role": "assistant",
        "content": "\n\n".join(x for x in (response.summary, response.text) if x),
        "text": response.text,
        "summary": response.summary,
        "clarifying": response.clarifying,
        "solutions": response.solutions,
        "next_step": response.next_step,
        "blocked": response.blocked,
        "confidence": response.confidence,
        "warnings": response.warnings,
        "sources": response.sources,
        "resources": response.resources,
        "orient": response.orient_professional,
        "language": ctx.language,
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


def render_photo_input() -> tuple[str | None, str]:
    """Photos → texte via Gemini (1 crédit), contrôlé comme un PDF. Mis en cache en session."""
    cached = st.session_state.get("a_photo_text")
    if cached:
        st.success(f"Texte lu sur {cached[1]}.", icon="📷")
        with st.expander("Vérifier le texte lu"):
            st.text(cached[0][:5000])
        if st.button("Reprendre d'autres photos"):
            st.session_state.pop("a_photo_text")
            st.rerun()
        return cached[0], cached[1]

    st.caption(f"Jusqu'à {photo_ocr.MAX_IMAGES} photos (JPEG, PNG, WebP), dans l'ordre des pages. "
               "Photographiez chaque page bien à plat et en pleine lumière. La lecture utilise "
               "1 réponse de votre quota du jour.")
    photos = st.file_uploader("Photos du contrat", type=["jpg", "jpeg", "png", "webp"],
                              accept_multiple_files=True, key="a_photos")
    if not photos or not st.button("Lire les photos", type="primary"):
        return None, ""
    decision = usage_limits.consume(client_hash())
    if not decision.allowed:
        st.error(decision.message)
        return None, ""
    images = []
    for f in photos:
        security.sanitize_filename(f.name)
        mime = "image/jpeg" if f.type in ("image/jpg", "image/pjpeg") else f.type
        images.append((f.getvalue(), mime))
    with st.spinner("Lecture des photos…"):
        try:
            text = photo_ocr.transcribe(images, api_key=os.getenv("GEMINI_API_KEY", ""))
            text = security.sanitize_extracted_text(text)
            if security.detect_prompt_injection(text):
                raise SecurityError("Le contenu de ces photos ressemble à une tentative de manipulation de l'outil.")
        except (photo_ocr.PhotoError, SecurityError) as e:
            log("photo_rejected", reason=type(e).__name__)
            st.error(str(e))
            return None, ""
    label = f"{len(images)} photo{'s' if len(images) > 1 else ''}"
    log("photo_transcribed", pages=len(images))
    st.session_state["a_photo_text"] = (text, label)
    st.rerun()
    return None, ""  # pragma: no cover (st.rerun interrompt l'exécution)


def render_contract_tab(situation: triage.Situation) -> None:
    contract = st.session_state.get("a_contract")

    if contract is None:
        st.write("Envoyez votre contrat (PDF ou photos) : l'assistant repère les clauses "
                 "sensibles, puis vous pouvez lui poser des questions dessus.")
        if situation.profile == "particulier":
            st.caption("Grilles disponibles pour vous : bail d'habitation, contrat de travail, "
                       "devis de travaux, conditions générales de vente. Pour un conseil "
                       "personnalisé sur un logement, l'ADIL de votre département est gratuite.")
        source = st.radio("Format", ["PDF", "Photos du document"], horizontal=True, key="a_source")
        if source == "PDF":
            uploaded = st.file_uploader("Votre contrat (PDF)", type=["pdf"], key="a_upload")
            if uploaded is None:
                return
            filename = uploaded.name
            text, error = get_public_pdf_text(uploaded)
            if error is not None:
                log("pdf_rejected", reason=type(error).__name__)
                st.error(str(error))
                return
        else:
            text, filename = render_photo_input()
            if text is None:
                return

        detection = contract_type_detector.detect(text)
        keys = CONTRACT_TYPE_KEYS
        if situation.profile == "particulier":
            keys = [k for k in CONTRACT_TYPE_KEYS if k in PRIVATE_TYPES] + \
                   [k for k in CONTRACT_TYPE_KEYS if k not in PRIVATE_TYPES]
        contract_type = st.selectbox(
            "Type de contrat", keys, format_func=lambda k: CONTRACT_TYPES[k]["label"],
            index=keys.index(detection.contract_type),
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
            "filename": filename, "type": contract_type, "text": text, "result": result,
        }
        st.session_state.pop("a_pdf_cache", None)
        st.session_state.pop("a_photo_text", None)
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
        **reading_prefs(),
    )
    render_chat("contrat", ctx, "Ex. : que se passe-t-il si je veux résilier avant la fin ?")


TOOLS = {"calc": "🧮 Calculs", "letters": "✉️ Courriers", "nearby": "📍 Aide près de chez moi"}


def render_tools_tab() -> None:
    choice = st.segmented_control("Outil", list(TOOLS), format_func=TOOLS.get, default="calc",
                                  key="a_tool_choice", label_visibility="collapsed")
    facts = st.session_state.get("a_facts", {})
    if choice == "letters":
        tools_view.render_letters(log, facts=facts)
    elif choice == "nearby":
        tools_view.render_nearby(log)
    else:
        tools_view.render_calculators(log, facts=facts)


def reading_prefs() -> dict:
    return {"easy_read": bool(st.session_state.get("a_easy")), "language": st.session_state.get("a_lang", "fr")}


def render_general_tab(situation: triage.Situation) -> None:
    if get_legifrance() is None:
        st.caption("Mode limité : les textes officiels ne sont pas connectés, l'assistant répond "
                   "sans citer d'article de loi.")
    ctx = ChatContext(mode="general", situation=triage.situation_context(situation), **reading_prefs())
    render_chat("general", ctx, "Posez votre question juridique…")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def stats_requested() -> bool:
    """Page de statistiques : ?stats=<STATS_TOKEN>. Désactivée si la variable est absente."""
    token = os.getenv("STATS_TOKEN", "")
    given = st.query_params.get("stats", "")
    return bool(token) and len(token) >= 16 and hmac.compare_digest(given.encode(), token.encode())


def render_stats_page() -> None:
    st.title("Statistiques d'usage (anonymes)")
    st.caption("Calculées depuis le journal du serveur : aucune question, réponse ni contrat. "
               "Sur l'hébergement gratuit, le journal repart de zéro à chaque redémarrage.")
    summary = stats.summarize(stats.read_logs())
    c1, c2, c3 = st.columns(3)
    c1.metric("Visiteurs distincts", summary.unique_clients)
    c2.metric("Réponses données", summary.events.get("question_answered", 0))
    c3.metric("Réponses jugées utiles", f"{summary.satisfaction} %" if summary.satisfaction is not None else "—")
    st.code(stats.format_summary(summary), language=None)


def main() -> None:
    ui_theme.apply_theme()
    if stats_requested():
        render_stats_page()
        return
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
    order = ["contract", "general"] if situation.has_document else ["general", "contract"]
    labels = {"general": "💬 Assistant", "contract": "📄 Document"}
    tabs = dict(zip(order + ["tools"], st.tabs([labels[k] for k in order] + ["🧰 Outils"])))
    with tabs["general"]:
        render_general_tab(situation)
    with tabs["contract"]:
        render_contract_tab(situation)
    with tabs["tools"]:
        render_tools_tab()


if __name__ == "__main__":
    main()
