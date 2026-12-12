#!/usr/bin/env python3
"""modelo v2 — mejoras al cálculo de probabilidad de Bitcoin Polymarket (pm-sombra), aprobadas por Orlando el 12-dic-2026.
Estudio: narrador-opciones/estudios/btc/estudio_modelo_btc.py (2,520 ventanas con precio oficial de Polymarket):
  - el cierre de Polymarket es el PROMEDIO de los 60 precios BRTI del último minuto: el tiempo efectivo que queda es
    (minutos − 2/3) y, dentro del último minuto, minutos³/3  → el modelo dejaba de ser demasiado prudente en 5m
  - volatilidad ponderada (EWMA λ=0.94) de las últimas 60 velas de 1 min, en vez de la desviación de 30 velas
  Brier 5m 0.1164 → 0.1096 (−6 %), 15m 0.1369 → 0.1341 (−2 %); con ≥80 %: dice 94.3 % y pasa 95.6 % (antes 92.5 % → 96.6 %).
Además: se guarda el objetivo OFICIAL de Polymarket (priceToBeat, BRTI) y la probabilidad del modelo viejo (p_viejo) para
comparar, y se registra el precio de Polymarket de cada ventana cada 10 s en datos/pm_precios.csv (con la probabilidad nueva
y la vieja) para estudiar "entrar antes", cuando Polymarket todavía paga más.
La regla de bloqueo (35 % de la ventana y 80 %) no cambia; ahora usa la probabilidad nueva.
Uso: python3 parche_modelo_v2.py [ruta sombra.py]   (idempotente; respalda antes de escribir; compila antes de guardar)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/polymarket/sombra.py")
MARCA = "modelo v2"
CAMBIOS = [
    # 1) modelo nuevo + el viejo para comparar
    ("def sigma1(cerradas):\n", "def sigma1_v0(cerradas):   # modelo v1 (se conserva para comparar: p_viejo)\n"),
    ("def prob_up(px, objetivo, cerradas, ms_restantes):\n    minutos = max(0.05, ms_restantes / 60000)\n    return phi(math.log(px / objetivo) / (sigma1(cerradas) * math.sqrt(minutos)))\n",
     "def prob_up_v0(px, objetivo, cerradas, ms_restantes):   # modelo v1\n    minutos = max(0.05, ms_restantes / 60000)\n"
     "    return phi(math.log(px / objetivo) / (sigma1_v0(cerradas) * math.sqrt(minutos)))\n\n\n"
     "# modelo v2: volatilidad ponderada de 60 velas y cierre = promedio de los 60 precios del último minuto (como liquida Polymarket)\n"
     "EW_LAMBDA, EW_N = 0.94, 60\n\n\n"
     "def sigma1(cerradas):\n"
     "    c = [b[\"c\"] for b in cerradas[-(EW_N + 1):]]\n"
     "    lr = [math.log(c[i + 1] / c[i]) for i in range(len(c) - 1) if c[i] > 0]\n"
     "    if len(lr) < 5:\n"
     "        return SIGMA_MIN\n"
     "    s2 = wt = 0.0\n"
     "    for i, x in enumerate(reversed(lr)):\n"
     "        s2 += (EW_LAMBDA ** i) * x * x; wt += EW_LAMBDA ** i\n"
     "    return max(math.sqrt(s2 / wt), SIGMA_MIN)\n\n\n"
     "def minutos_efectivos(ms_restantes):\n"
     "    \"\"\"El cierre es el promedio del último minuto: su varianza equivale a (minutos − 2/3); dentro del último minuto, ≈ min³/3.\"\"\"\n"
     "    m = ms_restantes / 60000\n"
     "    return max(0.002, m - 2 / 3 if m >= 1 else m ** 3 / 3)\n\n\n"
     "def prob_up(px, objetivo, cerradas, ms_restantes):\n"
     "    return phi(math.log(px / objetivo) / (sigma1(cerradas) * math.sqrt(minutos_efectivos(ms_restantes))))\n"),
    # 2) columnas nuevas
    ("\"iman_atras_dist\", \"iman_adel_dist\", \"compresion15\"]",
     "\"iman_atras_dist\", \"iman_adel_dist\", \"compresion15\", \"p_viejo\", \"objetivo_oficial\"]   # modelo v2"),
    ("BBO_CADA = 20000 ", "BBO_CADA = 10000 "),
    # 3) precio oficial de inicio (priceToBeat) al encontrar el mercado
    ("        self.c = cliente\n        self.resuelto = {}\n",
     "        self.c = cliente\n        self.resuelto = {}\n        self.ptb = {}          # modelo v2: slug -> precio oficial de inicio (BRTI)\n"),
    ("            self.resuelto[k] = s\n            with open(MERCADOS, \"a\") as f:\n",
     "            self.resuelto[k] = s\n"
     "            try:   # modelo v2\n"
     "                mk = det.get(\"market\", det) if isinstance(det, dict) else {}\n"
     "                self.ptb[s] = float(((mk.get(\"assetPriceTerms\") or {}).get(\"priceToBeat\") or {}).get(\"value\"))\n"
     "            except (TypeError, ValueError, AttributeError):\n"
     "                pass\n"
     "            with open(MERCADOS, \"a\") as f:\n"),
    ("                if C.slug:\n                    log.info(\"Mercado %s %sm %s -> %s\", C.activo, C.w, iso(C.inicio), C.slug)\n",
     "                if C.slug:\n                    C.ptb = self.pm.ptb.get(C.slug)   # modelo v2\n"
     "                    log.info(\"Mercado %s %sm %s -> %s · objetivo oficial %s\", C.activo, C.w, iso(C.inicio), C.slug, C.ptb)\n"),
    # 4) registro del precio de Polymarket durante la ventana
    ("                self.pm_vivo[C.slug] = (self.ahora(), bid, ask, last)\n",
     "                self.pm_vivo[C.slug] = (self.ahora(), bid, ask, last)\n                self.registrar_pm(C, bid, ask, last)   # modelo v2\n"),
    ("    def ventanas_de(self, activo, now):\n",
     "    def registrar_pm(self, C, bid, ask, last):\n"
     "        \"\"\"modelo v2: precio de Polymarket de la ventana cada ~10 s, con la probabilidad nueva y la vieja (para estudiar entrar antes).\"\"\"\n"
     "        try:\n"
     "            U, now = self.ult.get(C.activo), self.ahora()\n"
     "            if not U or len(U.get(\"cerradas\") or []) < 6:\n"
     "                return\n"
     "            rest = C.inicio + C.w * 60000 - now\n"
     "            p, pv = prob_up(U[\"px\"], C.objetivo, U[\"cerradas\"], rest), prob_up_v0(U[\"px\"], C.objetivo, U[\"cerradas\"], rest)\n"
     "            nuevo = not os.path.exists(PM_PRECIOS)\n"
     "            with open(PM_PRECIOS, \"a\", newline=\"\") as f:\n"
     "                w = csv.writer(f)\n"
     "                if nuevo:\n"
     "                    w.writerow([\"ts_utc\", \"activo\", \"slug\", \"ventana\", \"seg\", \"bid\", \"ask\", \"last\", \"px\", \"objetivo\", \"objetivo_oficial\", \"p_up\", \"p_up_viejo\", \"lock\"])\n"
     "                w.writerow([iso(now) + f\":{int(now / 1000) % 60:02d}\", C.activo, C.slug, f\"{C.w}m\", round((now - C.inicio) / 1000), fmt(bid), fmt(ask), fmt(last),\n"
     "                            round(U[\"px\"], 4), round(C.objetivo, 4), getattr(C, \"ptb\", \"\") or \"\", round(p, 4), round(pv, 4), (C.lock or {}).get(\"lado\", \"\")])\n"
     "        except Exception as e:  # noqa: BLE001 — el registro nunca frena a la sombra\n"
     "            log.warning(\"registro de precios PM: %s\", e)\n\n"
     "    def ventanas_de(self, activo, now):\n"),
    # 5) p_viejo en el bloqueo y columnas en la fila
    ("            p = prob_up(px, C.objetivo, cerradas, st + ms - now)\n            lado, pl = (\"UP\", p) if p >= 0.5 else (\"DOWN\", 1 - p)\n",
     "            p = prob_up(px, C.objetivo, cerradas, st + ms - now)\n            lado, pl = (\"UP\", p) if p >= 0.5 else (\"DOWN\", 1 - p)\n"
     "            pv = prob_up_v0(px, C.objetivo, cerradas, st + ms - now)   # modelo v2: el viejo, para comparar\n"),
    ("                          \"compresion15\": (COMP.get(activo) or {}).get(\"razon\", \"\")}\n",
     "                          \"compresion15\": (COMP.get(activo) or {}).get(\"razon\", \"\"),\n"
     "                          \"p_viejo\": round(pv if lado == \"UP\" else 1 - pv, 4)}   # modelo v2\n"),
    ("                **{k: (L.get(k, \"\") if L else \"\") for k in CAMPOS_CTX + CAMPOS_NIV + [\"compresion15\"]}}\n",
     "                **{k: (L.get(k, \"\") if L else \"\") for k in CAMPOS_CTX + CAMPOS_NIV + [\"compresion15\", \"p_viejo\"]},\n"
     "                \"objetivo_oficial\": getattr(C, \"ptb\", \"\") or \"\"}   # modelo v2\n"),
    ("MERCADOS = os.path.join(DATOS, \"mercados.jsonl\")\n",
     "MERCADOS = os.path.join(DATOS, \"mercados.jsonl\")\nPM_PRECIOS = os.path.join(DATOS, \"pm_precios.csv\")   # modelo v2\n"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: modelo v2 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        if t.count(ref) != 1:
            print(f"ABORTO: la referencia aparece {t.count(ref)} veces: {ref[:90]!r}")
            return 1
        t = t.replace(ref, nuevo)
    compile(t, str(RUTA), "exec")
    resp = RUTA.with_name(RUTA.name + ".bak-modelov2-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("modelo v2 aplicado · respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
