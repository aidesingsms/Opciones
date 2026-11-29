#!/usr/bin/env bash
# Parche Lab · lee los precios de Vigía (bot.db), entra al cierre de la vela y agrega la salida por tiempo
# Uso en la VPS:  bash /opt/opciones/parche-lab-precios.sh
# Toca solo lab/lab.py y el bloque 'lab' del docker-compose.override.yml (con respaldo).
# Reinicia SOLO el lab. No toca motor, Vigía, registro ni oficina. bot.db se abre en modo solo lectura.
set -euo pipefail
cd /opt/opciones
O=docker-compose.override.yml; TS=$(date +%Y%m%d-%H%M%S)
[ -f lab/lab.py ] && [ -f "$O" ] && [ -f bot/datos/bot.db ] || { echo "❌ Falta lab/lab.py, $O o bot/datos/bot.db"; exit 1; }
cp lab/lab.py "lab/lab.py.bak-$TS"; cp "$O" "$O.bak-$TS"
echo "1) Respaldo: lab/lab.py.bak-$TS y $O.bak-$TS"
restaurar(){ cp "lab/lab.py.bak-$TS" lab/lab.py; cp "$O.bak-$TS" "$O"; echo "↩️  Restauré los respaldos"; }
cat > /tmp/parche_lab.py <<'PYEOF'
import sys
from pathlib import Path
p = Path(sys.argv[1]); s = p.read_text()
if "LAB_PRECIOS" in s:
    print("lab.py ya tiene el parche"); sys.exit(0)
def rep(a, b):
    global s
    assert s.count(a) == 1, "no encuentro: " + a[:60]
    s = s.replace(a, b)
rep('DB = os.environ.get("LAB_DB", "/app/datos/lab.db")\n',
    'DB = os.environ.get("LAB_DB", "/app/datos/lab.db")\n'
    'PRECIOS_DB = os.environ.get("LAB_PRECIOS", "/fuentes/bot/bot.db")          # precios cada 15 s que guarda Vigía\n'
    'VELA_MIN = int(os.environ.get("LAB_VELA_MIN", "3"))                         # ts = apertura de la vela; se entra al cierre\n'
    'TIEMPO_MIN = float(os.environ.get("LAB_TIEMPO_MIN", "6"))                   # salida por tiempo: minutos para arrancar\n'
    'TIEMPO_R = float(os.environ.get("LAB_TIEMPO_R", "0.3"))                     # ... y R mínimo a favor en ese tiempo\n')
rep('''        for k in precios:
            precios[k].sort()
    c.close()
''', '''    c.close()
    # precios de Vigía (bot.db, ts en ms): solo lectura, solo los días con trades
    if trades and os.path.exists(PRECIOS_DB):
        try:
            cb = con_ro(PRECIOS_DB)
            dias = {t["_dia"] for t in trades}
            desde = int((min(t["_t"] for t in trades) - timedelta(days=1)).timestamp() * 1000)
            vistos = {(k, d) for k, v in precios.items() for d, _ in v}
            for r in cb.execute("select ticker, ts, precio from precios where ts >= ?", (desde,)):
                d = ts_et(r["ts"])
                if d and r["precio"] and d.date().isoformat() in dias and (r["ticker"], d) not in vistos:
                    precios[(r["ticker"], d.date().isoformat())].append((d, float(r["precio"])))
            cb.close()
        except Exception as e:
            log("precios de Vigía:", repr(e)[:200])
    for k in precios:
        precios[k].sort()
''')
rep('''    fin = t["_t"].replace(hour=15, minute=58, second=0)
    return [p for d, p in pts if t["_t"] <= d <= fin]
''', '''    ini = t["_t"] + timedelta(minutes=VELA_MIN)          # se entra al cierre de la vela, no en su apertura
    fin = t["_t"].replace(hour=15, minute=58, second=0)
    return [(d, p) for d, p in pts if ini <= d <= fin]
''')
rep('''    path = camino(t, precios)
    if len(path) < 20:
        return None
''', '''    cam = camino(t, precios)
    if len(cam) < 20:
        return None
    path = [p for _, p in cam]
''')
rep('''    if salida == "30min":''', '''    if salida == "tiempo":                      # si en TIEMPO_MIN no llega a +TIEMPO_R, sale; si arranca, 50% parcial + stop a entrada
        t0, mx, tocada = cam[0][0], -9.0, False
        for (d, _), r in zip(cam, R):
            mx = max(mx, r)
            if not tocada:
                if r <= -1: return -1.0
                if rp and r >= rp: tocada = True; continue
                if mx < TIEMPO_R and (d - t0).total_seconds() >= TIEMPO_MIN * 60: return r
            else:
                if r <= 0: return 0.5 * rp
                if rf and r >= rf: return 0.5 * rp + 0.5 * rf
        return 0.5 * rp + 0.5 * R[-1] if tocada else R[-1]
    if salida == "30min":''')
rep('''"30min": "cierre a los 30 min"}''', '''"30min": "cierre a los 30 min",
              "tiempo": f"por tiempo ({TIEMPO_MIN:g} min sin +{TIEMPO_R:g}R) + parcial"}''')
rep('''    con = sum(1 for t in trades if len(camino(t, precios)) >= 20)''',
    '''    print(f"precios de Vigía ({PRECIOS_DB}): {sum(len(v) for v in precios.values())} en días con trades")
    con = sum(1 for t in trades if len(camino(t, precios)) >= 20)''')
p.write_text(s); print("lab.py parchado")
PYEOF
echo "2) Parchando lab.py"
python3 /tmp/parche_lab.py lab/lab.py || { echo "❌ lab.py no coincide con lo esperado"; restaurar; exit 1; }
python3 -m py_compile lab/lab.py || { echo "❌ Error de sintaxis"; restaurar; exit 1; }
echo "3) Montando bot/datos en el servicio lab"
python3 - "$O" <<'PYEOF'
import sys, re
p = sys.argv[1]; s = open(p).read()
if "/fuentes/bot" in s:
    print("   ya estaba montado"); sys.exit(0)
m = re.search(r"(?m)^  lab:\n(?:(?!^  \S).*\n)*?(^( +)- \./registro/datos:/fuentes/registro.*\n)", s)
assert m, "no encuentro el volumen de registro en el bloque lab"
ind = m.group(2)
s = s[:m.end(1)] + f"{ind}- ./bot/datos:/fuentes/bot\n" + s[m.end(1):]
open(p, "w").write(s); print("   agregado ./bot/datos:/fuentes/bot")
PYEOF
docker compose config -q || { echo "❌ Compose inválido"; restaurar; exit 1; }
echo "4) Reiniciando SOLO el lab"
docker compose up -d --build --no-deps lab
sleep 4
echo "5) Diagnóstico"
docker compose exec -T lab python lab.py --diagnostico | tail -3
echo "6) Corrida con las salidas nuevas"
docker compose exec -T lab python lab.py --ahora || echo "⚠️ La corrida falló: pega esta salida en el chat"
echo
echo "✅ Listo. Para volver atrás:"
echo "   cd /opt/opciones && cp lab/lab.py.bak-$TS lab/lab.py && cp $O.bak-$TS $O && docker compose up -d --build --no-deps lab"
