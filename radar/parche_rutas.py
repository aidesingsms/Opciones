#!/usr/bin/env python3
"""radar v1 — rutas para ver el radar (reemplazo exacto, idempotente):
  oficina:   /oficina/radar/ (página y API del servicio radar) + entrada «Radar» en nav.js
  comunidad: /narrador/api/radar?tk=  (CallPut Academy lee las señales del radar para marcarlas en su gráfico)
Uso: python3 parche_rutas.py oficina <carpeta_oficina>  |  python3 parche_rutas.py comunidad <servidor.py>
"""
import ast
import os
import sys


def reemplazar(t, a, b):
    if t.count(a) != 1:
        sys.exit(f"ABORTO: el texto de referencia aparece {t.count(a)} veces: {a.strip()[:70]}")
    return t.replace(a, b)


def oficina(D):
    ruta = os.path.join(D, "servidor.py")
    s = open(ruta, encoding="utf-8").read()
    if "# radar v1" in s:
        print("servidor.py: sin cambios (ya tiene radar v1)")
    else:
        a = '''        if ruta == "/oficina/kronos" or ruta.startswith("/oficina/kronos/"):  # kronos-pagina v1'''
        s = reemplazar(s, a, '''        if ruta == "/oficina/radar" or ruta.startswith("/oficina/radar/"):  # radar v1
            return self._radar()
''' + a)
        a = '''    def _nopciones(self):'''
        s = reemplazar(s, a, '''    def _radar(self):
        """Pasa la página y la API del Radar de rupturas de 3 min (servicio 'radar', solo lectura). radar v1"""
        if self.path.split("?")[0] == "/oficina/radar":
            self.send_response(302)
            self.send_header("Location", "/oficina/radar/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("RADAR_URL", "http://radar:8760") + self.path
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Radar sin respuesta: {ex}"}).encode(), "application/json")

''' + a)
        ast.parse(s)
        open(ruta, "w", encoding="utf-8").write(s)
        print("servidor.py: ruta /oficina/radar/ agregada")
    rn = os.path.join(D, "nav.js")
    n = open(rn, encoding="utf-8").read()
    if "'radar'" in n:
        print("nav.js: sin cambios")
    else:
        a = """    { id: 'kronos',       t: 'Kronos',       i: '🔮', u: '/oficina/kronos/' },"""
        n = reemplazar(n, a, a + """\n    { id: 'radar',        t: 'Radar',        i: '📡', u: '/oficina/radar/' },""")
        open(rn, "w", encoding="utf-8").write(n)
        print("nav.js: entrada Radar agregada")


def comunidad(ruta):
    s = open(ruta, encoding="utf-8").read()
    if "# radar v1" in s:
        print("comunidad: sin cambios (ya tiene radar v1)")
        return
    a = '''            if p == "/narrador/api/grandes":'''
    s = reemplazar(s, a, '''            if p == "/narrador/api/radar":   # radar v1: rupturas de 3 min del servicio radar (solo lectura)
                tk = (urllib.parse.parse_qs(q).get("tk") or [""])[0].upper()
                if not tk.isalpha() or len(tk) > 6:
                    return self._json({"error": "ticker"}, 400)
                try:
                    with urllib.request.urlopen(RADAR_URL + "/api/senales?dias=3&tk=" + tk, timeout=8) as r:
                        return self._json(json.loads(r.read() or b"{}"))
                except Exception as e:  # noqa: BLE001 — sin radar, el resto de la página sigue funcionando
                    log("radar", type(e).__name__)
                    return self._json({"tk": tk, "senales": []})
''' + a)
    a = '''NOPC_URL = os.environ.get("NOPC_URL", "http://narrador-opciones:8650")'''
    s = reemplazar(s, a, a + '''\nRADAR_URL = os.environ.get("RADAR_URL", "http://radar:8760")   # radar v1''')
    ast.parse(s)
    open(ruta, "w", encoding="utf-8").write(s)
    print("comunidad: ruta /narrador/api/radar agregada")


if __name__ == "__main__":
    {"oficina": oficina, "comunidad": comunidad}[sys.argv[1]](sys.argv[2])
