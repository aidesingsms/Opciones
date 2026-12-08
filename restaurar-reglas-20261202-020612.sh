#!/usr/bin/env bash
# vuelve las reglas a como estaban antes del 20261202-020612
cp -a "/opt/opciones/bot/config.toml.bak-reglas-20261202-020612" "/opt/opciones/bot/config.toml" && cp -a "/opt/opciones/app/private/index.html.bak-reglas-20261202-020612" "/opt/opciones/app/private/index.html" && cd "/opt/opciones" && docker compose up -d --build --no-deps bot motor && echo "Reglas restauradas."
