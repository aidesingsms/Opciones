"""Pruebas del módulo pc (Fase 3): emparejamiento, token, latido, validación, cola y capturas."""
import base64
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import pc  # noqa: E402

JPEG = b"\xff\xd8\xff" + b"x" * 500
CATALOGO = [{"nombre": "calculadora", "descripcion": "Calc"}, {"nombre": "Navegador Chrome", "descripcion": ""},
            {"nombre": "Navegador Edge", "descripcion": ""}, {"nombre": "bloc de notas", "descripcion": ""}]


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); pc.DIR = self.dir.name
        pc._emp = None; pc._emp_intentos.clear(); pc._cola.clear(); pc._resultados.clear(); pc._fallos.clear()
        pc._estado.update(t=0.0, datos={})

    def tearDown(self):
        self.dir.cleanup()

    def emparejar(self):
        e = pc.iniciar_emparejado("JOSEO-PC")
        self.assertTrue(pc.aprobar(e["codigo"]))
        return pc.estado_emparejado(e["id"])["token"]

    def en_linea(self, **extra):
        pc.latido({"nombre": "JOSEO-PC", "catalogo": CATALOGO, **extra})


class Emparejamiento(Base):
    def test_flujo_completo_y_token_una_sola_vez(self):
        e = pc.iniciar_emparejado("JOSEO-PC")
        self.assertEqual(len(e["codigo"]), 6)
        self.assertEqual(pc.estado_emparejado(e["id"])["estado"], "pendiente")
        self.assertEqual(pc.pendiente_para_ui()["codigo"], e["codigo"])
        self.assertTrue(pc.aprobar(e["codigo"]))
        r = pc.estado_emparejado(e["id"])
        self.assertEqual(r["estado"], "aprobado"); self.assertGreater(len(r["token"]), 30)
        self.assertEqual(pc.estado_emparejado(e["id"])["estado"], "desconocido")      # el token ya no se vuelve a entregar
        self.assertTrue(pc.autorizado("Bearer " + r["token"]))

    def test_no_se_guarda_el_token_en_claro(self):
        token = self.emparejar()
        self.assertNotIn(token, open(os.path.join(self.dir.name, "emparejado.json")).read())

    def test_codigo_equivocado_no_aprueba(self):
        e = pc.iniciar_emparejado("x")
        self.assertFalse(pc.aprobar("000000" if e["codigo"] != "000000" else "111111"))
        self.assertFalse(pc.emparejado())

    def test_rechazar_y_caducar(self):
        e = pc.iniciar_emparejado("x"); self.assertTrue(pc.rechazar(e["codigo"]))
        self.assertEqual(pc.estado_emparejado(e["id"])["estado"], "rechazado")
        e = pc.iniciar_emparejado("x"); pc._emp["t"] -= pc.VIGENCIA_EMPAREJAR_S + 1
        self.assertIsNone(pc.pendiente_para_ui()); self.assertFalse(pc.aprobar(e["codigo"]))
        self.assertEqual(pc.estado_emparejado(e["id"])["estado"], "caducado")

    def test_id_falso_y_limite_por_hora(self):
        pc.iniciar_emparejado("x")
        self.assertEqual(pc.estado_emparejado("0" * 32)["estado"], "desconocido")
        self.assertEqual(pc.estado_emparejado(None)["estado"], "desconocido")
        for _ in range(pc.MAX_EMPAREJAR_POR_HORA - 1):
            self.assertIsNotNone(pc.iniciar_emparejado("x"))
        self.assertIsNone(pc.iniciar_emparejado("x"))

    def test_nombre_se_sanea(self):
        pc.iniciar_emparejado('<script>"; rm -rf</script>' + "a" * 100)
        self.assertNotRegex(pc._emp["nombre"], r"[<>\";]"); self.assertLessEqual(len(pc._emp["nombre"]), 30)

    def test_reemparejar_invalida_el_token_anterior(self):
        viejo = self.emparejar(); nuevo = self.emparejar()
        self.assertFalse(pc.autorizado("Bearer " + viejo)); self.assertTrue(pc.autorizado("Bearer " + nuevo))


class Autorizacion(Base):
    def test_rechaza_sin_token_o_mal_formado(self):
        for c in (None, "", "Bearer ", "Bearer falso", "Basic abc", 123):
            self.assertFalse(pc.autorizado(c), c)
        self.emparejar()
        self.assertFalse(pc.autorizado("Bearer falso"))

    def test_frena_la_fuerza_bruta(self):
        token = self.emparejar()
        for _ in range(pc.MAX_FALLOS_POR_MIN):
            pc.autorizado("Bearer mal")
        self.assertFalse(pc.autorizado("Bearer " + token))        # bloqueado un minuto aunque el token sea el bueno


