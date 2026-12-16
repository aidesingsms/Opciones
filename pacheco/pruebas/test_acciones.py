"""Pruebas del flujo proponer -> confirmar -> cola -> ejecutor (con Docker falso: no toca nada real)."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "app"))
sys.path.insert(0, os.path.join(AQUI, ".."))
import acciones  # noqa: E402
import ejecutor_acciones as ejecutor  # noqa: E402
import reglas  # noqa: E402

ET = reglas.ET
CERRADO = datetime(2026, 12, 14, 17, 5, tzinfo=ET)
ABIERTO = datetime(2026, 12, 14, 10, 0, tzinfo=ET)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        acciones.COLA = ejecutor.COLA = self.dir.name
        ejecutor.REGISTRO = os.path.join(self.dir.name, "acciones.jsonl")
        acciones._pendiente.clear()
        acciones.ESPERA_RESULTADO_S = 3
        self.docker_real = ejecutor.docker
        def docker_prohibido(*a, **k):                      # JAMÁS debe correr Docker de verdad en las pruebas
            raise AssertionError(f"Las pruebas intentaron usar Docker real: {a}")
        ejecutor.docker = docker_prohibido
        self.llamadas = []
        self.ejecutor_real = ejecutor.ejecutar_docker
        ejecutor.ejecutar_docker = lambda a, c: (self.llamadas.append((a, c)) or (True, f"{c} ok"))

    def tearDown(self):
        ejecutor.ejecutar_docker = self.ejecutor_real
        ejecutor.docker = self.docker_real
        self.dir.cleanup()

    def ejecutor_en_hilo(self):
        def corre():
            for _ in range(40):
                for n in os.listdir(self.dir.name):
                    if ejecutor.PEDIDO.match(n):
                        ejecutor.procesar(os.path.join(self.dir.name, n))
                        return
                time.sleep(0.1)
        t = threading.Thread(target=corre); t.start(); return t


class Proponer(Base):
    def test_valida_al_proponer(self):
        self.assertIn("error", acciones.proponer("down", "radar"))
        self.assertIn("error", acciones.proponer("reiniciar", "motor", ABIERTO))
        p = acciones.proponer("reiniciar", "radar", CERRADO)
        self.assertTrue(p["pendiente"]); self.assertEqual(p["nivel"], "normal")

    def test_una_propuesta_reemplaza_a_la_anterior(self):
        a = acciones.proponer("reiniciar", "radar", CERRADO)
        b = acciones.proponer("parar", "noticias", CERRADO)
        self.assertEqual(list(acciones._pendiente), [b["id"]])
        self.assertIn("caducó", acciones.confirmar(a["id"], "toque", CERRADO)["mensaje"])


class Confirmar(Base):
    def test_flujo_normal_por_voz(self):
        p = acciones.proponer("reiniciar", "radar", CERRADO)
        t = self.ejecutor_en_hilo()
        r = acciones.confirmar(p["id"], "voz", CERRADO); t.join()
        self.assertTrue(r["ok"], r); self.assertEqual(self.llamadas, [("reiniciar", "radar")])

    def test_critico_no_por_voz_pero_si_por_toque(self):
        p = acciones.proponer("reiniciar", "datos", CERRADO)
        r = acciones.confirmar(p["id"], "voz", CERRADO)
        self.assertFalse(r["ok"]); self.assertIn("botón", r["mensaje"]); self.assertEqual(self.llamadas, [])
        t = self.ejecutor_en_hilo()
        r = acciones.confirmar(p["id"], "toque", CERRADO); t.join()     # sigue pendiente tras el intento por voz
        self.assertTrue(r["ok"], r); self.assertEqual(self.llamadas, [("reiniciar", "opciones-datos-1")])

    def test_un_solo_uso(self):
        p = acciones.proponer("reiniciar", "radar", CERRADO)
        t = self.ejecutor_en_hilo(); acciones.confirmar(p["id"], "toque", CERRADO); t.join()
        self.assertIn("caducó", acciones.confirmar(p["id"], "toque", CERRADO)["mensaje"])
        self.assertEqual(len(self.llamadas), 1)

    def test_caduca(self):
        p = acciones.proponer("reiniciar", "radar", CERRADO)
        acciones._pendiente[p["id"]]["hasta"] = time.time() - 1
        self.assertIn("caducó", acciones.confirmar(p["id"], "toque", CERRADO)["mensaje"])
        self.assertEqual(self.llamadas, [])

    def test_cancelar(self):
        p = acciones.proponer("reiniciar", "radar", CERRADO)
        self.assertTrue(acciones.cancelar(p["id"])); self.assertFalse(acciones.cancelar(p["id"]))
        self.assertIn("caducó", acciones.confirmar(p["id"], "toque", CERRADO)["mensaje"])

    def test_el_mercado_se_revisa_otra_vez_al_confirmar(self):
        p = acciones.proponer("reiniciar", "motor", CERRADO)            # propuesta con mercado cerrado
        r = acciones.confirmar(p["id"], "toque", ABIERTO)               # confirmas ya con mercado abierto
        self.assertFalse(r["ok"]); self.assertIn("Mercado abierto", r["mensaje"]); self.assertEqual(self.llamadas, [])

    def test_via_invalida_e_id_falso(self):
        self.assertFalse(acciones.confirmar("deadbeef", "toque")["ok"])
        p = acciones.proponer("reiniciar", "radar", CERRADO)
        self.assertFalse(acciones.confirmar(p["id"], "grito")["ok"])


class Ejecutor(Base):
    def pedido(self, **kw):
        base = {"accion": "reiniciar", "contenedor": "radar", "t": 1000.0}; base.update(kw); return base

    def test_revalida_y_rechaza(self):
        casos = [self.pedido(accion="down"), self.pedido(contenedor="opciones-caddy-1"), self.pedido(contenedor="radar; ls"),
                 self.pedido(contenedor="rad"),                                  # el ejecutor exige el nombre exacto
                 self.pedido(t=1000.0 - 500), {"accion": "reiniciar"}]
        for c in casos:
            r = ejecutor.decidir(c, 1000.0, CERRADO, ejecutar=lambda a, n: self.fail("no debía ejecutarse"))
            self.assertFalse(r["ok"], c)

    def test_regla7_en_el_ejecutor(self):
        r = ejecutor.decidir(self.pedido(contenedor="opciones-bot-1"), 1000.0, ABIERTO, ejecutar=lambda a, n: self.fail("no"))
        self.assertFalse(r["ok"]); self.assertIn("Mercado abierto", r["mensaje"])

    def test_ejecuta_valido(self):
        r = ejecutor.decidir(self.pedido(), 1000.0, CERRADO, ejecutar=lambda a, n: (True, f"{n} listo"))
        self.assertEqual(r, {"ok": True, "mensaje": "radar listo"})

    def test_procesar_borra_pedido_antes_de_ejecutar(self):
        ruta = os.path.join(self.dir.name, "0123abcd.json")
        with open(ruta, "w") as f:
            json.dump({"accion": "reiniciar", "contenedor": "radar", "t": time.time()}, f)
        visto = {}
        ejecutor.ejecutar_docker = lambda a, c: (visto.update(existe=os.path.exists(ruta)) or (True, "ok"))
        ejecutor.procesar(ruta)
        self.assertFalse(visto["existe"]); self.assertTrue(os.path.exists(os.path.join(self.dir.name, "0123abcd.res")))


if __name__ == "__main__":
    unittest.main()
