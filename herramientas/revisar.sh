#!/usr/bin/env bash
# Full server check before the open. Prints status only: no keys, no passwords, no tokens.
cd "$(dirname "$0")/.." || exit 1
ok()  { printf '  ✅ %s\n' "$*"; }
bad() { printf '  ❌ %s\n' "$*"; }
inf() { printf '  ·  %s\n' "$*"; }
echo "=== REVISION $(date -u '+%F %T UTC') · $(TZ=America/New_York date '+%F %T ET') ==="

echo "[1] Contenedores"
for s in caddy app datos; do
  st=$(docker compose ps --format '{{.Service}} {{.State}} {{.Status}}' 2>/dev/null | awk -v s=$s '$1==s')
  [[ "$st" == *running* ]] && ok "$st" || bad "$s: ${st:-no está corriendo}"
done
inf "versión del panel: $(grep -o '"version": "[^"]*"' app/package.json | cut -d'"' -f4)"
inf "reinicios: $(docker inspect -f '{{.Name}}={{.RestartCount}}' $(docker compose ps -q) 2>/dev/null | tr '\n' ' ')"

echo "[2] Seguridad del servidor"
ufw status | grep -q "Status: active" && ok "firewall activo: $(ufw status | awk '/ALLOW/ && !/v6/{print $1}' | tr '\n' ' ')" || bad "firewall INACTIVO"
systemctl is-active --quiet fail2ban && ok "fail2ban activo · IPs bloqueadas ahora: $(fail2ban-client status sshd 2>/dev/null | awk -F: '/Currently banned/{gsub(/ /,"",$2);print $2}')" || bad "fail2ban inactivo"
[ "$(sshd -T 2>/dev/null | awk '/^passwordauthentication/{print $2}')" = "no" ] && ok "SSH solo con llave" || bad "SSH acepta contraseña"
systemctl is-enabled --quiet unattended-upgrades && ok "actualizaciones automáticas" || bad "actualizaciones automáticas apagadas"
[ -f /var/run/reboot-required ] && inf "el sistema pide reiniciar (hacerlo fuera de horario de mercado)" || ok "no hay reinicio pendiente"
inf "puertos abiertos al exterior: $(ss -tlnH | awk '{print $4}' | grep -vE '^(127\.|\[::1\])' | sed 's/.*://' | sort -un | tr '\n' ' ')"

echo "[3] Configuración (.env y datos)"
[ "$(stat -c %a .env)" = "600" ] && ok ".env protegido (600)" || bad ".env con permisos $(stat -c %a .env)"
for k in SESSION_SECRET WEBULL_APP_KEY WEBULL_APP_SECRET ANTHROPIC_API_KEY; do
  n=$(awk -F= -v k=$k '$1==k{print length($2)}' .env); [ "${n:-0}" -gt 0 ] && ok "$k: $n caracteres" || inf "$k: vacío"
done
inf "usuarios del panel: $(docker compose exec -T app node adduser.js list 2>/dev/null | awk '{print $1"("$2")"}' | tr '\n' ' ')"
[ -d data/webull-token ] && ok "autorización de Webull guardada" || bad "sin autorización de Webull"
exp=$(docker compose logs datos 2>/dev/null | grep -o 'expires:[0-9]*' | tail -1 | cut -d: -f2)
[ -n "$exp" ] && inf "autorización de Webull vence: $(TZ=America/New_York date -d @$((exp/1000)) '+%F %H:%M ET') (ese día hay que aprobar de nuevo en la app)"

echo "[4] Conexiones"
h=$(docker compose exec -T app wget -qO- http://localhost:3000/salud 2>/dev/null)
echo "$h" | grep -q '"webull":true' && ok "puente de Webull responde" || bad "puente de Webull NO responde: $h"
st=$(docker compose exec -T datos python -c "import urllib.request,json;d=json.load(urllib.request.urlopen('http://localhost:8000/stream'));print(d['connected'],d['msgs'],d['error'])" 2>/dev/null)
[[ "$st" == True* ]] && ok "streaming conectado (mensajes, error): $st" || bad "streaming: $st"
cert=$(echo | openssl s_client -connect opciones.aidesing.com:443 -servername opciones.aidesing.com 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)
[ -n "$cert" ] && ok "certificado HTTPS válido hasta $cert (Caddy lo renueva solo)" || bad "no se pudo leer el certificado"

echo "[5] Recursos"
inf "disco: $(df -h / | awk 'NR==2{print $3" usados de "$2" ("$5")"}') · RAM: $(free -h | awk '/Mem/{print $3" de "$2}') · swap: $(free -h | awk '/Swap/{print $3" de "$2}')"
inf "carga: $(cut -d' ' -f1-3 /proc/loadavg) · encendido: $(uptime -p)"

echo "[6] Errores en las últimas 3 horas"
for s in app datos caddy; do
  n=$(docker compose logs --since 3h $s 2>/dev/null | grep -ciE 'error|exception|traceback'); [ "$n" -eq 0 ] && ok "$s: sin errores" || inf "$s: $n líneas con error (últimas abajo)"
  [ "$n" -gt 0 ] && docker compose logs --since 3h $s 2>/dev/null | grep -iE 'error|exception|traceback' | tail -3 | cut -c1-220 | sed 's/^/      /'
done
echo "=== FIN REVISION ==="
