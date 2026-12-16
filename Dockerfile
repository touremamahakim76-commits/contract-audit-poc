# syntax=docker/dockerfile:1
#
# Image de déploiement de la VERSION DÉMO PUBLIQUE (demo_app.py).
#
# Deux processus tournent dans le conteneur :
#   - Streamlit : écoute en local uniquement sur 127.0.0.1:8501
#   - Caddy     : reverse proxy public sur $PORT, ajoute les en-têtes de
#                 sécurité (X-Frame-Options, CSP, etc.) que Streamlit ne
#                 sait pas poser lui-même.
# Render place son propre proxy HTTPS devant le conteneur : Caddy n'a donc
# aucun certificat à gérer (auto_https off dans le Caddyfile).

# --------------------------------------------------------------------------
# Étape 1 — on récupère uniquement le binaire Caddy depuis l'image officielle.
# L'image "caddy" est basée sur Debian, donc compatible avec python:slim
# ci-dessous (même bibliothèque C). Pour figer complètement la version,
# remplacer "caddy:2" par un tag précis, ex. "caddy:2.10.0".
# --------------------------------------------------------------------------
FROM caddy:2 AS caddybin

# --------------------------------------------------------------------------
# Étape 2 — image applicative.
# --------------------------------------------------------------------------
FROM python:3.10-slim-bookworm

# Réglages runtime :
# - PYTHONUNBUFFERED : les logs Python arrivent en temps réel dans Render.
# - PYTHONDONTWRITEBYTECODE : pas de fichiers .pyc dans le conteneur.
# - XDG_*_HOME sous /tmp : Caddy tourne en utilisateur non-root et a besoin
#   d'un dossier inscriptible pour son état interne.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    XDG_CONFIG_HOME=/tmp/caddy \
    XDG_DATA_HOME=/tmp/caddy

WORKDIR /app

# 1. Dépendances Python d'abord : cette couche n'est reconstruite que si
#    requirements.txt change (build plus rapide au quotidien).
COPY requirements.txt ./
# Police Unicode pour la fiche récapitulative PDF (recap.py).
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt

# 2. Binaire Caddy récupéré à l'étape 1.
COPY --from=caddybin /usr/bin/caddy /usr/bin/caddy

# 3. Code de l'application (le .dockerignore exclut secrets, venv, logs…).
COPY . .

# 4. Exécution en utilisateur non privilégié : limite l'impact d'une
#    éventuelle faille d'exécution de code.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /tmp/caddy \
    && chown -R appuser:appuser /app /tmp/caddy
USER appuser

# Valeur par défaut pour un test local ; Render fournit son propre $PORT.
ENV PORT=8080
EXPOSE 8080

# start.sh lance Streamlit puis Caddy et lie leur cycle de vie.
CMD ["bash", "start.sh"]
