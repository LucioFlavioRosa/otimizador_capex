#!/usr/bin/env bash
# Startup Command do App Service (deploy como codigo).
# Worker ASGI (uvicorn) + timeout alto para suportar a resolucao do MILP.
exec gunicorn main:app \
  -k uvicorn.workers.UvicornWorker \
  -w "${WEB_CONCURRENCY:-2}" \
  -b "0.0.0.0:${PORT:-8000}" \
  --timeout "${GUNICORN_TIMEOUT:-240}"
