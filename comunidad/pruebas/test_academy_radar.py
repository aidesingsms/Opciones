import sys, unittest, os
os.environ.setdefault("COMUNIDAD_DATOS","/tmp"); sys.path.insert(0,"/opt/opciones/comunidad/app")
import servidor as S
class T(unittest.TestCase):
    def test_solo_apertura(self):
        e={"trades":{"SPY":{"CALL":{"path":"premercado","state":"ACTIVADO","at":"x","fill":700.1,"best":701,"plan":{"entry":700,"stopSrc":"Nivel del premercado"}},"PUT":{"path":"retesteo-bloqueo","state":"ACTIVADO"}},"MU":{"PUT_RE":{"path":None},"CALL":None}},"plans":{"SPY":{}},"alerts":[1],"traza":{"a":1},"modo":"MIXTO","at":1}
        self.assertEqual(S.solo_apertura(e),{"trades":{"SPY":{"CALL":{"path":"premercado","state":"ACTIVADO","at":"x","stopTipo":"nivel"}}},"plans":{},"alerts":[],"traza":{},"modo":"MIXTO","at":1})
        self.assertEqual(S.solo_apertura({})["trades"],{})
    def test_gatillos(self):
        ap=S.gatillos_apertura([{"modo":"PREMERCADO","direccion":"CALL","r_final":1.0,"entrada":700},{"modo":"RETESTEO"}]); self.assertEqual(len(ap),1); self.assertFalse({"r_final","entrada"}&set(ap[0])); self.assertEqual(S.gatillos_apertura(None),[])
    def test_radar_sin_precios(self):
        b={"t_ign":1,"t_conf":2,"tipo":"SEÑAL","precio":1,"px_conf":2,"stop":3,"volr":4,"r":5,"px_fin":6,"narr":"n","atr":7}
        d=S.radar_hoy({"hoy":"x","senales":[{**b,"tk":"SPY","estado":"CONFIRMADA","extra":{"rango":.6}},{**b,"tk":"MU","estado":"RANGO BAJO","extra":{"rango":.3}},{**b,"tk":"AMD","estado":"CONFIRMADA","extra":{}},{"tk":"QQQ","tipo":"CIERRE"}]})
        self.assertEqual({s["tk"]:s["estado"] for s in d["senales"]},{"SPY":"CONFIRMADA","MU":"RANGO BAJO","AMD":"SIN_RANGO"})
        for s in d["senales"]: self.assertEqual(set(s),{"tk","tipo","lado","dia","t_ign","t_conf","estado","resultado","t_fin"})
    def test_agenda(self):
        self.assertEqual(S.filtrar_agenda([{"t":1,"nombre":"CPI","impacto":"alto","previo":"3","real":"2"}]),[{"t":1,"nombre":"CPI","impacto":"alto"}])
if __name__=="__main__": unittest.main(argv=["x"])
