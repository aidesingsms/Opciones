#!/usr/bin/env bash
# Runs the Webull connection test in a throwaway Python container, with the keys from .env.
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -it --env-file .env -v "$PWD/data:/data" -v "$PWD/herramientas:/h:ro" -w /tmp python:3.12-slim \
  sh -c "pip install -q --root-user-action=ignore webull-openapi-python-sdk 2>/dev/null && python -u /h/probar_webull.py"
