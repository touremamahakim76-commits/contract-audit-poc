"""
Configuration et logique de la VERSION DÉMO PUBLIQUE (demo_app.py).

La version complète (app.py) et les modules d'analyse ne sont PAS modifiés :
la démo réutilise `analyzer`, `pdf_processor`, `contract_type_detector` tels
quels, et se contente d'ajouter des limitations + un habillage marketing.
"""

import json
import threading
from datetime import date, datetime
from pathlib import Path

# --------------------------------------------------------------------------
# Limitations de la démo
# --------------------------------------------------------------------------
MAX_ANALYSES_PER_DAY = 3            # par identifiant client (IP) et par jour
MAX_PAGES = 5                       # pages max d'un PDF en démo (cf. security.MAX_PDF_PAGES_DEMO)
VISIBLE_CLAUSES = 2                 # clauses affichées ; les autres sont verrouillées
WATERMARK_TEXT = "DÉMO GRATUITE — VERSION COMPLÈTE SUR ABONNEMENT"
BANNER_TEXT = "Version démo — Analyse limitée à 2 clauses"

# --------------------------------------------------------------------------
# Contenu marketing — À PERSONNALISER AVANT MISE EN LIGNE
# --------------------------------------------------------------------------
# Placeholder : remplacer par le chiffre réel avant publication.
CABINET_COUNT = 12

# Où pointe le bouton "Passer à la version complète". Par défaut, un mailto ;
# remplacer par l'URL de votre page d'abonnement ou de contact commercial.
UPGRADE_URL = (
    "mailto:contact@votre-cabinet.fr"
    "?subject=Version%20compl%C3%A8te%20-%20Audit%20de%20contrats%20B2B"
)
UPGRADE_LABEL = "Passer à la version complète"

TESTIMONIAL = {
    "texte": (
        "« En quelques secondes, l'outil repère les clauses de responsabilité et "
        "de pénalités qu'on vérifiait à la main en une demi-heure. Le pré-tri "
        "automatique nous fait gagner un temps considérable sur les revues de "
        "contrats fournisseurs. »"
    ),
    "auteur": "Responsable juridique, cabinet d'affaires",
    "mention": "Témoignage fictif — exemple d'illustration, non contractuel",
}

# Comparatif démo vs version complète : (fonctionnalité, démo, complète)
FEATURE_COMPARISON = [
    ("Clauses du playbook analysées", "2 clauses affichées", "Toutes les clauses"),
    ("Détection automatique du type de contrat", "Oui", "Oui"),
    ("Taille des contrats", f"{MAX_PAGES} pages / 2 Mo maximum", "Jusqu'à 20 Mo"),
    ("Nombre d'analyses", f"{MAX_ANALYSES_PER_DAY} par jour", "Illimité"),
    ("Mode Approfondi (reformulations, repères juridiques)", "—", "Oui"),
    ("Score de risque pondéré par clause", "—", "Oui"),
    ("Export du rapport (PDF et Word)", "—", "Oui"),
    ("Historique des analyses, comptes utilisateurs, journal d'audit", "—", "Oui"),
    ("Hébergement dédié, support", "—", "Oui"),
]

_QUOTA_PATH = Path(__file__).parent / "demo_quota.json"
_LEADS_PATH = Path(__file__).parent / "demo_leads.json"
_lock = threading.Lock()


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def _save_json(path: Path, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def quota_used(identifier: str) -> int:
    """Nombre d'analyses déjà consommées aujourd'hui par cet identifiant."""
    today = date.today().isoformat()
    with _lock:
        entry = _load_json(_QUOTA_PATH, {}).get(identifier)
    if entry and entry.get("date") == today:
        return int(entry.get("count", 0))
    return 0


def consume_quota(identifier: str) -> bool:
    """
    Tente de consommer une analyse. Retourne True (et incrémente le
    compteur) si le quota du jour n'est pas atteint, False sinon.

    Limite connue : indexé sur l'IP (st.context.ip_address), contournable
    (VPN, IP partagée d'entreprise). C'est une friction anti-abus pour une
    démo, pas une barrière de sécurité — même réserve que rate_limiter.py
    dans SECURITY.md.
    """
    today = date.today().isoformat()
    with _lock:
        data = _load_json(_QUOTA_PATH, {})
        entry = data.get(identifier)
        count = entry["count"] if entry and entry.get("date") == today else 0
        if count >= MAX_ANALYSES_PER_DAY:
            return False
        data[identifier] = {"date": today, "count": count + 1}
        _save_json(_QUOTA_PATH, data)
        return True


def save_lead(nom: str, email: str, cabinet: str, message: str) -> None:
    """
    Enregistre une demande de contact dans demo_leads.json (fichier local,
    non committé). Aucun email n'est envoyé — c'est un simple recueil de
    prospects à consulter côté serveur.
    """
    with _lock:
        leads = _load_json(_LEADS_PATH, [])
        leads.append(
            {
                "date": datetime.now().isoformat(timespec="seconds"),
                "nom": nom,
                "email": email,
                "cabinet": cabinet,
                "message": message,
            }
        )
        _save_json(_LEADS_PATH, leads)
