#!/usr/bin/env python3
"""pendientes v1 — pm-sombra no pierde ventanas al reiniciarse (12-dic-2026):
  - al apagarse (SIGTERM de systemd) guarda las ventanas que esperan su liquidación en datos/pendientes.json
  - al arrancar las retoma (sin duplicar las que ya estén en sombra.csv) y termina de liquidarlas
  - revisar_settlements ya no vacía la lista mientras consulta (un apagado en ese momento no las pierde)
Uso: python3 parche_pendientes.py [ruta sombra.py]  (idempotente; respalda antes de escribir; compila antes de guardar)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/polymarket/sombra.py")
MARCA = "pendientes v1"
CAMBIOS = [
    ("import csv, json, math, os, sys, time, logging, threading\n", "import csv, json, math, os, sys, time, logging, threading, signal   # pendientes v1: signal\n"),
    ("MERCADOS = os.path.join(DATOS, \"mercados.jsonl\")\n",
     "MERCADOS = os.path.join(DATOS, \"mercados.jsonl\")\nPENDIENTES_F = os.path.join(DATOS, \"pendientes.json\")   # pendientes v1\n"),
    ("        os.makedirs(DATOS, exist_ok=True)\n        migrar_csv()\n",
     "        os.makedirs(DATOS, exist_ok=True)\n        migrar_csv()\n        self.cargar_pendientes()   # pendientes v1\n"),
    ("    def revisar_settlements(self):\n        if time.time() < self.pm.pausa_hasta:\n            return\n        now, quedan = self.ahora(), []\n        lista, self.pendientes = self.pendientes, []\n",
     "    def cargar_pendientes(self):\n"
     "        \"\"\"pendientes v1: retoma las ventanas que esperaban liquidación cuando la sombra se apagó.\"\"\"\n"
     "        if not os.path.exists(PENDIENTES_F):\n"
     "            return\n"
     "        try:\n"
     "            with open(PENDIENTES_F) as f:\n"
     "                guardadas = json.load(f)\n"
     "            with open(CSV) as f:\n"
     "                ya = {(r.get(\"ventana\"), r.get(\"inicio_utc\"), r.get(\"activo\")) for r in csv.DictReader(f)}\n"
     "            nuevas = [(d, fl) for d, fl in guardadas if (fl.get(\"ventana\"), fl.get(\"inicio_utc\"), fl.get(\"activo\")) not in ya]\n"
     "            self.pendientes.extend(nuevas)\n"
     "            os.replace(PENDIENTES_F, PENDIENTES_F + \".usado\")\n"
     "            log.info(\"Retomo %d ventanas pendientes de liquidar (de %d guardadas)\", len(nuevas), len(guardadas))\n"
     "        except (OSError, ValueError) as e:\n"
     "            log.warning(\"No pude retomar los pendientes: %s\", e)\n\n"
     "    def guardar_pendientes(self):\n"
     "        with open(PENDIENTES_F, \"w\") as f:\n"
     "            json.dump(list(self.pendientes), f)\n"
     "        log.info(\"Apagado: %d ventanas pendientes guardadas en %s\", len(self.pendientes), os.path.basename(PENDIENTES_F))\n\n"
     "    def revisar_settlements(self):\n        if time.time() < self.pm.pausa_hasta:\n            return\n        now, quedan = self.ahora(), []\n"
     "        lista = list(self.pendientes)   # pendientes v1: la lista no se vacía mientras se consulta\n"),
    ("            self.escribir(fila)\n        self.pendientes.extend(quedan)\n",
     "            self.escribir(fila)\n"
     "        ids = {id(x[1]) for x in lista}\n"
     "        self.pendientes = [x for x in self.pendientes if id(x[1]) not in ids] + quedan   # pendientes v1: conserva las que llegaron mientras tanto\n"),
    ("    m = Motor(Polymarket())\n",
     "    m = Motor(Polymarket())\n"
     "    def _apagar(sig, frm):   # pendientes v1: systemd envía SIGTERM al detener o reiniciar\n"
     "        try:\n"
     "            m.guardar_pendientes()\n"
     "        finally:\n"
     "            os._exit(0)\n"
     "    signal.signal(signal.SIGTERM, _apagar)\n"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: pendientes v1 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        if t.count(ref) != 1:
            print(f"ABORTO: la referencia aparece {t.count(ref)} veces: {ref[:90]!r}")
            return 1
        t = t.replace(ref, nuevo)
    compile(t, str(RUTA), "exec")
    resp = RUTA.with_name(RUTA.name + ".bak-pendientes-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("pendientes v1 aplicado · respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
