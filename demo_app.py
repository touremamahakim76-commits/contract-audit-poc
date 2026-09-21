"""
Version DÉMO PUBLIQUE de l'application d'audit de contrats B2B.

    streamlit run demo_app.py

Différences avec la version complète (app.py — NON modifiée) :
- Aucune authentification (accès public)
- 3 analyses / jour / adresse IP, contrats limités à 5 pages
- Seules 2 clauses sont affichées, les autres sont verrouillées (floutées)
- Mode Rapide uniquement ; pas d'export PDF/Word (fonctionnalités payantes)
- Filigrane "DÉMO" et boutons "Passer à la version complète" partout
- Page de présentation, comparatif, preuve sociale, formulaire de contact

⚠️ Avant toute mise en ligne publique réelle : basculer la clé Gemini en
tier PAYANT. Le tier gratuit autorise Google à exploiter les contenus
soumis pour entraîner ses modèles (cf. README, section confidentialité).
"""

import os
import time

import streamlit as st
from dotenv import load_dotenv

import contract_type_detector
import demo_audit
import demo_config as cfg
import legal_gate
import security
from analyzer import AnalyzerError, ContractAnalyzer
from pdf_processor import PDFProcessingError, extract_text_from_pdf
from security import SecurityError

load_dotenv()

st.set_page_config(
    page_title="Audit de Contrats B2B — Démo gratuite",
    page_icon="⚖️",
    layout="wide",
)

