#!/bin/sh
# Start Njord, or run one of its commands:
#   docker compose up                                   the app on http://localhost:8090
#   docker compose run --rm njord create-user --username you --member "Your name"
#   docker compose run --rm njord backup --out /data/backups/njord.njordbak
set -eu
python -m njord.cli init-db
if [ "$#" -gt 0 ]; then
  exec python -m njord.cli "$@"
fi
# Listens on every interface inside the container; compose publishes it on 127.0.0.1 only.
exec uvicorn njord.api.app:create_app --factory --host 0.0.0.0 --port 8090 --no-server-header
