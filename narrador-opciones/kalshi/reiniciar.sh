#!/bin/bash
# reinicia el bot de Kalshi en tmux "kalshi"; no lo hace si hay una operación abierta. Con --ver solo revisa.
cd /opt/polymarket/kalshi || exit 1
ABIERTAS=$(python3 -c '
import csv
print(sum(1 for r in csv.DictReader(open("datos/kalshi_operaciones.csv")) if r["modo"] == "real" and float(r["llenado"] or 0) > 0 and not r["pnl"]))') || { echo "No pude leer las operaciones: no reinicio."; exit 1; }
[ "$ABIERTAS" = 0 ] || { echo "Hay $ABIERTAS operación abierta. Espera al cierre de la ventana y prueba otra vez."; exit 1; }
echo "Sin operaciones abiertas."
[ "$1" = "--ver" ] && exit 0
corre() { pgrep -f "^./venv/bin/python bot_kalshi.py" >/dev/null; }
if corre; then
  tmux send-keys -t kalshi C-c
  for _ in $(seq 15); do corre || break; sleep 1; done
  corre && { echo "El bot no se detuvo: no arranco otro."; exit 1; }
fi
sleep 1
tmux has-session -t kalshi 2>/dev/null || tmux new-session -d -s kalshi
tmux send-keys -t kalshi "clear; /opt/polymarket/kalshi/correr.sh bot_kalshi.py" Enter
exec tmux attach -t kalshi
