"""
Journal d'audit applicatif — trace qui a fait quoi, quand, sans jamais
enregistrer le contenu des contrats analysés.

N'appelez `log_event` qu'avec des métadonnées courtes (utilisateur, type
d'action, taille de fichier, score de risque...). Ne JAMAIS y passer le
texte d'un contrat, une clause extraite, ou une clé API — ce fichier est un
journal d'activité, pas un stockage de données confidentielles.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_PATH = Path(__file__).parent / "audit.log"

_logger = logging.getLogger("contract_audit")
_logger.setLevel(logging.INFO)

if not _logger.handlers:
    formatter = logging.Formatter("%(asctime)s | %(message)s")

    file_handler = RotatingFileHandler(
        LOG_PATH, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    _logger.addHandler(file_handler)

    # Sortie stdout en plus du fichier : la plupart des plateformes
    # d'hébergement (conteneurs, PaaS) collectent les logs via stdout.
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    _logger.addHandler(stream_handler)


def log_event(username: str, action: str, **fields) -> None:
    """
    Enregistre un événement d'audit.

    Args:
        username: utilisateur authentifié à l'origine de l'action.
        action: type d'événement (ex. "login_success", "analysis_completed").
        **fields: métadonnées courtes uniquement (taille, score, motif
            d'erreur...). Jamais de contenu de contrat ni de secret.
    """
    details = " ".join(f"{key}={value}" for key, value in fields.items())
    _logger.info(f"user={username} action={action} {details}".strip())
