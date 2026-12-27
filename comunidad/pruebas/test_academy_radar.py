import sys, unittest, os
os.environ.setdefault("COMUNIDAD_DATOS","/tmp"); sys.path.insert(0,"/opt/opciones/comunidad/app")
import servidor as S
class T(unittest.TestCase):
    def test_solo_apertura(self):
        e={"trades":{"SPY":{"CALL":{"path":"premercado","state":"ACTIVADO","opt":1,"r":2},"PUT":{"path":"retesteo-bloqueo","state":"ACTIVADO"}},"MU":{"PUT_RE":{"path":None,"mode":"RE-ENTRADA"},"CALL":None}},"plans":{"SPY":{}},"alerts":[1],"traza":{"a":1},"modo":"MIXTO","at":1}
        self.assertEqual(S.solo_apertura(e),{"trades":{"SPY":{"CALL":{"path":"premercado","state":"ACTIVADO"}}},"plans":{},"alerts":[],"traza":{},"modo":"MIXTO","at":1})
        self.assertEqual(S.solo_apertura({})["trades"],{})
    def test_gatillos(self):
        L=[{"modo":"PREMERCADO","direccion":"CALL","r_final":1.0},{"modo":"PREMERCADO","direccion":"CALL","r_final":None},{"modo":"RETESTEO","direccion":"PUT","r_final":2}]
        ap=S.gatillos_apertura(L); self.assertEqual(len(ap),2); self.assertNotIn("r_final",ap[0]); self.assertEqual(S.gatillos_apertura(None),[])
    def test_radar_hoy(self):
        sen=[{"tk":t,"t_ign":1,"tipo":"SEÑAL","estado":"CONFIRMADA","resultado":"SALIDA","r":9,"stop":1,"narr":"n"} for t in ("SPY","MU","AMD","PLTR")]+[{"tk":"QQQ","tipo":"CIERRE"}]
        f=lambda t,**k:{"id":t+"|1","tk":t,"usado":.6,"atr":1,"pasa":1,"ask_ent":1.0,"bid_nueva":None,"r_nueva":None,"r_hoy":9,**k}
        d=S.radar_hoy({"hoy":"x","senales":sen},{"filas":[f("SPY",r_nueva=1.5,motivo="GANANCIA",t_nueva=5,px_nueva=2,bid_nueva=1.5),f("MU",pasa=0,usado=.3),f("AMD",nivel=3,maximo=2.5)],"nueva":{"n":1},"hoy":{"n":7}})
        x={s["tk"]:s for s in d["senales"]}
        self.assertEqual(set(x),{"SPY","MU","AMD","PLTR"}); self.assertNotIn("narr",x["SPY"])
        self.assertEqual(x["SPY"]["resultado"],"OBJETIVO"); self.assertEqual(x["MU"]["estado"],"RANGO")
        self.assertEqual((x["AMD"]["estado"],x["AMD"]["resultado"],x["AMD"]["nivel"]),("CONFIRMADA",None,3)); self.assertEqual(x["PLTR"]["estado"],"SIN_RANGO")
        self.assertNotIn("papel",d); self.assertFalse(any(k in x for x in d["senales"] for k in ("r","usd","narr","bid_nueva","ask_ent")))
if __name__=="__main__": unittest.main(argv=["x"])
