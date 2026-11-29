#!/usr/bin/env bash
# ops/guardar.sh v1 - guarda el estado actual en git SIN claves ni bases.
set -euo pipefail
BASE="${BASE:-/opt/opciones}"; MSG="${1:-cambio manual $(date +%F-%H%M)}"
cd "$BASE"
[ -d .git ] || { echo "  [X] $BASE no es repo git (falta la fase 0)"; exit 1; }
grep -q '# agentes fase0 v1' .gitignore 2>/dev/null || { echo "  [X] Falta el .gitignore de la fase 0"; exit 1; }
git add -A
PROHIBIDOS='(^|/)\.env|\.db($|-)|\.sqlite|\.bak|(^|/)respaldo\.|^[^/]+/datos/|\.pem$|\.key$|^kronos/hf/|node_modules/'
M="$(git diff --cached --name-only | grep -E "$PROHIBIDOS" || true)"
if [ -n "$M" ]; then echo "$M" | head; git reset -q; echo "  [X] Archivos prohibidos: no se guardo nada"; exit 1; fi
C="$(git grep --cached -lIE 'sk-an[t]-|[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}' || true)"
if [ -n "$C" ]; then echo "$C"; git reset -q; echo "  [X] Hay claves/tokens en esos archivos: no se guardo nada"; exit 1; fi
G="$(git diff --cached --name-only -z | xargs -0 -r du -k 2>/dev/null | awk '$1>5120{print $2}' || true)"
if [ -n "$G" ]; then echo "$G"; git reset -q; echo "  [X] Archivos de mas de 5 MB: no se guardo nada"; exit 1; fi
if git diff --cached --quiet; then echo "  [OK] Sin cambios que guardar"; exit 0; fi
git commit -q -m "$MSG"
echo "  [OK] Guardado $(git rev-parse --short HEAD): $MSG"
git show --stat --format= HEAD | tail -12
