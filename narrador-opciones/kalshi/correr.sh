#!/bin/bash
# kalshi v1 — arranca un programa de Kalshi con la clave descifrada solo en memoria (pide la passphrase).
cd /opt/polymarket/kalshi
(
  source <(gpg -q --pinentry-mode loopback --no-symkey-cache -d /root/.kalshi.env.gpg) || { echo "Passphrase incorrecta"; exit 1; }
  exec ./venv/bin/python "${1:-probar_clave.py}"
)