RISK_EMOJI = {"Élevé": "🔴", "Moyen": "🟡", "Faible": "🟢"}
RISK_ORDER = {"Élevé": 0, "Moyen": 1, "Faible": 2}


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def inject_style() -> None:
    st.markdown(
        """
        <style>
        [data-testid="stAppViewContainer"]::before {
            content: "DÉMO GRATUITE";
            position: fixed; top: 42%; left: 50%;
            transform: translate(-50%, -50%) rotate(-25deg);
            font-size: 5.5rem; font-weight: 800;
            color: rgba(120, 120, 120, 0.09);
            pointer-events: none; z-index: 9999; white-space: nowrap;
        }
        @media (max-width: 640px) {
            [data-testid="stAppViewContainer"]::before { font-size: 2.4rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def client_id() -> str:
    """Identifiant client pour le quota : IP réelle si disponible, sinon 'local'."""
    try:
        xff = st.context.headers.get("X-Forwarded-For")
        if xff:
            return xff.split(",")[0].strip()
        ip = st.context.ip_address
        if ip:
            return ip
    except Exception:
        pass
    return "local"


def _wipe_uploaded_file(uploaded_file) -> None:
    """
    Efface au mieux la copie en mémoire du fichier téléversé après analyse.

    Le PDF n'est de toute façon jamais écrit sur disque. Cette fonction remet
    à zéro le tampon de NOTRE objet pour ne pas garder les octets du contrat
    en mémoire plus longtemps que nécessaire (Streamlit gère sa propre copie,
    libérée quand le widget change de fichier ou que la session se termine).
    """
    try:
        uploaded_file.seek(0)
        uploaded_file.truncate(0)
    except Exception:
        pass


def render_top_banner() -> None:
    left, right = st.columns([4, 1])
    left.warning(f"🔒 {cfg.BANNER_TEXT}")
    right.link_button(
        cfg.UPGRADE_LABEL, cfg.UPGRADE_URL, type="primary", use_container_width=True
    )


def render_upgrade_cta() -> None:
    st.link_button(f"⭐ {cfg.UPGRADE_LABEL}", cfg.UPGRADE_URL, type="primary")


# --------------------------------------------------------------------------
# Vues
# --------------------------------------------------------------------------

def render_sidebar() -> None:
    with st.sidebar:
        st.header("Démo gratuite")

        used = cfg.quota_used(client_id())
        st.metric(
            "Analyses utilisées aujourd'hui",
            f"{used} / {cfg.MAX_ANALYSES_PER_DAY}",
        )
        st.progress(min(used / cfg.MAX_ANALYSES_PER_DAY, 1.0))

        st.divider()
        if st.button("🔍 Lancer une analyse", use_container_width=True):
            st.session_state["demo_view"] = "demo"
        if st.button("📖 Présentation du produit", use_container_width=True):
            st.session_state["demo_view"] = "accueil"
        if st.button("✉️ Demander un pilote", use_container_width=True):
            st.session_state["demo_view"] = "contact"

        st.divider()
        render_upgrade_cta()
        # Placeholder marketing — remplacer par le chiffre réel avant publication.
        st.caption(f"{cfg.CABINET_COUNT} cabinets utilisent déjà l'outil")


def render_accueil() -> None:
    render_top_banner()

    st.title("⚖️ Audit automatique de contrats B2B")
    st.subheader("Repérez les clauses à risque de vos contrats en 30 secondes")
    st.write(
        "Téléversez un bail commercial, un NDA, un contrat de prestation ou des "
        "CGV/CGU : l'outil détecte automatiquement le type de contrat et compare "
        "ses clauses à un playbook de contrôle. Vous obtenez une synthèse, un "
        "niveau de risque par clause, et des recommandations."
    )
    if st.button("▶️ Lancer la démo gratuite", type="primary"):
        st.session_state["demo_view"] = "demo"
        st.rerun()

    st.divider()
    st.header("Ce que vous obtenez en version complète")
    st.table(
        {
            "Fonctionnalité": [row[0] for row in cfg.FEATURE_COMPARISON],
            "Démo gratuite": [row[1] for row in cfg.FEATURE_COMPARISON],
            "Version complète": [row[2] for row in cfg.FEATURE_COMPARISON],
        }
    )
    render_upgrade_cta()

    st.divider()
    col1, col2 = st.columns([1, 2])
    with col1:
        st.header("Adoption")
        # Placeholder marketing — à remplacer par le chiffre réel.
        st.metric("Cabinets équipés", cfg.CABINET_COUNT)
    with col2:
        st.header("Témoignage")
        st.info(cfg.TESTIMONIAL["texte"])
        st.caption(f"— {cfg.TESTIMONIAL['auteur']}")
        st.caption(f"_{cfg.TESTIMONIAL['mention']}_")

    st.divider()
    st.header("Envie d'aller plus loin ?")
    st.write(
        "Demandez un pilote sur vos propres types de contrats, sans limitation "
        "de pages ni de volume."
    )
    if st.button("✉️ Demander un pilote / la version complète"):
        st.session_state["demo_view"] = "contact"
        st.rerun()


def render_contact() -> None:
    render_top_banner()
    st.header("Demander un pilote / la version complète")
    st.write(
        "Laissez vos coordonnées : nous vous recontactons pour un essai "
        "personnalisé sur vos contrats."
    )

    with st.form("contact_form"):
        nom = st.text_input("Nom *")
        email = st.text_input("Email professionnel *")
        cabinet = st.text_input("Cabinet / entreprise")
        message = st.text_area("Votre besoin (types de contrats, volume mensuel…)")
        submitted = st.form_submit_button("Envoyer la demande", type="primary")

    if submitted:
        if not nom.strip() or not email.strip():
            st.error("Le nom et l'email professionnel sont obligatoires.")
        else:
            cfg.save_lead(nom.strip(), email.strip(), cabinet.strip(), message.strip())
            st.success(
                "Demande enregistrée. Nous vous recontacterons rapidement."
            )

    st.divider()
    render_upgrade_cta()


def render_demo_results(result: dict, type_label: str) -> None:
    st.divider()
    st.markdown(
        "<div style='background:#FBEEDB;border-left:4px solid #B7791F;"
        "padding:8px 12px;font-weight:600;margin-bottom:12px;border-radius:4px'>"
        f"🔒 {cfg.WATERMARK_TEXT}</div>",
        unsafe_allow_html=True,
    )

    st.subheader("Synthèse")
    st.caption(f"Playbook appliqué : **{type_label}**")
    score = result.get("score_risque_global", "Inconnu")
    st.metric("Score de risque global", f"{RISK_EMOJI.get(score, '⚪')} {score}")
    st.write(result.get("synthese", ""))

    clauses = list(result.get("clauses", []))
    clauses.sort(key=lambda c: RISK_ORDER.get(c.get("niveau_risque"), 3))
    visible = clauses[: cfg.VISIBLE_CLAUSES]
    hidden = clauses[cfg.VISIBLE_CLAUSES :]

    st.subheader(f"Clauses analysées ({len(visible)} sur {len(clauses)} affichées)")
    for clause in visible:
        niveau = clause.get("niveau_risque", "Inconnu")
        emoji = RISK_EMOJI.get(niveau, "⚪")
        statut = "trouvée" if clause.get("clause_trouvee") else "absente du contrat"
        col1, col2 = st.columns([3, 2])
        col1.write(f"**{clause.get('nom', 'Clause')}**")
        col2.write(f"{emoji} {niveau} ({statut})")

    if hidden:
        blurred = "".join(
            f"<p style='margin:4px 0'><b>{clause.get('nom', 'Clause')}</b> — "
            f"{clause.get('niveau_risque', '')}</p>"
            for clause in hidden
        )
        st.markdown(
            f"<div style='filter:blur(4px);opacity:0.55;pointer-events:none;"
            f"user-select:none'>{blurred}</div>",
            unsafe_allow_html=True,
        )
        st.warning(
            f"🔒 **{len(hidden)} clause(s) supplémentaire(s) analysée(s)** mais "
            "masquée(s) en version démo. La version complète affiche l'analyse "
            "entière, les problèmes détaillés, les recommandations et les "
            "reformulations prêtes à l'emploi."
        )
        render_upgrade_cta()

    st.divider()
    st.subheader("Rapport détaillé et export")
    st.info(
        "📄 L'export du rapport (PDF et Word), le mode Approfondi (reformulations "
        "complètes, repères de pratique juridique), et le score de risque pondéré "
        "sont réservés à la version complète."
    )
    render_upgrade_cta()


def render_demo_tool() -> None:
    render_top_banner()
    st.title("🔍 Analyse de contrat — démo")

    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        st.error(
            "Service d'analyse non configuré (clé API manquante côté serveur). "
            "Contactez l'administrateur."
        )
        return

    identifier = client_id()
    used = cfg.quota_used(identifier)
    remaining = max(cfg.MAX_ANALYSES_PER_DAY - used, 0)

    if remaining == 0:
        st.error("Limite atteinte, revenez demain ou passez à la version complète.")
        st.caption(
            f"Vous avez utilisé vos {cfg.MAX_ANALYSES_PER_DAY} analyses gratuites "
            "du jour (compteur remis à zéro chaque jour)."
        )
        render_upgrade_cta()
        return

    st.info(f"Il vous reste **{remaining}** analyse(s) gratuite(s) aujourd'hui.")
    st.caption(
        "Utilisez un contrat de test — n'envoyez pas de document confidentiel "
        "réel en démo."
    )

    ip_hash = security.hash_ip(None if identifier == "local" else identifier)

    uploaded_file = st.file_uploader(
        f"Votre contrat PDF ({cfg.MAX_PAGES} pages, {security.MAX_PDF_BYTES_DEMO // (1024 * 1024)} Mo maximum en démo)",
        type=["pdf"],
        accept_multiple_files=False,
    )
    if uploaded_file is None:
        _maybe_render_previous_result()
        return

    # --- Contrôles de sécurité sur le fichier téléversé ---
    try:
        security.sanitize_filename(uploaded_file.name)
        security.check_pdf_size(uploaded_file, security.MAX_PDF_BYTES_DEMO)
        n_pages = security.inspect_pdf(uploaded_file)  # rejette PDF chiffré / corrompu
    except SecurityError as e:
        demo_audit.log_event(ip_hash, "file_rejected", reason=type(e).__name__)
        st.error(str(e))
        render_upgrade_cta()
        return

    if n_pages > cfg.MAX_PAGES:
        demo_audit.log_event(
            ip_hash, "file_rejected", reason="too_many_pages", pages=n_pages
        )
        st.error(
            f"Ce contrat fait {n_pages} pages. La démo est limitée à "
            f"{cfg.MAX_PAGES} pages. La version complète traite les contrats "
            f"jusqu'à {security.MAX_PDF_BYTES_FULL // (1024 * 1024)} Mo."
        )
        render_upgrade_cta()
        return

    if not st.button("Lancer l'analyse gratuite", type="primary"):
        _maybe_render_previous_result()
        return

    if not cfg.consume_quota(identifier):
        demo_audit.log_event(ip_hash, "quota_reached")
        st.error("Limite atteinte, revenez demain ou passez à la version complète.")
        render_upgrade_cta()
        return

    with st.spinner("Extraction du texte du PDF…"):
        try:
            raw_text = extract_text_from_pdf(uploaded_file)
        except PDFProcessingError as e:
            demo_audit.log_event(ip_hash, "extraction_failed", reason=type(e).__name__)
            st.error(f"Erreur lors de la lecture du PDF : {e}")
            return

    # --- Nettoyage + détection d'injection de prompt ---
    text = security.sanitize_extracted_text(raw_text)
    if security.detect_prompt_injection(text):
        demo_audit.log_event(ip_hash, "injection_blocked")
        st.error(
            "Le contenu de ce PDF contient des éléments qui ressemblent à une "
            "tentative de manipulation de l'outil d'analyse. Le document a été "
            "rejeté par précaution. Si c'est une erreur, contactez-nous."
        )
        _wipe_uploaded_file(uploaded_file)
        return

    filesize = getattr(uploaded_file, "size", len(raw_text))
    detection = contract_type_detector.detect(text)

    with st.spinner("Analyse par l'IA en cours…"):
        try:
            analyzer = ContractAnalyzer(api_key=api_key)
            result = analyzer.analyze(
                text, depth="rapide", contract_type=detection.contract_type
            )
        except AnalyzerError as e:
            demo_audit.log_event(ip_hash, "analysis_failed", reason=type(e).__name__)
            st.error(f"Erreur lors de l'analyse : {e}")
            return

    # --- Suppression immédiate des données du contrat après analyse ---
    # Le PDF n'est jamais écrit sur disque ; on efface ici la copie en
    # mémoire et le texte extrait. Le résultat conservé (mode Rapide) ne
    # contient AUCUN extrait du contrat (uniquement nom de clause + niveau).
    _wipe_uploaded_file(uploaded_file)
    del raw_text, text

    demo_audit.log_event(
        ip_hash,
        "analysis_completed",
        filesize_bytes=filesize,
        pages=n_pages,
        contract_type=detection.contract_type,
        score=result.get("score_risque_global", "?"),
    )
    st.session_state["demo_result"] = (result, detection.label)
    _maybe_render_previous_result()


def _maybe_render_previous_result() -> None:
    stored = st.session_state.get("demo_result")
    if stored:
        render_demo_results(*stored)


# --------------------------------------------------------------------------
# Point d'entrée
# --------------------------------------------------------------------------

def main() -> None:
    inject_style()

    # --- Expiration de session sur inactivité (30 min) ---
    # Peut effacer le consentement légal → nouveau consentement requis ensuite.
    now = time.time()
    if security.is_session_expired(st.session_state.get("_last_activity"), now):
        for key in ("demo_result", "demo_view", legal_gate.CONSENT_KEY):
            st.session_state.pop(key, None)
        st.session_state["_session_expired_notice"] = True
    st.session_state["_last_activity"] = now

    # --- Barrière de consentement légal obligatoire ---
    if not legal_gate.require_consent():
        return

    render_sidebar()

    if st.session_state.pop("_session_expired_notice", False):
        st.info(
            "Session expirée après 30 minutes d'inactivité — vous repartez de "
            "la page d'accueil."
        )

    view = st.session_state.setdefault("demo_view", "accueil")
    if view == "demo":
        render_demo_tool()
    elif view == "contact":
        render_contact()
    else:
        render_accueil()


if __name__ == "__main__":
    main()
