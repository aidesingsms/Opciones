#!/usr/bin/env bash
# Parche Lab 2 · salidas nuevas: FALLIDA del motor (control), FALLIDA tolerante (2 cierres) y corredor
# Requiere parche-lab-precios.sh ya instalado. Toca solo lab/lab.py (con respaldo) y reinicia SOLO el lab.
# Uso en la VPS:  bash /opt/opciones/parche-lab-salidas.sh
set -euo pipefail
cd /opt/opciones
TS=$(date +%Y%m%d-%H%M%S)
cp lab/lab.py "lab/lab.py.bak-$TS"; echo "1) Respaldo: lab/lab.py.bak-$TS"
cat > /tmp/parche_lab2.py <<'PYEOF'
import sys
from pathlib import Path
p = Path(sys.argv[1]); s = p.read_text()
if '"corredor"' in s:
    print("lab.py ya tiene las salidas FALLIDA/corredor"); sys.exit(0)
assert "LAB_PRECIOS" in s, "falta el parche anterior (parche-lab-precios.sh)"
def rep(a, b):
    global s
    assert s.count(a) == 1, "no encuentro: " + a[:60]
    s = s.replace(a, b)
rep('''    if salida == "30min":''', '''    if salida in ("fallida1", "fallida2"):     # FALLIDA por cierres de 3 min + 50% parcial y stop a entrada
        nec = 1 if salida == "fallida1" else int(os.environ.get("LAB_FALLIDA_N", "2"))
        e, lado = float(t["entrada"]), (1 if t["direccion"] == "CALL" else -1)
        k0, kact, ult, malos, tocada = vela_idx(t["_t"]), None, None, 0, False
        for (d, p), r in zip(cam, R):
            k = vela_idx(d)
            if kact is not None and k != kact and not tocada and kact > k0:   # cerró la vela kact
                malos = malos + 1 if lado * (ult - e) < 0 else 0
                if malos >= nec:
                    return r_de(t, ult)
            kact, ult = k, p
            if not tocada:
                if r <= -1: return -1.0
                if rp and r >= rp: tocada = True
            else:
                if r <= 0: return 0.5 * rp
                if rf and r >= rf: return 0.5 * rp + 0.5 * rf
        return 0.5 * rp + 0.5 * R[-1] if tocada else R[-1]
    if salida == "corredor":                    # 50% parcial, 25% final, 25% con trailing a 1R
        if not rp or not rf or rf <= rp: return None
        fase, mx = 0, 0.0
        for r in R:
            if fase == 0:
                if r <= -1: return -1.0
                if r >= rp: fase = 1
            if fase == 1:
                if r <= 0: return 0.5 * rp
                if r >= rf: fase, mx = 2, r
            if fase == 2:
                mx = max(mx, r); tope = max(0.0, mx - 1)
                if r <= tope: return 0.5 * rp + 0.25 * rf + 0.25 * tope
        return {0: R[-1], 1: 0.5 * rp + 0.5 * R[-1], 2: 0.5 * rp + 0.25 * rf + 0.25 * R[-1]}[fase]
    if salida == "30min":''')
rep('''def simular(t, precios, salida):''', '''def vela_idx(d):
    """Número de vela de 3 min desde las 9:30 ET."""
    return int(((d.hour * 60 + d.minute) - 570) * 60 + d.second) // (VELA_MIN * 60)


def simular(t, precios, salida):''')
rep('''              "tiempo": f"por tiempo''', '''              "fallida1": "FALLIDA del motor (1 cierre) · control",
              "fallida2": f"FALLIDA tolerante ({os.environ.get('LAB_FALLIDA_N', '2')} cierres)",
              "corredor": "corredor (50% parcial, 25% final, 25% trailing)",
              "tiempo": f"por tiempo''')
p.write_text(s); print("lab.py: salidas FALLIDA y corredor agregadas")
PYEOF
echo "2) Parchando lab.py"
if ! python3 /tmp/parche_lab2.py lab/lab.py || ! python3 -m py_compile lab/lab.py; then
  cp "lab/lab.py.bak-$TS" lab/lab.py; echo "❌ No coincide o hay error de sintaxis: restauré lab.py"; exit 1
fi
echo "3) Reiniciando SOLO el lab"
docker compose up -d --build --no-deps lab; sleep 4
echo "4) Corrida"
docker compose exec -T lab python lab.py --ahora || echo "⚠️ La corrida falló: pega esta salida en el chat"
echo; echo "5) Cada salida sobre los MISMOS trades (con precios), por cómo cerró el motor"
docker compose exec -T lab python -c "
import lab,collections as C
t,p,_=lab.cargar(); S=['fallida1','fallida2','final','trailing','corredor']; d=C.defaultdict(list)
for q in t:
  v=[lab.simular(q,p,s) for s in S]
  if None not in v: d[str(q.get('resultado') or q.get('motivo_cierre'))].append([float(q['r_final'])]+v)
H=['motor']+S; print(f\"{'cierre':<9}{'n':>4} \"+' '.join(f'{h:>9}' for h in H))
tot=[]
for k,v in sorted(d.items(),key=lambda x:-len(x[1])):
  tot+=v; print(f'{k:<9}{len(v):>4} '+' '.join(f'{sum(x[i] for x in v)/len(v):>+9.2f}' for i in range(len(H))))
print(f\"{'TOTAL':<9}{len(tot):>4} \"+' '.join(f'{sum(x[i] for x in tot)/len(tot):>+9.2f}' for i in range(len(H))))
"
echo
echo "✅ Listo. Para volver atrás:"
echo "   cd /opt/opciones && cp lab/lab.py.bak-$TS lab/lab.py && docker compose up -d --build --no-deps lab"
