"""papel.py debe dar lo mismo que el estudio de 6 meses, y el radar nuevo las mismas señales que el de hoy."""
import sys, importlib.util
sys.path.insert(0, "/opt/opciones/radar/estudios")
import entrada_filtros as E, seis_meses as M
sys.path.insert(0, "/opt/opciones/radar/app")
import papel
sp = importlib.util.spec_from_file_location("radar_nuevo", "/opt/opciones/radar/app/radar.py"); N = importlib.util.module_from_spec(sp); sp.loader.exec_module(N)
conf, D = E.R.cfg(), M.cargar()
n = malos = dif_u = senales = 0; maxd = 0
for tk, m1 in D.items():
    B = E.R.velas_3m(m1); a, _ = E.R.calcular(B, conf, 9e9); b, _ = N.calcular(B, conf, 9e9)
    assert [{k: v for k, v in x.items() if k != "dentro_ob"} for x in b] == [{k: v for k, v in x.items() if k != "dentro_ob"} for x in a]; senales += len(a)
    X = E.contexto(m1); por = {}
    for x in m1: por.setdefault(N.datetime.fromtimestamp(x[0], N.ET).strftime("%Y-%m-%d"), []).append(x)
    dd = [{"dia": k, **{q: v[q] for q in "hlc"}} for k, v in sorted(X["dias"].items())]
    casos = {c["s"]["t_ign"]: c for c in E.G.casos_de({tk: m1}, conf)}
    for s in b:
        if s["estado"] != "CONFIRMADA" or s["tipo"] != "SEÑAL" or s["t_ign"] not in casos: continue
        c = casos[s["t_ign"]]; n += 1
        r = papel.salida(s, por[s["dia"]], 9e9)["r"]; e = E.G.salir(c, activa=2.0, cede=.25, contraria=False)[0]
        maxd = max(maxd, abs(r - e)); malos += abs(r - e) > 1e-6
        u = papel.rango_usado(s, B, dd); f = E.rasgos({**c}, {**{tk: X}, "SPY": X, "QQQ": X}).get("usado")
        dif_u += (u is None) != (f is None) or (u is not None and abs(u - f) > 1e-9)
print(f"señales iguales: {senales} · operaciones comparadas {n} · salida distinta {malos} (máx {maxd:.4f}) · rango distinto {dif_u}")
