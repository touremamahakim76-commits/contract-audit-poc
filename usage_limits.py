"""
usage_limits.py — Protection anti-abus et anti-dérive de coûts de
l'assistant public (assistant_app.py), sans authentification.

Trois verrous, du plus fin au plus large :
1. Rafale    : rate_limiter.is_allowed (10 appels IA / minute / client).
2. Quota jour: MAX_DAILY_AI_CALLS_PER_CLIENT appels IA / jour / IP hachée.
3. Budget    : DAILY_AI_CALL_BUDGET appels IA / jour pour TOUT le service.
               Au-delà, le service suspend l'IA jusqu'au lendemain : une
               attaque ou un pic viral ne peut pas faire exploser la facture.

Seules des IP HACHÉES (security.hash_ip) sont écrites sur disque.

Limite connue (identique à demo_config / rate_limiter) : compteurs locaux au
processus / au conteneur, contournables par changement d'IP. C'est une
friction, pas une barrière : en production, ajouter un filtrage anti-bot au
niveau du proxy (ex. Cloudflare Turnstile) — voir README.
"""

import json
import os
import threading
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import rate_limiter

MAX_DAILY_AI_CALLS_PER_CLIENT = int(os.getenv("MAX_DAILY_AI_CALLS_PER_CLIENT", "30"))
DAILY_AI_CALL_BUDGET = int(os.getenv("DAILY_AI_CALL_BUDGET", "1000"))

_STATE_PATH = Path(os.getenv("USAGE_STATE_PATH", Path(__file__).parent / "usage_state.json"))
_lock = threading.Lock()


@dataclass
class Decision:
    allowed: bool
    reason: str = ""          # "", "burst", "daily", "budget"
    message: str = ""


def _load() -> dict:
    try:
        with open(_STATE_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        data = {}
    today = date.today().isoformat()
    if data.get("date") != today:
        data = {"date": today, "total": 0, "clients": {}}
    return data


def _save(data: dict) -> None:
    tmp = _STATE_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, _STATE_PATH)


def used_today(client_hash: str) -> int:
    with _lock:
        return int(_load()["clients"].get(client_hash, 0))


def consume(client_hash: str) -> Decision:
    """Tente de consommer UN appel IA pour ce client. Atomique."""
    with _lock:
        data = _load()
        if data["total"] >= DAILY_AI_CALL_BUDGET:
            return Decision(
                False, "budget",
                "Le service a atteint sa capacité maximale pour aujourd'hui. "
                "Réessayez demain, ou consultez les ressources gratuites ci-contre.",
            )
        count = int(data["clients"].get(client_hash, 0))
        if count >= MAX_DAILY_AI_CALLS_PER_CLIENT:
            return Decision(
                False, "daily",
                f"Vous avez atteint la limite de {MAX_DAILY_AI_CALLS_PER_CLIENT} "
                "réponses par jour. Réessayez demain.",
            )
        # Le contrôle de rafale vient en dernier : il enregistre l'appel
        # dans sa fenêtre glissante, ce qu'on ne veut faire que si les
        # autres verrous laissent passer.
        if not rate_limiter.is_allowed(f"public:{client_hash}"):
            return Decision(
                False, "burst",
                "Trop de demandes en peu de temps. Patientez une minute.",
            )
        data["clients"][client_hash] = count + 1
        data["total"] += 1
        _save(data)
        return Decision(True)
