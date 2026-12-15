"""
Audit Automatique de Contrats B2B — Interface Streamlit.

Application protégée par authentification individuelle (comptes gérés via
manage_users.py). Un utilisateur authentifié téléverse un contrat PDF, le
fait analyser par Gemini (Google) selon un playbook de risque, et consulte
les résultats (synthèse, tableau des risques, reformulations proposées)
dans une interface à onglets.

La clé API Gemini est configurée uniquement côté serveur (variable
d'environnement GEMINI_API_KEY) — les utilisateurs n'ont jamais à la
connaître ni à la manipuler.
"""

import os
import time
from pathlib import Path

import streamlit as st
import yaml
from dotenv import load_dotenv
from yaml.loader import SafeLoader

import streamlit_authenticator as stauth

import audit_log
import contract_type_detector
import docx_generator
import environment_view
import legal_gate
import rate_limiter
import report_generator
import security
from pdf_processor import PDFProcessingError, extract_text_from_pdf
from security import SecurityError
from analyzer import AnalyzerError, ContractAnalyzer, CONTRACT_TYPES, DEFAULT_CONTRACT_TYPE
from chat_assistant import ChatAssistant, ChatContext, ChatError, analysis_summary_for_chat
from legifrance import LegifranceClient

CONTRACT_TYPE_KEYS = list(CONTRACT_TYPES.keys())
CONTRACT_TYPE_LABELS = {key: data["label"] for key, data in CONTRACT_TYPES.items()}

load_dotenv()

AUTH_CONFIG_PATH = Path(__file__).parent / "auth_config.yaml"
HISTORY_DISPLAY_COUNT = 5

st.set_page_config(
    page_title="Audit de Contrats B2B",
    page_icon="⚖️",
    layout="wide",
)

# Logo de cabinet personnalisable : définir FIRM_LOGO_PATH dans .env pour
# afficher un logo (image locale ou URL) en haut de la sidebar. Sans cette
# variable, l'application reste utilisable normalement (pas de logo affiché).
_logo_path = os.getenv("FIRM_LOGO_PATH", "")
if _logo_path and (_logo_path.startswith("http") or Path(_logo_path).exists()):
    st.logo(_logo_path)

