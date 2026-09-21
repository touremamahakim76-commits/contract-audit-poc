"""
Rate limiting en mémoire, par utilisateur authentifié.

Stocké au niveau du processus (pas dans st.session_state) pour rester
efficace même si l'utilisateur ouvre plusieurs onglets ou sessions —
contrairement à st.session_state, qui est isolé par session Streamlit et
donc contournable en ouvrant un nouvel onglet.

Limite connue : ce compteur vit en mémoire locale au processus Python. Sur
un déploiement multi-instances (plusieurs conteneurs/processus derrière un
load balancer), chaque instance a son propre compteur — la limite globale
par utilisateur n'est alors garantie qu'approximativement. Un backend
partagé (Redis, etc.) serait nécessaire pour une garantie stricte à cette
échelle ; hors périmètre de ce PoC.
"""

import threading
import time

MAX_REQUESTS = 10
WINDOW_SECONDS = 60

_lock = threading.Lock()
_requests_by_user: dict[str, list[float]] = {}


def is_allowed(username: str) -> bool:
    """Retourne False si `username` a déjà atteint MAX_REQUESTS dans la fenêtre glissante."""
    now = time.time()
    with _lock:
        timestamps = _requests_by_user.get(username, [])
        timestamps = [t for t in timestamps if now - t < WINDOW_SECONDS]

        if len(timestamps) >= MAX_REQUESTS:
            _requests_by_user[username] = timestamps
            return False

        timestamps.append(now)
        _requests_by_user[username] = timestamps
        return True
