#!/usr/bin/env bash
#
# Point d'entrée du conteneur : lance l'application derrière un reverse proxy.
#
#   Streamlit  ->  127.0.0.1:8501   (interne, jamais exposé directement)
#   Caddy      ->  0.0.0.0:$PORT    (public : en-têtes de sécurité + relais)
#
# Si l'un des deux processus s'arrête, on coupe l'autre et on sort en erreur
# afin que Render redémarre le conteneur au lieu de le laisser à moitié mort.

set -euo pipefail

# Render fournit $PORT ; 8080 par défaut pour un test local.
PORT="${PORT:-8080}"
export PORT

echo "→ Démarrage de Streamlit (interne, port 8501)…"
# Streamlit garde ses protections CORS et XSRF activées (valeurs par défaut) :
# le navigateur dialogue avec la même origine que la page (l'URL Render), donc
# rien à désactiver. Caddy transmet l'en-tête Host tel quel, ce qui permet à
# ces contrôles de fonctionner derrière le proxy.
streamlit run demo_app.py \
    --server.port=8501 \
    --server.address=127.0.0.1 \
    --server.headless=true \
    --server.enableXsrfProtection=true \
    --server.fileWatcherType=none \
    --browser.gatherUsageStats=false &
streamlit_pid=$!

echo "→ Démarrage de Caddy (public, port ${PORT})…"
caddy run --config /app/Caddyfile --adapter caddyfile &
caddy_pid=$!

# Attend la fin du PREMIER des deux processus qui se termine.
wait -n "$streamlit_pid" "$caddy_pid"
exit_code=$?

echo "✗ Un processus s'est arrêté (code ${exit_code}) — arrêt du conteneur."
# On termine proprement l'autre processus avant de sortir.
kill "$streamlit_pid" "$caddy_pid" 2>/dev/null || true
wait 2>/dev/null || true

# Sortie non nulle : signale à Render qu'il faut redémarrer.
exit 1
