"""
demo_audit.py — Journal d'activité de la VERSION DÉMO (demo_app.py).

Écrit dans demo_audit.log (avec rotation) et sur stdout. Ne journalise
JAMAIS le contenu des contrats : uniquement des métadonnées — horodatage
(ajouté par le formateur), IP hachée, taille de fichier, nombre de pages,
type de contrat détecté, score global, motif d'erreur.

Séparé de audit_log.py, qui est le journal de la version complète (indexé
par nom d'utilisateur authentifié).
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_PATH = Path(__file__).parent / "demo_audit.log"

_logger = logging.getLogger("contract_audit_demo")
_logger.setLevel(logging.INFO)

if not _logger.handlers:
    _formatter = logging.Formatter("%(asctime)s | %(message)s")

    _file_handler = RotatingFileHandler(
        LOG_PATH, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    _file_handler.setFormatter(_formatter)
    _logger.addHandler(_file_handler)

    # Sortie stdout en plus du fichier : la plupart des plateformes
    # d'hébergement (Render, conteneurs) collectent les logs via stdout.
    _stream_handler = logging.StreamHandler()
    _stream_handler.setFormatter(_formatter)
    _logger.addHandler(_stream_handler)


def log_event(ip_hash: str, action: str, **fields) -> None:
    """
    Enregistre un événement d'activité de la démo.

    Args:
        ip_hash: identifiant client haché (security.hash_ip) — jamais l'IP
            en clair.
        action: type d'événement, ex. "analysis_completed", "quota_reached",
            "file_rejected", "injection_blocked", "extraction_failed",
            "analysis_failed".
        **fields: métadonnées courtes uniquement (taille, pages, type,
            score, motif). JAMAIS de texte de contrat, jamais de clé API.
    """
    details = " ".join(f"{key}={value}" for key, value in fields.items())
    _logger.info(f"ip={ip_hash} action={action} {details}".strip())
