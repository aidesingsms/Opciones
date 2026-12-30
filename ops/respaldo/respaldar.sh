#!/usr/bin/env bash
# respaldo v1 — copia cifrada del proyecto para el PC de Orlando (viaja por Syncthing).
# Cifra con la clave PÚBLICA de clave-publica.txt: el VPS puede crear respaldos, pero no abrirlos.
# Uso: respaldar.sh diario   (código, claves y bases, sin cadena.db)
#      respaldar.sh cadena   (solo cadena.db, pesa más de 1 GB)
set -euo pipefail
export LC_ALL=C; umask 077
MODO="${1:-diario}"
BASE=/opt/opciones
AQUI="$(cd "$(dirname "$0")" && pwd)"
CLAVE="${CLAVE:-$AQUI/clave-publica.txt}"
DESTINO="${DESTINO:-$BASE/respaldos/salida}"
AGE=/opt/herramientas/age/age   # 1.3 o más nueva: la llave de Orlando es postcuántica (age1pq1...)
GUARDAR_DIARIO=7; GUARDAR_CADENA=2; LIBRE_MIN_KB=$((6 * 1024 * 1024))

falla() { echo "$(date -u +%FT%TZ) [X] $*" >&2; exit 1; }
[ -x "$AGE" ] || falla "falta age en $AGE"
[ -s "$CLAVE" ] || falla "falta la clave pública en $CLAVE"
grep -qE '^age1(pq1)?[a-z0-9]{58,}$' "$CLAVE" || falla "clave-publica.txt no contiene una clave pública age válida"
! grep -q 'AGE-SECRET-KEY' "$CLAVE" || falla "clave-publica.txt contiene una clave PRIVADA: bórrala de aquí"
[ -d "$DESTINO" ] || falla "no existe $DESTINO"
[ "$(df -Pk "$BASE" | awk 'NR==2{print $4}')" -gt "$LIBRE_MIN_KB" ] || falla "queda poco disco"

TMP="$(mktemp -d /var/tmp/respaldo.XXXXXX)"; PARCIAL=""
trap 'rm -rf "$TMP" "$TMP.lista"; [ -z "$PARCIAL" ] || rm -f "$PARCIAL"' EXIT

copiar_db() { # copia coherente aunque el servicio esté escribiendo, y revisada. Sufijo .copia porque tar excluye los *.db en uso
  local d="$TMP/bases$1.copia"; mkdir -p "$(dirname "$d")"
  sqlite3 "file:$1?mode=ro" ".timeout 30000" "vacuum into '$d'" || falla "no se pudo copiar $1"
  [ "$(sqlite3 "$d" 'pragma quick_check')" = ok ] || falla "copia dañada de $1"
}

LISTA=()
case "$MODO" in
  diario)
    GUARDAR=$GUARDAR_DIARIO
    while IFS= read -r f; do copiar_db "$f"; done < <(find "$BASE" -xdev -name '*.db' -size +0 \
      -not -path '*/node_modules/*' -not -path "$BASE/respaldos/*" -not -path "$BASE/cadena/datos/cadena.db" -not -path '*/obsidian/datos/sync/*' | sort)
    crontab -l > "$TMP/crontab-root.txt" 2>/dev/null || true
    # Nombre y forma de recrear los contenedores, sin los valores de las variables
    docker ps -a --format '{{.Names}} {{.Image}} {{.Status}}' > "$TMP/contenedores.txt"
    for r in opt/opciones root/gatillos-puente root/agente-futuros root/.ssh root/.claude/rules root/.claude/settings.json root/.claude/projects/-opt-opciones/memory \
      opt/herramientas/devops opt/herramientas/navegador/captura.py opt/herramientas/navegador/sesion opt/herramientas/navegador/tradier-real \
      usr/local/bin/captura etc/cron.d etc/systemd/system/pacheco-acciones.service \
      var/lib/docker/volumes/opciones_caddy_data var/lib/docker/volumes/opciones_caddy_config; do
      if [ -e "/$r" ]; then LISTA+=("$r"); else echo "[!] no existe /$r, se omite"; fi
    done ;;
  cadena) GUARDAR=$GUARDAR_CADENA; copiar_db "$BASE/cadena/datos/cadena.db" ;;
  *) falla "modo desconocido: $MODO" ;;
esac

NOMBRE="$MODO-$(date -u +%Y%m%d-%H%M%S).tar.zst.age"; PARCIAL="$DESTINO/.$NOMBRE.tmp"
# tar devuelve 1 si un log creció mientras lo leía (aceptable); 2 o más es un error de verdad.
{ tar -c --warning=no-file-changed --exclude='*.db' --exclude='*.db-*' --exclude='*.bak*' --exclude='respaldo.*' --exclude='node_modules' --exclude='__pycache__' \
    --exclude='opt/opciones/respaldos' --exclude='opt/opciones/kronos/hf' -C / "${LISTA[@]}" --no-wildcards -C "$TMP" . || [ $? -eq 1 ]; } \
  | tee >(tar -t > "$TMP.lista") | nice -n 15 zstd -q -T1 -6 | "$AGE" -R "$CLAVE" -o "$PARCIAL"
[ -s "$PARCIAL" ] || falla "el respaldo salió vacío"
# Lo que entró de verdad en el archivo, no lo que se quiso meter
for _ in 1 2 3 4 5; do [ "$(tail -c1 "$TMP.lista" | wc -l)" = 1 ] && break; sleep 1; done
ESPERADAS=$(find "$TMP" -name '*.copia' | wc -l); DENTRO=$(grep -c '\.copia$' "$TMP.lista" || true)
[ "$ESPERADAS" -gt 0 ] && [ "$ESPERADAS" = "$DENTRO" ] || falla "faltan bases en el respaldo: $DENTRO de $ESPERADAS"
[ "$MODO" != diario ] || grep -qx 'opt/opciones/.env' "$TMP.lista" || falla "falta opt/opciones/.env en el respaldo"
chown 1000:1000 "$PARCIAL"; chmod 600 "$PARCIAL"
mv "$PARCIAL" "$DESTINO/$NOMBRE"; PARCIAL=""
ls -1t "$DESTINO/$MODO"-*.tar.zst.age | tail -n +$((GUARDAR + 1)) | xargs -r rm -f --
echo "$(date -u +%FT%TZ) [OK] $NOMBRE $(du -h "$DESTINO/$NOMBRE" | cut -f1) · $DENTRO bases"