# Petites retouches CSS pour un meilleur rendu sur mobile — vient en plus,
# pas à la place, du responsive natif de Streamlit (sidebar en menu
# rétractable, colonnes qui s'empilent automatiquement sur petit écran).
st.markdown(
    """
    <style>
    @media (max-width: 640px) {
        .block-container {
            padding-top: 1.5rem;
            padding-left: 1rem;
            padding-right: 1rem;
        }
        [data-testid="stMetricValue"] { font-size: 1.4rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

RISK_EMOJI = {
    "Élevé": "🔴",
    "Moyen": "🟡",
    "Faible": "🟢",
}


def load_authenticator() -> stauth.Authenticate | None:
    """
    Charge la configuration des comptes utilisateurs et construit
    l'authenticator. Retourne None si le fichier n'existe pas encore
    (première installation, comptes pas encore créés).
    """
    if not AUTH_CONFIG_PATH.exists():
        return None

    with open(AUTH_CONFIG_PATH, encoding="utf-8") as f:
        config = yaml.load(f, Loader=SafeLoader)

    # On passe le CHEMIN du yaml (et non le dict) comme source des
    # identifiants : streamlit-authenticator persiste alors automatiquement
    # le compteur `failed_login_attempts` dans le fichier, ce qui rend la
    # limite de tentatives efficace d'un rerun à l'autre.
    return stauth.Authenticate(
        str(AUTH_CONFIG_PATH),
        config["cookie"]["name"],
        config["cookie"]["key"],
        config["cookie"]["expiry_days"],
    )


def client_ip_hash() -> str:
    """
    Retourne l'IP du client hachée (jamais en clair) pour la journalisation.
    Voir security.hash_ip. L'IP réelle vient de l'en-tête X-Forwarded-For
    (derrière un reverse proxy) ou de st.context.ip_address.
    """
    ip = None
    try:
        xff = st.context.headers.get("X-Forwarded-For")
        ip = xff.split(",")[0].strip() if xff else st.context.ip_address
    except Exception:
        pass
    return security.hash_ip(ip)


def render_sidebar(username: str) -> str:
    """Affiche la sidebar de configuration et retourne le niveau d'analyse choisi."""
    with st.sidebar:
        st.header("Configuration")
        st.caption(f"Connecté en tant que **{username}**")

        depth = st.radio(
            "Niveau d'analyse",
            options=["Rapide", "Approfondi"],
            index=0,
            help=(
                "**Rapide (~30s)** : les 6 clauses du playbook, sans détail, "
                "synthèse en 3 phrases.\n\n"
                "**Approfondi (~2-3 min)** : clause par clause, détection des "
                "clauses standards absentes, reformulations complètes, repères "
                "de pratique juridique française, score pondéré, export Word."
            ),
        )

        st.divider()
        st.subheader("Playbooks de contrôle")
        st.caption("Le type de contrat est détecté automatiquement à l'upload (modifiable).")
        for key, data in CONTRACT_TYPES.items():
            with st.expander(data["label"]):
                for item in data["playbook"].values():
                    st.markdown(f"**{item['display']}** : {item['rule']}")

        st.divider()
        st.subheader("Historique récent")
        results_store = st.session_state.get("analysis_results", {})
        if not results_store:
            st.caption("Aucune analyse effectuée pour l'instant.")
        else:
            recent_items = list(results_store.items())[-HISTORY_DISPLAY_COUNT:][::-1]
            for filename, past_result in recent_items:
                score = past_result.get("score_risque_global", "Inconnu")
                emoji = RISK_EMOJI.get(score, "⚪")
                if st.button(
                    f"{emoji} {filename}",
                    key=f"history_{filename}",
                    use_container_width=True,
                ):
                    st.session_state["selected_filename"] = filename

    return depth.lower()


def is_approfondi_result(result: dict) -> bool:
    """Distingue un résultat APPROFONDI_SCHEMA d'un résultat RAPIDE_SCHEMA."""
    return "clauses_standards" in result


def render_synthese(result: dict) -> None:
    st.subheader("Fiche de synthèse")

    contract_type_label = result.get("contract_type_label")
    if contract_type_label:
        st.caption(f"Playbook appliqué : **{contract_type_label}**")

    score = result.get("score_risque_global", "Inconnu")
    emoji = RISK_EMOJI.get(score, "⚪")

    if is_approfondi_result(result):
        col1, col2 = st.columns(2)
        col1.metric("Score de risque global", f"{emoji} {score}")
        score_pondere = result.get("score_pondere")
        if score_pondere is not None:
            col2.metric("Score de risque pondéré", f"{score_pondere} / 100")
    else:
        st.metric("Score de risque global", f"{emoji} {score}")

    st.write(result.get("synthese", "Aucune synthèse disponible."))


def render_tableau_risques(result: dict) -> None:
    st.subheader("Tableau des risques")

    clauses = result.get("clauses", [])
    if not clauses:
        st.info("Aucune clause analysée.")
        return

    if not is_approfondi_result(result):
        # Mode Rapide : tableau compact, sans détail (pas de texte extrait,
        # pas de problème détaillé) — c'est le principe même du mode rapide.
        for clause in clauses:
            niveau = clause.get("niveau_risque", "Inconnu")
            emoji = RISK_EMOJI.get(niveau, "⚪")
            statut = "trouvée" if clause.get("clause_trouvee") else "absente du contrat"
            col1, col2 = st.columns([3, 2])
            col1.write(f"**{clause.get('nom', 'Clause')}**")
            col2.write(f"{emoji} {niveau} ({statut})")
        st.caption(
            "Mode Rapide : passez en mode Approfondi pour le détail complet "
            "(texte extrait, reformulations, repères juridiques)."
        )
        return

    for clause in clauses:
        niveau = clause.get("niveau_risque", "Inconnu")
        emoji = RISK_EMOJI.get(niveau, "⚪")
        with st.expander(f"{emoji} {clause.get('nom', 'Clause')} — {niveau}"):
            st.markdown("**Texte extrait**")
            st.markdown(f"> {clause.get('texte_extrait') or 'Non trouvé'}")
            st.markdown("**Problème identifié**")
            st.write(clause.get("probleme", "—"))


def render_reformulations(result: dict) -> None:
    st.subheader("Propositions de reformulation")

    if not is_approfondi_result(result):
        st.info(
            "Les propositions de reformulation détaillées sont disponibles "
            "uniquement en mode **Approfondi**. Relancez l'analyse dans ce "
            "mode pour les obtenir."
        )
        return

    clauses_a_risque = [
        c for c in result.get("clauses", [])
        if c.get("niveau_risque") in ("Élevé", "Moyen")
    ]

    if not clauses_a_risque:
        st.success("Aucune clause à risque nécessitant une reformulation.")
        return

    for clause in clauses_a_risque:
        niveau = clause.get("niveau_risque", "Inconnu")
        emoji = RISK_EMOJI.get(niveau, "⚪")
        st.markdown(f"### {emoji} {clause.get('nom', 'Clause')}")
        st.markdown("**Recommandation**")
        st.info(clause.get("recommandation", "Aucune recommandation disponible."))
        st.markdown("**Reformulation complète proposée**")
        st.code(clause.get("reformulation_complete", ""), language=None)
        with st.expander("Repère de pratique juridique française"):
            st.write(clause.get("reference_juridique", "—"))
            st.caption("Repère général généré par IA — à vérifier par un juriste.")
        st.divider()


def render_analyse_etendue(result: dict) -> None:
    """Clauses standards absentes + autres clauses détectées (mode Approfondi uniquement)."""
    st.subheader("Clauses standards généralement attendues")
    clauses_standards = result.get("clauses_standards", [])
    if not clauses_standards:
        st.info("Aucune clause standard vérifiée.")
    else:
        for clause in clauses_standards:
            presente = clause.get("presente")
            emoji = "🟢" if presente else "🟠"
            statut = "Présente" if presente else "Absente"
            with st.expander(f"{emoji} {clause.get('nom', 'Clause')} — {statut}"):
                if presente and clause.get("texte_extrait"):
                    st.markdown("**Texte extrait**")
                    st.markdown(f"> {clause['texte_extrait']}")
                st.markdown("**Observation**")
                st.write(clause.get("observation", "—"))

    st.divider()
    st.subheader("Autres clauses notables détectées")
    clauses_additionnelles = result.get("clauses_additionnelles_detectees", [])
    if not clauses_additionnelles:
        st.info("Aucune clause additionnelle notable détectée.")
        return

    for clause in clauses_additionnelles:
        niveau = clause.get("niveau_risque", "Inconnu")
        emoji = RISK_EMOJI.get(niveau, "⚪")
        with st.expander(f"{emoji} {clause.get('nom', 'Clause')} — {niveau}"):
            st.markdown("**Texte extrait**")
            st.markdown(f"> {clause.get('texte_extrait', '—')}")
            st.markdown("**Observation**")
            st.write(clause.get("observation", "—"))


@st.cache_resource
def get_legifrance() -> LegifranceClient | None:
    return LegifranceClient.from_env()


def render_contract_chat(filename: str, result: dict, username: str, api_key: str) -> None:
    """
    Questions/réponses sur le contrat analysé (chat_assistant, mode "contrat").

    Le texte du contrat est conservé en mémoire de session (``_chat_texts``)
    uniquement pour ce chat ; il est effacé à la déconnexion / expiration,
    comme ``analysis_results``.
    """
    st.subheader("Questions sur ce contrat")
    st.caption(
        "Réponses générées par IA à partir du contrat et des textes officiels "
        "(si Légifrance est configuré). Les références non vérifiées sont signalées."
    )
    text = st.session_state.get("_chat_texts", {}).get(filename)
    if not text:
        st.info("Relancez l'analyse de ce contrat pour pouvoir l'interroger.")
        return

    history = st.session_state.setdefault("_chat_histories", {}).setdefault(filename, [])
    for msg in history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg["role"] == "assistant" and not msg.get("blocked"):
                st.caption(f"Confiance : {msg.get('confidence', 'faible')}")
                for w in msg.get("warnings", []):
                    st.warning(w, icon="⚠️")
                if msg.get("sources"):
                    st.caption("Sources : " + " · ".join(f"[{s.ref}]({s.url})" for s in msg["sources"]))

    question = st.chat_input("Question sur ce contrat…", key=f"chat_input_{filename}")
    if not question:
        return
    if not rate_limiter.is_allowed(username):
        st.error("Limite de requêtes atteinte. Réessayez dans une minute.")
        return

    model_history = [{"role": m["role"], "content": m["content"]} for m in history]
    history.append({"role": "user", "content": question})
    ctx = ChatContext(
        mode="contrat",
        document_text=text,
        contract_type=result.get("_contract_type", ""),
        analysis_summary=analysis_summary_for_chat(result),
    )
    with st.spinner("Rédaction de la réponse…"):
        try:
            response = ChatAssistant(api_key=api_key, legifrance=get_legifrance()).answer(
                question, ctx, model_history
            )
        except ChatError as e:
            history.append({"role": "assistant", "content": str(e), "blocked": True})
            st.rerun()
    audit_log.log_event(
        username, "contract_question", ip=client_ip_hash(),
        confidence=response.confidence, regenerated=response.regenerated,
    )
    history.append({
        "role": "assistant", "content": response.text, "blocked": response.blocked,
        "confidence": response.confidence, "warnings": response.warnings, "sources": response.sources,
    })
    st.rerun()


def get_extracted_text(uploaded_file) -> tuple[str | None, Exception | None]:
    """
    Valide puis extrait le texte d'un PDF, avec mise en cache par fichier
    (session en cours) pour éviter de re-parser à chaque rerun Streamlit
    (l'aperçu de détection de type et les changements d'options en déclenchent).

    Contrôles de sécurité appliqués (via security.py) :
    - nom de fichier (pas de ``..``, caractère nul, caractères shell) ;
    - taille maximale 20 Mo (version complète) ;
    - PDF chiffré / protégé par mot de passe → rejeté ;
    - texte nettoyé (octets nuls, balises de prompt neutralisées) ;
    - contenu ressemblant à une injection de prompt → rejeté.

    Returns:
        (texte_nettoyé, None) en cas de succès, sinon (None, exception).
    """
    cache = st.session_state.setdefault("_text_cache", {})
    key = uploaded_file.file_id
    if key not in cache:
        try:
            security.sanitize_filename(uploaded_file.name)  # noqa: retour ignoré, on veut la levée d'erreur
            security.check_pdf_size(uploaded_file, security.MAX_PDF_BYTES_FULL)
            security.inspect_pdf(uploaded_file)  # rejette chiffré / corrompu
            raw = extract_text_from_pdf(uploaded_file)
            text = security.sanitize_extracted_text(raw)
            if security.detect_prompt_injection(text):
                raise SecurityError(
                    "Le contenu de ce PDF ressemble à une tentative de "
                    "manipulation de l'outil d'analyse. Document rejeté par "
                    "précaution."
                )
            cache[key] = (text, None)
        except (PDFProcessingError, SecurityError) as e:
            cache[key] = (None, e)
    return cache[key]


def _wipe_uploaded_file(uploaded_file) -> None:
    """
    Efface au mieux la copie en mémoire du fichier téléversé après analyse.
    Le PDF n'est de toute façon jamais écrit sur disque.
    """
    try:
        uploaded_file.seek(0)
        uploaded_file.truncate(0)
    except Exception:
        pass


def forget_contract_data(uploaded_file) -> None:
    """
    Supprime toute trace en mémoire du contrat après analyse : tampon du
    fichier + entrée de cache du texte extrait.

    Le résultat conservé (dans ``analysis_results``) peut contenir de courts
    extraits de clauses en mode Approfondi — c'est le livrable attendu ; il
    est effacé à la déconnexion ou à l'expiration de session.
    """
    _wipe_uploaded_file(uploaded_file)
    st.session_state.get("_text_cache", {}).pop(uploaded_file.file_id, None)


def render_contract_type_preview(uploaded_files) -> dict[str, str]:
    """
    Affiche, pour chaque fichier téléversé, le type de contrat détecté
    automatiquement (dès l'upload, avant toute analyse) et un sélecteur
    pour le corriger manuellement. Retourne {nom_fichier: type_choisi}.
    """
    resolved_types: dict[str, str] = {}

    for uploaded_file in uploaded_files:
        filename = uploaded_file.name
        text, extract_error = get_extracted_text(uploaded_file)

        with st.expander(f"📄 {filename}", expanded=False):
            if extract_error is not None:
                st.error(f"Erreur lors de la lecture du PDF : {extract_error}")
                continue

            detection = contract_type_detector.detect(text)

            if detection.confidence == "aucune":
                st.warning(
                    "Type de contrat non détecté automatiquement — "
                    "playbook général appliqué par défaut."
                )
            else:
                st.success(
                    f"Type détecté : **{detection.label}** "
                    f"(confiance : {detection.confidence}) — "
                    f"mots-clés trouvés : {', '.join(detection.matched_keywords)}"
                )

            selected_type = st.selectbox(
                "Type de contrat à appliquer pour l'analyse",
                options=CONTRACT_TYPE_KEYS,
                format_func=lambda k: CONTRACT_TYPE_LABELS[k],
                index=CONTRACT_TYPE_KEYS.index(detection.contract_type),
                key=f"contract_type_override_{uploaded_file.file_id}",
            )
            resolved_types[filename] = selected_type

    return resolved_types


def run_app(username: str) -> None:
    """Contenu principal de l'application, affiché uniquement après authentification."""
    st.title("⚖️ Audit Automatique de Contrats B2B")
    st.caption(
        "Téléversez un bail commercial, contrat de prestation ou NDA au format PDF "
        "pour une analyse automatique des clauses à risque."
    )

    depth = render_sidebar(username)

    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        st.error(
            "Le service d'analyse n'est pas configuré côté serveur "
            "(clé API manquante). Contactez l'administrateur de l'application."
        )
        return

    uploaded_files = st.file_uploader(
        "Glissez-déposez un ou plusieurs contrats PDF ici",
        type=["pdf"],
        accept_multiple_files=True,
    )

    if not uploaded_files:
        st.info("Aucun fichier téléversé pour le moment.")
        return

    st.subheader("Type de contrat détecté")
    resolved_types = render_contract_type_preview(uploaded_files)

    analyze_clicked = st.button("Lancer l'analyse", type="primary")

    if analyze_clicked:
        results_store = st.session_state.setdefault("analysis_results", {})
        skipped: list[str] = []
        ip_hash = client_ip_hash()

        for uploaded_file in uploaded_files:
            filename = uploaded_file.name

            if not rate_limiter.is_allowed(username):
                audit_log.log_event(
                    username, "rate_limited", ip=ip_hash, filename=filename
                )
                skipped.append(filename)
                continue

            contract_type = resolved_types.get(filename, DEFAULT_CONTRACT_TYPE)

            audit_log.log_event(
                username, "analysis_requested",
                ip=ip_hash,
                filename=filename,
                filesize_bytes=getattr(uploaded_file, "size", "?"),
                depth=depth,
                contract_type=contract_type,
            )

            status = st.status(f"Traitement de « {filename} »...", expanded=True)

            status.write("Contrôles de sécurité et extraction du texte...")
            contract_text, extract_error = get_extracted_text(uploaded_file)
            if extract_error is not None:
                audit_log.log_event(
                    username, "pdf_rejected", ip=ip_hash, filename=filename,
                    reason=type(extract_error).__name__,
                )
                status.update(label=f"« {filename} » rejeté", state="error")
                status.error(str(extract_error))
                continue

            progress_bar = status.progress(0.0, text="Analyse par l'IA en cours...")

            def update_progress(done: int, total: int) -> None:
                progress_bar.progress(
                    done / total, text=f"Analyse par l'IA en cours... ({done}/{total} sections)"
                )

            try:
                analyzer = ContractAnalyzer(api_key=api_key)
                result = analyzer.analyze(
                    contract_text,
                    depth=depth,
                    contract_type=contract_type,
                    progress_callback=update_progress,
                )
            except AnalyzerError as e:
                audit_log.log_event(
                    username, "analysis_failed", ip=ip_hash, filename=filename,
                    reason=type(e).__name__,
                )
                forget_contract_data(uploaded_file)
                status.update(label=f"« {filename} » échoué", state="error")
                status.error(f"Erreur lors de l'analyse IA : {e}")
                continue

            result["contract_type_label"] = CONTRACT_TYPE_LABELS[contract_type]
            result["_contract_type"] = contract_type

            # Seule copie conservée : en mémoire de session, pour le chat sur
            # ce contrat (effacée à la déconnexion / expiration).
            st.session_state.setdefault("_chat_texts", {})[filename] = contract_text
            st.session_state.setdefault("_chat_histories", {}).pop(filename, None)

            # Suppression immédiate des données du contrat après analyse.
            forget_contract_data(uploaded_file)
            contract_text = None

            audit_log.log_event(
                username, "analysis_completed",
                ip=ip_hash,
                filename=filename,
                filesize_bytes=getattr(uploaded_file, "size", "?"),
                score_risque_global=result.get("score_risque_global", "?"),
                contract_type=contract_type,
            )
            results_store[filename] = result
            status.update(label=f"« {filename} » analysé", state="complete")
            st.session_state["selected_filename"] = filename

        if skipped:
            st.error(
                f"Limite de {rate_limiter.MAX_REQUESTS} analyses par minute atteinte "
                f"pour cette session — {len(skipped)} fichier(s) non traité(s) : "
                f"{', '.join(skipped)}. Réessayez dans une minute pour ces fichiers."
            )

    results_store = st.session_state.get("analysis_results", {})
    if not results_store:
        return

    filenames = list(results_store.keys())
    if st.session_state.get("selected_filename") not in filenames:
        st.session_state["selected_filename"] = filenames[-1]

    if len(filenames) > 1:
        selected_filename = st.selectbox(
            "Contrat à consulter", options=filenames, key="selected_filename"
        )
    else:
        selected_filename = filenames[0]

    result = results_store[selected_filename]
    approfondi_mode = is_approfondi_result(result)

    download_cols = st.columns([1, 1, 3]) if approfondi_mode else st.columns([1, 3])

    pdf_bytes = report_generator.generate_pdf_report(result, selected_filename, username)
    download_cols[0].download_button(
        "📄 Rapport PDF",
        data=pdf_bytes,
        file_name=f"rapport_audit_{Path(selected_filename).stem}.pdf",
        mime="application/pdf",
    )

    if approfondi_mode:
        docx_bytes = docx_generator.generate_docx_report(result, selected_filename, username)
        download_cols[1].download_button(
            "📝 Rapport Word (.docx)",
            data=docx_bytes,
            file_name=f"rapport_audit_complet_{Path(selected_filename).stem}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    if approfondi_mode:
        tab_synthese, tab_risques, tab_etendue, tab_reformulations, tab_chat = st.tabs(
            ["📋 Synthèse", "⚠️ Tableau des risques", "🔍 Analyse étendue", "✍️ Reformulations",
             "💬 Questions"]
        )
    else:
        tab_synthese, tab_risques, tab_reformulations, tab_chat = st.tabs(
            ["📋 Synthèse", "⚠️ Tableau des risques", "✍️ Reformulations", "💬 Questions"]
        )
        tab_etendue = None

    with tab_synthese:
        render_synthese(result)
        environment_view.render_environment(result, expanded=True)
    with tab_risques:
        render_tableau_risques(result)
    if tab_etendue is not None:
        with tab_etendue:
            render_analyse_etendue(result)
    with tab_reformulations:
        render_reformulations(result)
    with tab_chat:
        render_contract_chat(selected_filename, result, username, api_key)


def main() -> None:
    authenticator = load_authenticator()

    if authenticator is None:
        st.title("⚖️ Audit Automatique de Contrats B2B")
        st.error(
            "Aucun compte utilisateur n'est configuré. L'administrateur doit "
            "d'abord exécuter `python manage_users.py add <nom_utilisateur>` "
            "sur le serveur pour créer un premier compte."
        )
        return

    # --- Expiration de session sur inactivité (30 min) ---
    # Déconnecte réellement (suppression du cookie) et efface le consentement.
    now = time.time()
    if security.is_session_expired(st.session_state.get("_last_activity"), now):
        try:
            authenticator.cookie_controller.delete_cookie()
        except Exception:
            pass
        for key in (
            "authentication_status", "username", "name",
            legal_gate.CONSENT_KEY, "_login_logged",
            "analysis_results", "_text_cache", "_chat_texts", "_chat_histories",
        ):
            st.session_state.pop(key, None)
        st.session_state["_session_expired_notice"] = True
    st.session_state["_last_activity"] = now

    # --- Barrière de consentement légal obligatoire (avant le login) ---
    if not legal_gate.require_consent():
        return

    if st.session_state.pop("_session_expired_notice", False):
        st.info(
            "Session expirée après 30 minutes d'inactivité. Merci de vous "
            "reconnecter."
        )

    # --- Connexion, avec blocage après 10 tentatives échouées ---
    try:
        authenticator.login(max_login_attempts=10)
    except stauth.LoginError:
        st.title("⚖️ Audit Automatique de Contrats B2B")
        st.error(
            "Trop de tentatives de connexion échouées. L'accès à ce compte "
            "est temporairement bloqué. Contactez l'administrateur de "
            "l'application."
        )
        audit_log.log_event(
            st.session_state.get("username", "-"),
            "login_blocked_max_attempts",
            ip=client_ip_hash(),
        )
        return

    auth_status = st.session_state.get("authentication_status")

    if auth_status is False:
        st.title("⚖️ Audit Automatique de Contrats B2B")
        st.error("Nom d'utilisateur ou mot de passe incorrect.")
        return

    if auth_status is None:
        st.title("⚖️ Audit Automatique de Contrats B2B")
        st.info("Veuillez vous connecter pour accéder à l'application.")
        return

    # Authentifié à partir d'ici.
    username = st.session_state.get("username", "inconnu")

    if not st.session_state.get("_login_logged", False):
        audit_log.log_event(username, "login_success", ip=client_ip_hash())
        st.session_state["_login_logged"] = True

    with st.sidebar:
        authenticator.logout("Se déconnecter", "sidebar")

    run_app(username)


if __name__ == "__main__":
    main()
