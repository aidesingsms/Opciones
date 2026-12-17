#!/usr/bin/env bash
# clave_anthropic.sh v1 — pide la clave de Anthropic (sin mostrarla), la prueba contra la API y la guarda en .env.
# Uso (en el VPS opciones.aidesing.com):   bash /opt/opciones/ops/clave_anthropic.sh
# No reinicia servicios: después hay que recrearlos para que tomen la clave nueva.
set -euo pipefail

ENV_FILE="${ENV_FILE:-/opt/opciones/.env}"
API="${ANTHROPIC_BASE:-https://api.anthropic.com}"
VERSION_API="2023-06-01"
MODELO_PRUEBA="claude-haiku-5-5"
TS="$(date +%Y%m%d-%H%M%S)"

ok()    { printf '  \033[32m✔\033[0m %s\n' "$*"; }
info()  { printf '  · %s\n' "$*"; }
aviso() { printf '  \033[33m!\033[0m %s\n' "$*"; }
fallo() { printf '  \033[31m✘ %s\033[0m\n' "$*" >&2; exit 1; }

echo "Clave de Anthropic para el VPS opciones"
[ -f "$ENV_FILE" ] || fallo "No existe $ENV_FILE"
command -v curl >/dev/null || fallo "Falta curl"

# 1) Pedir la clave sin mostrarla
read -rsp "  Pega la clave nueva (no se verá en pantalla) y pulsa Enter: " CLAVE
echo
CLAVE="$(printf '%s' "$CLAVE" | tr -d '[:space:]')"
[ -n "$CLAVE" ] || fallo "No se pegó nada"
case "$CLAVE" in
  sk-an[t]-admin*) fallo "Esa es una clave de ADMINISTRADOR; hace falta una clave normal de API (la que dice api)" ;;
  sk-an[t]-*) ;;
  *) fallo "No parece una clave de Anthropic (debe empezar con «sk-ant» y un guion)" ;;
esac
case "$CLAVE" in *[\"\'\\]*) fallo "La clave tiene caracteres raros; cópiala de nuevo" ;; esac
FIN="…${CLAVE: -4}"

# La clave viaja a curl por la entrada estándar (no aparece en la lista de procesos)
llamar() {  # llamar <método> <ruta> [cuerpo] → imprime código HTTP; la respuesta queda en el archivo $RESP
  local metodo="$1" ruta="$2" cuerpo="${3:-}"
  if [ -n "$cuerpo" ]; then
    printf 'header = "x-api-key: %s"\n' "$CLAVE" | curl -sS -K - -X "$metodo" -o "$RESP" -w '%{http_code}' --max-time 30 \
      -H "anthropic-version: $VERSION_API" -H "content-type: application/json" -d "$cuerpo" "$API$ruta" || echo 000
  else
    printf 'header = "x-api-key: %s"\n' "$CLAVE" | curl -sS -K - -X "$metodo" -o "$RESP" -w '%{http_code}' --max-time 30 \
      -H "anthropic-version: $VERSION_API" "$API$ruta" || echo 000
  fi
}

# 2) ¿La clave es válida? (consulta gratuita: lista de modelos)
info "Probando la clave $FIN …"
RESP="$(mktemp)"
COD="$(llamar GET /v1/models)"
case "$COD" in
  200) ok "Clave válida" ;;
  401) rm -f "$RESP"; fallo "Anthropic dice que la clave no es válida (401). No se guardó nada." ;;
  403) rm -f "$RESP"; fallo "La clave no tiene permiso (403). No se guardó nada." ;;
  000) rm -f "$RESP"; fallo "No hubo conexión con Anthropic. No se guardó nada." ;;
  *)   rm -f "$RESP"; fallo "Respuesta inesperada ($COD). No se guardó nada." ;;
esac
rm -f "$RESP"

# 3) ¿Hay saldo? (una llamada mínima a Haiku: cuesta menos de un centavo)
RESP="$(mktemp)"
COD="$(llamar POST /v1/messages "{\"model\":\"$MODELO_PRUEBA\",\"max_tokens\":64,\"messages\":[{\"role\":\"user\",\"content\":\"Di ok\"}]}")"
if [ "$COD" = 200 ]; then
  ok "La cuenta tiene saldo (respuesta de $MODELO_PRUEBA)"
elif grep -qi "credit balance" "$RESP" 2>/dev/null; then
  aviso "La clave es válida pero la cuenta NO tiene saldo: carga crédito en console.anthropic.com → Billing."
  aviso "La guardo igual; los servicios fallarán hasta que haya saldo."
else
  aviso "La prueba de mensaje respondió $COD (la clave sí es válida). La guardo igual."
fi
rm -f "$RESP"

# 4) Respaldo y guardado (sin mostrar el .env ni la clave)
umask 077
cp -p "$ENV_FILE" "$ENV_FILE.bak-clave-$TS"
ok "Respaldo: $ENV_FILE.bak-clave-$TS"
TMP="$(mktemp "$ENV_FILE.tmp.XXXXXX")"
NUEVA="$CLAVE" awk '
  BEGIN { k = ENVIRON["NUEVA"]; hecho = 0 }
  /^[[:space:]]*(export[[:space:]]+)?ANTHROPIC_API_KEY[[:space:]]*=/ { if (!hecho) print "ANTHROPIC_API_KEY=" k; hecho = 1; next }
  { print }
  END { if (!hecho) print "ANTHROPIC_API_KEY=" k }
' "$ENV_FILE" > "$TMP"
chmod --reference="$ENV_FILE" "$TMP"; chown --reference="$ENV_FILE" "$TMP"
N="$(grep -c '^ANTHROPIC_API_KEY=' "$TMP" || true)"
IGUAL="$(NUEVA="$CLAVE" awk -F= '/^ANTHROPIC_API_KEY=/{ v = substr($0, index($0, "=") + 1); print (v == ENVIRON["NUEVA"]) ? "si" : "no" }' "$TMP")"
LINEAS_ANTES="$(grep -cv '^[[:space:]]*\(export[[:space:]]\+\)\?ANTHROPIC_API_KEY[[:space:]]*=' "$ENV_FILE" || true)"
LINEAS_DESPUES="$(grep -cv '^ANTHROPIC_API_KEY=' "$TMP" || true)"
if [ "$N" != 1 ] || [ "$IGUAL" != si ] || [ "$LINEAS_ANTES" != "$LINEAS_DESPUES" ]; then
  rm -f "$TMP"; fallo "El .env nuevo no quedó bien; no se cambió nada (respaldo intacto)."
fi
mv "$TMP" "$ENV_FILE"
unset CLAVE NUEVA
ok "Clave $FIN guardada en $ENV_FILE (el resto del archivo quedó igual)"

echo
echo "Siguiente paso: recrear los servicios que usan Claude para que tomen la clave nueva."
echo "  · En cualquier momento: radar, lab, interpreta, investigador, noticias, pacheco"
echo "  · Después de las 16:00 ET: app y bot (Vigía)"
echo "Para volver atrás:  cp -p $ENV_FILE.bak-clave-$TS $ENV_FILE"
