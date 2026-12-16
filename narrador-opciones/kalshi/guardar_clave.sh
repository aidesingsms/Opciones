#!/bin/bash
# kalshi-clave v1 — guarda la clave de API de Kalshi cifrada con GPG en /root/.kalshi.env.gpg.
# La clave privada se pega en esta terminal sin mostrarse y nunca se escribe sin cifrar en disco.
set -euo pipefail
DEST=/root/.kalshi.env.gpg
umask 077
read -r -p "Key ID de Kalshi: " KID
[[ "$KID" =~ ^[A-Za-z0-9-]{8,80}$ ]] || { echo "Key ID con formato raro: revisa y vuelve a correr"; exit 1; }
echo "Pega la clave privada completa (desde -----BEGIN hasta -----END ... -----) y pulsa Enter."
echo "No se verá en pantalla."
stty -echo; PEM=""
while IFS= read -r L; do PEM+="$L"$'\n'; [[ "$L" == -----END* ]] && break; done
stty echo; echo
[[ "$PEM" == -----BEGIN* && "$PEM" == *-----END* ]] || { echo "No parece una clave PEM (falta BEGIN o END)"; exit 1; }
B64=$(printf "%s" "$PEM" | base64 -w0)
echo "Ahora gpg te pedirá una passphrase para cifrarla (puede ser la misma del bot de Polymarket)."
printf "export KALSHI_KEY_ID=%q\nexport KALSHI_PRIVATE_KEY_B64=%q\n" "$KID" "$B64" | gpg -q --symmetric --cipher-algo AES256 --pinentry-mode loopback -o "$DEST.nuevo"
mv -f "$DEST.nuevo" "$DEST"; chmod 600 "$DEST"
unset PEM B64 KID
echo "Guardada y cifrada en $DEST. Prueba: /opt/polymarket/kalshi/correr.sh probar_clave.py"
