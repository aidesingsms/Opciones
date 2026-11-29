#!/bin/bash
cd /opt/opciones || exit 1
F=app/private/index.html
B=$F.bak.$(date +%s); cp "$F" "$B"; echo "Respaldo: $B"
python3 - <<'PY' || { echo "No se aplicó. Panel sin cambios."; exit 1; }
from pathlib import Path
p = Path("/opt/opciones/app/private/index.html"); s = p.read_text()
if "regla 15 min" in s:
    print("YA INSTALADO"); raise SystemExit(0)
a = "    let P = S.plans[tk][side];\n"
assert s.count(a) == 1, "ancla no encontrada: index.html no es la versión esperada"
b = a + r"""    if (!/BTC/.test(tk)) { // regla 15 min: gatillos desde 9:45 ET y recálculo cada 15 min (último 15:30)
      const f15 = globalThis.__r15f || (globalThis.__r15f = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }));
      const k15 = (ms) => { const o = {}; for (const x of f15.formatToParts(new Date(ms))) o[x.type] = x.value; const d = o.year + o.month + o.day, m = +o.hour * 60 + +o.minute; if (m < 570) return d + '-pre0'; if (m < 585) return 'pre'; if (m >= 945) return 'fin'; return d + '-' + (585 + Math.floor((m - 585) / 15) * 15); };
      const kNow = k15(Date.now()), tr15 = ((S.trades || {})[tk] || {})[side], libre = !tr15 || tr15.state === 'VIGILANDO';
      if (kNow === 'pre') { if (libre) S.plans[tk][side] = null; return libre ? null : P; }
      if (P && libre && kNow !== 'fin' && k15(P.madeAt || 0) !== kNow) { P = null; S.plans[tk][side] = null; }
      if (!P && kNow === 'fin') return null;
    }
"""
p.write_text(s.replace(a, b)); print("PARCHE OK")
PY
rm -rf /tmp/r15 && mkdir /tmp/r15
python3 - <<'PY'
import re
s = open('/opt/opciones/app/private/index.html').read()
for i, (attrs, b) in enumerate(re.findall(r'<script((?:(?!\bsrc=)[^>])*)>(.*?)</script>', s, re.S)):
    if 'json' in attrs: continue
    open(f"/tmp/r15/b{i}.{'mjs' if 'module' in attrs else 'js'}", 'w').write(b)
PY
OK=1
for f in /tmp/r15/*; do n=$(basename "$f"); docker compose exec -T app sh -c "cat > /tmp/$n && node --check /tmp/$n" < "$f" || OK=0; done
if [ "$OK" != 1 ]; then cp "$B" "$F"; echo "ERROR de sintaxis: restauré el respaldo, nada cambió."; exit 1; fi
docker compose up -d --build --no-deps app && docker compose restart motor && sleep 15 && docker compose logs --tail 5 motor && echo "=== OK regla 15 min ==="
