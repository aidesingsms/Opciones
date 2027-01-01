#!/usr/bin/env bash
# reporte diario v1 — /reporte/ se actualiza cada día de mercado (antes: solo los viernes). Solo lectura de E*TRADE.
set -euo pipefail
ok(){ echo "  [OK] $*"; }; info(){ echo "  [..] $*"; }; fallo(){ echo "  [X] $*"; exit 1; }
BASE="${BASE:-/opt/opciones}"; R="$BASE/reporte"; TS=$(date +%Y%m%d-%H%M%S); ESPERA="${ESPERA:-5}"

info "Revisando requisitos"
command -v python3 >/dev/null || fallo "Falta python3"
for f in app/reporte.py app/anual.py app/anual.html config.toml; do [ -f "$R/$f" ] || fallo "No existe $R/$f"; done
[ "$(docker inspect -f '{{.State.Running}}' reporte 2>/dev/null)" = true ] || fallo "El contenedor 'reporte' no está corriendo"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
echo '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' | base64 -d | tar xz -C "$T"
grep -q 'diario v1' "$T/parche.py" && [ -s "$T/test_diario.py" ] || fallo "Paquete incompleto: vuelve a copiar el archivo"

if grep -q 'diario v1' "$R/app/reporte.py"; then ok "Ya estaba instalado: sin cambios"; exit 0; fi

RESP="$BASE/respaldo.reporte-diario.$TS"
mkdir -p "$RESP"; cp -a "$R/app" "$R/config.toml" "$RESP/"
ok "Respaldo en $RESP"
volver(){
  cat "$RESP/config.toml" > "$R/config.toml"
  for f in reporte.py anual.py anual.html; do cat "$RESP/app/$f" > "$R/app/$f"; done
  rm -f "$R/app/test_diario.py"; docker restart reporte >/dev/null || true
  fallo "$1. Se restauró el respaldo; todo quedó como estaba."
}
python3 "$T/parche.py" "$R" || fallo "No se cambió nada: el código del VPS es distinto al del repo"
install -m 644 "$T/test_diario.py" "$R/app/test_diario.py"
docker exec reporte python -B -m unittest test_diario test_cumplimiento || volver "Las pruebas fallaron"
ok "Pruebas correctas"

docker restart reporte >/dev/null || volver "No se pudo reiniciar 'reporte'"
info "Reiniciado. Esperando la primera actualización (hasta 5 min)"
RES=""
for _ in $(seq 60); do
  sleep "$ESPERA"
  [ "$(docker inspect -f '{{.State.Running}}' reporte)" = true ] || volver "El servicio no arrancó"
  L=$(docker logs --since 6m reporte 2>&1 || true)
  if grep -q 'error en el ciclo' <<<"$L"; then grep 'error en el ciclo' <<<"$L" | tail -1; volver "El servicio dio un error"; fi
  RES=$(grep -E 'dashboard (anual [0-9]+:|pendiente)' <<<"$L" | tail -1 || true)
  [ -n "$RES" ] && break
done
case "$RES" in
  *pendiente*) info "$RES"; echo "      Instalado, pero la página aún no se actualizó. Si es por la sesión, escribe /etrade en Vigía: reintenta solo cada 30 min.";;
  "") info "Instalado; la primera actualización sigue en curso. Míralo con: docker logs --since 10m reporte";;
  *) ok "$RES";;
esac
cat <<FIN

  Página:  https://opciones.aidesing.com/reporte/
  Logs:    docker logs --since 2h reporte
  Hora:    anual_hora en $R/config.toml (luego: docker restart reporte)
  Git:     cd $BASE && bash ops/guardar.sh "reporte: dashboard diario"
  Volver:  cp -a $RESP/app/. $R/app/ && cat $RESP/config.toml > $R/config.toml && rm -f $R/app/test_diario.py && docker restart reporte
FIN
