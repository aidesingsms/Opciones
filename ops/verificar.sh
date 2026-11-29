#!/usr/bin/env bash
# ops/verificar.sh v1 - chequeo de salud del VPS opciones. SOLO LECTURA.
set -uo pipefail
BASE="${BASE:-/opt/opciones}"; DESDE="${DESDE:-1h}"
ROJO=0; AMAR=0
ok(){ echo "  [OK] $*"; }
aviso(){ echo "  [!]  $*"; AMAR=$((AMAR+1)); }
mal(){ echo "  [X]  $*"; ROJO=$((ROJO+1)); }
tapar(){ sed -E 's/bot[0-9]{6,}:[A-Za-z0-9_-]+/bot***/g; s/sk-an[t]-[A-Za-z0-9_-]+/sk-a***/g; s/(token|key|secret)=[^ &"]+/\1=***/Ig'; }
cd "$BASE" || { echo "No existe $BASE"; exit 2; }
DOW=$(TZ=America/New_York date +%u); HM=$(TZ=America/New_York date +%H%M)
MERCADO=0; [ "$DOW" -le 5 ] && [ "$HM" -ge 0945 ] && [ "$HM" -le 1600 ] && MERCADO=1
echo "== Verificar VPS opciones - $(TZ=America/New_York date '+%Y-%m-%d %H:%M ET') - mercado: $([ $MERCADO = 1 ] && echo abierto || echo cerrado) =="
echo "-- 1. Contenedores --"
while IFS='|' read -r n s; do
  [ -z "$n" ] && continue
  rc=$(docker inspect -f '{{.RestartCount}}' "$n" 2>/dev/null || echo 0)
  case "$s" in
    *unhealthy*|*Restarting*) mal "$n: $s";;
    Up*) if [ "${rc:-0}" -gt 0 ]; then aviso "$n: $s (se reinicio $rc veces)"; else ok "$n: $s"; fi;;
    "Exited (0)"*) aviso "$n: $s (terminado sin error; normal si es tarea programada)";;
    *) mal "$n: $s";;
  esac
done < <(docker ps -a --format '{{.Names}}|{{.Status}}')
echo "-- 2. Errores en logs (ultimas $DESDE) --"
LIMPIO=1
for n in $(docker ps --format '{{.Names}}'); do
  L="$(docker logs --since "$DESDE" "$n" 2>&1)"
  t=$(grep -cE 'Conflict: terminated by other getUpdates|error_code"?: ?409' <<<"$L" || true)
  e=$(grep -cE 'Traceback|ERROR|Exception|CRITICAL' <<<"$L" || true)
  if [ "${t:-0}" -gt 0 ]; then mal "$n: Telegram 409 ($t veces): otro servicio esta leyendo Telegram"; LIMPIO=0; fi
  if [ "${e:-0}" -gt 0 ]; then
    u=$(grep -E 'Traceback|ERROR|Exception|CRITICAL' <<<"$L" | tail -1 | tapar | cut -c1-140)
    aviso "$n: $e lineas de error. Ultima: $u"; LIMPIO=0
  fi
done
[ $LIMPIO = 1 ] && ok "Sin errores en los logs"
echo "-- 3. Datos frescos (ultima escritura de cada base) --"
AHORA=$(date +%s)
while IFS= read -r f; do
  m=$(stat -c %Y "$f"); [ -f "$f-wal" ] && w=$(stat -c %Y "$f-wal") && [ "$w" -gt "$m" ] && m=$w
  min=$(( (AHORA-m)/60 ))
  if [ $MERCADO = 1 ] && [ $min -gt 30 ]; then aviso "${f#./}: sin escribir hace $min min (mercado abierto)"
  else echo "  [..] ${f#./}: hace $min min"; fi
done < <(find . -path ./.git -prune -o -name '*.db' -print | sort)
echo "-- 4. Codigo --"
mapfile -t PY < <(git ls-files --cached --others --exclude-standard '*.py' 2>/dev/null)
if [ ${#PY[@]} -gt 0 ]; then
  if python3 - "${PY[@]}" <<'PYFIN'
import ast, sys
malos = 0
for f in sys.argv[1:]:
    try:
        ast.parse(open(f, encoding="utf-8").read(), f)
    except Exception as e:
        print(f"  [X]  {f}: {e}"); malos += 1
sys.exit(1 if malos else 0)
PYFIN
  then ok "${#PY[@]} archivos .py sin errores de sintaxis"; else ROJO=$((ROJO+1)); fi
fi
if docker compose config -q >/dev/null 2>&1; then ok "docker-compose principal valido"; else mal "docker-compose principal con error"; fi
for y in */docker-compose.yml; do
  [ -f "$y" ] || continue; d=$(dirname "$y")
  if env -u COMPOSE_FILE docker compose -f "$y" --project-directory "$d" config -q >/dev/null 2>&1; then ok "$d/docker-compose.yml valido"
  else aviso "$d/docker-compose.yml: 'config' fallo (puede faltar una variable)"; fi
done
echo "-- 5. Git --"
if [ -d .git ]; then
  s=$(git ls-files | grep -E '(^|/)\.env|\.db$|\.db-' || true)
  if [ -n "$s" ]; then mal "Archivos sensibles dentro de git: $s"; else ok "Ningun .env ni .db en git"; fi
  c=$(git status --porcelain | wc -l)
  if [ "$c" -gt 0 ]; then aviso "$c cambios sin guardar: bash $BASE/ops/guardar.sh \"que cambiaste\""; else ok "Todo guardado (ultimo: $(git log -1 --format='%h %s' | cut -c1-70))"; fi
else aviso "$BASE no es repo git"; fi
echo "-- 6. Recursos --"
dk=$(df --output=pcent / | tail -1 | tr -dc 0-9)
if [ "$dk" -ge 95 ]; then mal "Disco al $dk%"; elif [ "$dk" -ge 85 ]; then aviso "Disco al $dk%"; else ok "Disco al $dk%"; fi
mem=$(free -m | awk '/^Mem:/{print $7}')
if [ "$mem" -lt 500 ]; then aviso "RAM disponible: ${mem} MB"; else ok "RAM disponible: ${mem} MB"; fi
ok "Carga: $(cut -d' ' -f1-3 /proc/loadavg) (2 nucleos)"
echo
if [ $ROJO -gt 0 ]; then echo "== RESULTADO: $ROJO problemas [X], $AMAR avisos [!] =="; exit 1
elif [ $AMAR -gt 0 ]; then echo "== RESULTADO: sin fallas, $AMAR avisos [!] para revisar =="
else echo "== RESULTADO: TODO BIEN =="; fi
