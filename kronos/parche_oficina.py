#!/usr/bin/env python3
"""Agrega /oficina/kronos/ a la oficina: reenvía la página y la API al servicio 'kronos' (solo GET),
detrás del mismo login de /oficina. Uso: python3 parche_oficina.py /opt/opciones/oficina
Cada cambio busca un texto exacto; si alguno no aparece una sola vez, no escribe nada."""
import os, sys

D = sys.argv[1]
MARCA = "kronos-pagina v1"

CAMBIOS = [
    ('''        if ruta == "/oficina/noticias" or ruta.startswith("/oficina/noticias/"):  # noticias-agente v1
''',
     '''        if ruta == "/oficina/kronos" or ruta.startswith("/oficina/kronos/"):  # kronos-pagina v1
            return self._kronos()
        if ruta == "/oficina/noticias" or ruta.startswith("/oficina/noticias/"):  # noticias-agente v1
'''),
    ('''    def _json(self, codigo, d):''',
     '''    def _kronos(self):
        """Pasa la página y la API de simulación Kronos (servicio 'kronos', solo lectura). kronos-pagina v1"""
        if self.path.split("?")[0] == "/oficina/kronos":
            self.send_response(302)
            self.send_header("Location", "/oficina/kronos/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("KRONOS_URL", "http://kronos:8400") + self.path
        try:
            with urllib.request.urlopen(url, timeout=180) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Servicio Kronos sin respuesta: {ex}"}).encode(),
                                "application/json")

    def _json(self, codigo, d):'''),
]


def main():
    ruta = os.path.join(D, "servidor.py")
    s = open(ruta, encoding="utf-8").read()
    if MARCA in s:
        print("  servidor.py: ya tenía la página Kronos, sin cambios")
        return 0
    for viejo, nuevo in CAMBIOS:
        n = s.count(viejo)
        if n != 1:
            print(f"ERROR: en servidor.py el texto de referencia aparece {n} veces:\n  {viejo[:90]!r}\nNo se cambió nada.")
            return 1
        s = s.replace(viejo, nuevo)
    compile(s, ruta, "exec")
    tmp = ruta + ".nuevo"
    open(tmp, "w", encoding="utf-8").write(s)
    os.replace(tmp, ruta)
    print("  servidor.py: ruta /oficina/kronos/ agregada")
    return 0


if __name__ == "__main__":
    sys.exit(main())
