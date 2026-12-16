#!/usr/bin/env python3
"""flujo-ruta v1 — /oficina/flujo/ reenvía la API del servicio flujo (solo panel; Academy no la recibe).
Reemplazo exacto e idempotente, con respaldo .bak-quantiva2-AAAAMMDD-HHMMSS.
Uso: python3 parche_rutas.py [ruta oficina/servidor.py]
"""
import ast
import shutil
import sys
import time

RUTA = sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/oficina/servidor.py"
MARCA = "# flujo-ruta v1"


def reemplazar(t, a, b):
    if t.count(a) != 1:
        sys.exit(f"ABORTO: el texto de referencia aparece {t.count(a)} veces: {a.strip()[:70]}")
    return t.replace(a, b)


def main():
    s = open(RUTA, encoding="utf-8").read()
    if MARCA in s:
        print("servidor.py: sin cambios (ya tiene flujo-ruta v1)")
        return
    a = '''        if ruta == "/oficina/radar" or ruta.startswith("/oficina/radar/"):  # radar v1'''
    s = reemplazar(s, a, '''        if ruta.startswith("/oficina/flujo/"):  # flujo-ruta v1
            return self._flujo()
''' + a)
    a = '''    def _radar(self):'''
    s = reemplazar(s, a, '''    def _flujo(self):
        """Pasa la API del servicio flujo (operaciones con lado de Webull, solo lectura). flujo-ruta v1"""
        url = os.environ.get("FLUJO_URL", "http://flujo:8770") + self.path
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": "flujo sin respuesta"}).encode(), "application/json")

''' + a)
    ast.parse(s)
    shutil.copy2(RUTA, RUTA + ".bak-quantiva2-" + time.strftime("%Y%m%d-%H%M%S"))
    open(RUTA, "w", encoding="utf-8").write(s)
    print("servidor.py: ruta /oficina/flujo/ agregada")


if __name__ == "__main__":
    main()