class Latido(Base):
    def test_limpia_y_acota(self):
        sucio = {"nombre": "x" * 500, "cpu_pct": "alto", "gpu": {"util_pct": 5, "mem_usada_mb": "mucho", "extra": 1},
                 "procesos": ["a"] * 20 + [5], "catalogo": [{"nombre": "z" * 90}] * 50 + ["basura"], "inventado": "no"}
        l = pc.limpiar_latido(sucio)
        self.assertEqual(len(l["nombre"]), 40); self.assertIsNone(l["cpu_pct"])
        self.assertEqual(l["gpu"], {"util_pct": 5, "mem_usada_mb": None, "mem_total_mb": None, "temp_c": None})
        self.assertEqual(len(l["procesos"]), 5); self.assertEqual(len(l["catalogo"]), 30)
        self.assertNotIn("inventado", l)

    def test_en_linea_y_apagado(self):
        self.emparejar(); self.assertFalse(pc.estado_pc()["en_linea"])
        self.en_linea(cpu_pct=12.5)
        s = pc.estado_pc(); self.assertTrue(s["en_linea"]); self.assertEqual(s["cpu_pct"], 12.5)
        self.assertIn("calculadora", s["programas_permitidos"])
        pc._estado["t"] -= pc.EN_LINEA_S + 1
        self.assertFalse(pc.estado_pc()["en_linea"]); self.assertNotIn("cpu_pct", pc.estado_pc())

    def test_sin_emparejar(self):
        self.assertEqual(pc.estado_pc(), {"emparejado": False, "en_linea": False})


class Validar(Base):
    def setUp(self):
        super().setUp(); self.emparejar(); self.en_linea()

    def test_acciones_permitidas(self):
        for a in ("apagar", "ejecutar", "cerrar", "", None):
            self.assertFalse(pc.validar(a, "calculadora")["ok"], a)
        self.assertTrue(pc.validar("captura", "")["ok"])

    def test_abrir_resuelve_contra_el_catalogo(self):
        self.assertEqual(pc.validar("abrir", "Calculadora")["nombre"], "calculadora")
        self.assertEqual(pc.validar("abrir", "bloc")["nombre"], "bloc de notas")
        v = pc.validar("abrir", "navegador"); self.assertFalse(v["ok"]); self.assertIn("varios", v["motivo"])
        self.assertEqual(pc.validar("abrir", "Navegador Edge")["nombre"], "Navegador Edge")

    def test_lo_que_no_esta_en_la_lista_no_se_abre(self):
        for n in ("cmd.exe", "powershell", "C:\\Windows\\System32\\cmd.exe", "calc; del *", "", None):
            self.assertFalse(pc.validar("abrir", n)["ok"], n)

    def test_pc_apagado(self):
        pc._estado["t"] -= pc.EN_LINEA_S + 1
        v = pc.validar("captura", ""); self.assertFalse(v["ok"]); self.assertIn("apagado", v["motivo"])


class Tareas(Base):
    def test_encolar_siguiente_resultado(self):
        id_ = pc.encolar("abrir", "calculadora")
        self.assertEqual(pc.siguiente(1), {"id": id_, "accion": "abrir", "nombre": "calculadora"})
        self.assertIsNone(pc.siguiente(0.2))                                  # no se entrega dos veces
        self.assertTrue(pc.resultado(id_, True, "calculadora abierta"))
        self.assertEqual(pc.esperar_resultado(id_, 1), {"ok": True, "mensaje": "calculadora abierta"})

    def test_long_polling_despierta_al_llegar_una_tarea(self):
        salida = {}
        t = threading.Thread(target=lambda: salida.update(t=pc.siguiente(5))); t.start()
        time.sleep(0.3); id_ = pc.encolar("captura", ""); t.join(3)
        self.assertEqual(salida["t"]["id"], id_)

    def test_tarea_vieja_se_descarta(self):
        pc.encolar("captura", ""); pc._cola[0]["t"] -= pc.VIGENCIA_TAREA_S + 1
        self.assertIsNone(pc.siguiente(0.2))

    def test_resultado_con_id_invalido_o_sin_respuesta(self):
        for i in ("../x", "zzzzzzzz", "", None, "1234"):
            self.assertFalse(pc.resultado(i, True, "x"), i)
        self.assertFalse(pc.esperar_resultado("abcd1234", 0.2)["ok"])


class Capturas(Base):
    def test_guarda_jpeg_y_lo_expone(self):
        pc.encolar("captura", ""); id_ = "0a0b0c0d"
        self.assertTrue(pc.resultado(id_, True, "ok", base64.b64encode(JPEG).decode()))
        r = pc.esperar_resultado(id_, 1)
        self.assertEqual(r["imagen"], f"pc/captura/{id_}.jpg")
        self.assertEqual(open(pc.ruta_captura(id_ + ".jpg"), "rb").read(), JPEG)

    def test_rechaza_lo_que_no_es_jpeg_o_es_enorme_o_base64_malo(self):
        for i, b64 in enumerate((base64.b64encode(b"<html>" + b"x" * 500).decode(), "no es base64!!",
                                 base64.b64encode(b"\xff\xd8\xff" + b"x" * (pc.MAX_IMAGEN_B + 1)).decode())):
            id_ = f"0000000{i}"
            pc.resultado(id_, True, "ok", b64)
            r = pc.esperar_resultado(id_, 1)
            self.assertFalse(r["ok"], i); self.assertNotIn("imagen", r)

    def test_ruta_solo_para_nombres_validos_y_limpia_antiguas(self):
        for n in ("../../etc/passwd", "a.jpg", "0a0b0c0d.png", "0a0b0c0d.jpg/../x", None):
            self.assertIsNone(pc.ruta_captura(n), n)
        for i in range(pc.MAX_CAPTURAS + 3):
            pc.resultado(f"{i:08x}", True, "ok", base64.b64encode(JPEG).decode()); pc.esperar_resultado(f"{i:08x}", 1); time.sleep(0.01)
        self.assertEqual(len(os.listdir(os.path.join(self.dir.name, "capturas"))), pc.MAX_CAPTURAS)


if __name__ == "__main__":
    unittest.main()
