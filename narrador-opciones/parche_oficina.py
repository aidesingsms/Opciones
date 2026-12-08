#!/usr/bin/env python3
"""narrador-opciones-ruta v1: agrega /oficina/narrador-opciones/ a oficina/servidor.py (proxy al servicio)."""
import sys
p = sys.argv[1]
s = open(p, encoding="utf-8").read()
MARCA = "narrador-opciones-ruta v1"
if MARCA in s:
    print("servidor.py ya tenía la ruta"); sys.exit(0)
a = '        if ruta == "/oficina/narrador" or ruta.startswith("/oficina/narrador/"):  # narrador-oficina v1\n'
b = '    def _narrador(self):\n'
if s.count(a) != 1 or s.count(b) != 1:
    sys.exit("servidor.py no coincide con lo esperado; no se tocó")
s = s.replace(a, '        if ruta == "/oficina/narrador-opciones" or ruta.startswith("/oficina/narrador-opciones/"):  # ' + MARCA + '\n'
              '            return self._nopciones()\n' + a)
s = s.replace(b, '''    def _nopciones(self):
        """Pasa la página y la API de Narrador Opciones (servicio 'narrador-opciones', solo lectura). ''' + MARCA + '''"""
        if self.path.split("?")[0] == "/oficina/narrador-opciones":
            self.send_response(302)
            self.send_header("Location", "/oficina/narrador-opciones/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("NOPC_URL", "http://narrador-opciones:8650") + self.path
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Narrador Opciones sin respuesta: {ex}"}).encode(),
                                "application/json")

''' + b)
open(p, "w", encoding="utf-8").write(s)
print("ruta agregada")
