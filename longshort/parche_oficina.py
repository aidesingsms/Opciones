"""longshort v1 — agrega /oficina/longshort/ (proxy al servicio 'longshort') y la entrada en nav.js.
Uso: python3 parche_oficina.py <carpeta_oficina>   (reemplazo exacto, idempotente)"""
import ast
import os
import sys

D = sys.argv[1]
s = open(os.path.join(D, "servidor.py")).read()
if "# longshort v1" in s:
    print("servidor.py: sin cambios (ya tiene longshort v1)")
else:
    a = '''        if ruta == "/oficina/kronos" or ruta.startswith("/oficina/kronos/"):  # kronos-pagina v1'''
    b = '''        if ruta == "/oficina/longshort" or ruta.startswith("/oficina/longshort/"):  # longshort v1
            return self._longshort()
''' + a
    a2 = '''    def _nopciones(self):'''
    b2 = '''    def _longshort(self):
        """Pasa la página y la API de Long Short BTC (servicio 'longshort', solo lectura). longshort v1"""
        if self.path.split("?")[0] == "/oficina/longshort":
            self.send_response(302)
            self.send_header("Location", "/oficina/longshort/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("LONGSHORT_URL", "http://longshort:8750") + self.path
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Long Short BTC sin respuesta: {ex}"}).encode(),
                                "application/json")

''' + a2
    for x in (a, a2):
        if s.count(x) != 1:
            sys.exit(f"ABORTO: el texto de referencia aparece {s.count(x)} veces: {x[:60]}")
    s = s.replace(a, b).replace(a2, b2)
    ast.parse(s)
    open(os.path.join(D, "servidor.py"), "w").write(s)
    print("servidor.py: ruta /oficina/longshort/ agregada")

n = open(os.path.join(D, "nav.js")).read()
if "'longshort'" in n:
    print("nav.js: sin cambios")
else:
    a = """    { id: 'kronos',       t: 'Kronos',       i: '🔮', u: '/oficina/kronos/' },"""
    if n.count(a) != 1:
        sys.exit("ABORTO: nav.js no tiene la línea de Kronos exactamente una vez")
    n = n.replace(a, a + """\n    { id: 'longshort',    t: 'Long Short BTC', i: '⚖️', u: '/oficina/longshort/' },""")
    open(os.path.join(D, "nav.js"), "w").write(n)
    print("nav.js: entrada Long Short BTC agregada")
