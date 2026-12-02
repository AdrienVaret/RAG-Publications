#!/usr/bin/env bash
# Démarre / arrête / interroge le conteneur GROBID (Docker Engine dans WSL2).
# Usage : bash scripts/grobid.sh start|stop|status
# Image surchargeable : GROBID_IMAGE=... bash scripts/grobid.sh start
set -euo pipefail

NAME="rag-grobid"
IMAGE="${GROBID_IMAGE:-grobid/grobid:0.8.2-crf}"
PORT="${GROBID_PORT:-8070}"

case "${1:-}" in
  start)
    if docker container inspect "$NAME" >/dev/null 2>&1; then
      docker start "$NAME" >/dev/null
    else
      docker run -d --name "$NAME" -p "$PORT:8070" --restart unless-stopped "$IMAGE" >/dev/null
    fi
    echo "GROBID démarré ($IMAGE) sur le port $PORT — le premier démarrage peut prendre une minute."
    ;;
  stop)
    docker stop "$NAME" >/dev/null && echo "GROBID arrêté."
    ;;
  status)
    if curl -s "http://localhost:$PORT/api/isalive" | grep -q true; then
      echo "GROBID joignable sur le port $PORT."
    else
      echo "GROBID injoignable sur le port $PORT."; exit 1
    fi
    ;;
  *)
    echo "Usage : bash scripts/grobid.sh start|stop|status"; exit 2
    ;;
esac
