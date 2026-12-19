"""subida v1 (19-dic, Orlando): anota en sombra si el lado subió >= subida_min en subida_seg s antes de entrar.
Uso: python parche_subida.py kalshi|pm   (respaldo .bak-subida-<fecha> de cada archivo)"""
import shutil, sys, time
FUN = open("/tmp/funciones_subida.py").read()
SELLO = time.strftime("%Y%m%d-%H%M%S")


def cambiar(ruta, pares):
    s = open(ruta).read()
    if "subida v1" in s:
        sys.exit(f"{ruta}: ya aplicado")
    for viejo, nuevo in pares:
        assert s.count(viejo) == 1, f"{ruta}: ancla no única/ausente: {viejo[:70]!r}"
        s = s.replace(viejo, nuevo)
    shutil.copy2(ruta, f"{ruta}.bak-subida-{SELLO}")
    open(ruta, "w").write(s)
    print("parcheado", ruta)


def kalshi():
    a_zz = '''    return False, f"zigzag sombra: {n} cruces del objetivo en {C['zigzag_seg']:g} s (la habría filtrado)"\n'''
    a_nota = '''calibrada {pc * 100:.1f}% (n={n}) vs {ask:.2f}" + (f" · {zz}" if zz else ""),'''
    cambiar("/opt/polymarket/kalshi/bot_kalshi.py", [
        ('"zigzag_cada_seg": 5}   # zigzag v1',
         '"zigzag_cada_seg": 5,   # zigzag v1\n           "subida_modo": "off", "subida_seg": 120, "subida_min": 0.20}   # subida v1'),
        (a_zz, a_zz + FUN.rstrip("\n") + "\n"),
        ("        self.zz = {}   # zigzag v1: ticker -> muestras y cruces del objetivo\n",
         "        self.zz = {}   # zigzag v1: ticker -> muestras y cruces del objetivo\n"
         "        self.sube = {}   # subida v1: ticker -> muestras del precio medio UP de Polymarket\n"),
        ('''        registrar_cruce(self.zz[m["ticker"]], ahora / 1000, E["px"], m["objetivo"], C["zigzag_cada_seg"])\n''',
         '''        registrar_cruce(self.zz[m["ticker"]], ahora / 1000, E["px"], m["objetivo"], C["zigzag_cada_seg"])\n'''
         '''        if m["ticker"] not in self.sube:   # subida v1: solo se recuerda la ventana actual\n'''
         '''            self.sube = {m["ticker"]: []}\n'''
         '''        V15 = (E.get("ventanas") or {}).get("15") or {}\n'''
         '''        if V15.get("fin") and abs(V15["fin"] - m["fin_ms"]) < 1000:   # el pm es de la misma ventana\n'''
         '''            registrar_lado(self.sube[m["ticker"]], ahora / 1000, V15.get("pm"))\n'''),
        ("        if bloquear:\n            return zz\n",
         "        if bloquear:\n            return zz\n"
         '''        bloquear_s, sb = decidir_subida(C, subida_lado(self.sube.get(t, []), time.time(), lado, C["subida_seg"]))   # subida v1\n'''
         "        if bloquear_s:\n            return sb\n"),
        (a_nota, a_nota.replace('(f" · {zz}" if zz else ""),', '(f" · {zz}" if zz else "") + (f" · {sb}" if sb else ""),')),
    ])


def pm():
    a_tx = '''+ f" · prob. {cal_txt} vs {precio:.2f}"\n'''
    cambiar("/opt/polymarket/bot/bot_pm.py", [
        ('    c.setdefault("comision_pct", 0.015)',
         '    c.setdefault("subida_modo", "off")      # subida v1: "sombra" solo anota · "real" bloquea · "off"\n'
         '    c.setdefault("subida_seg", 120)\n    c.setdefault("subida_min", 0.20)\n'
         '    c.setdefault("comision_pct", 0.015)'),
        ("\ndef estado(activo):\n", FUN + "\n\ndef estado(activo):\n"),
        ("        self.seg = {}", "        self.sube = {}                                        # subida v1: slug -> precio medio UP\n        self.seg = {}"),
        ('''                V = (d.get("ventanas") or {}).get(str(w))\n''',
         '''                V = (d.get("ventanas") or {}).get(str(w))\n'''
         '''                if V and V.get("slug"):   # subida v1\n'''
         '''                    registrar_lado(self.sube.setdefault(V["slug"], []), time.time(), V.get("pm"))\n'''
         '''                    while len(self.sube) > 6:\n'''
         '''                        self.sube.pop(next(iter(self.sube)))\n'''),
        ('''            return f"ventaja {v_ask*100:+.1f} pts < mínimo {C['ventaja_min']*100:.1f} · prob. {cal_txt} vs precio {base:.2f}"\n''',
         '''            return f"ventaja {v_ask*100:+.1f} pts < mínimo {C['ventaja_min']*100:.1f} · prob. {cal_txt} vs precio {base:.2f}"\n'''
         '''        bloquear_s, sb = decidir_subida(C, subida_lado(self.sube.get(slug, []), time.time(), L["lado"], C["subida_seg"]))   # subida v1\n'''
         "        if bloquear_s:\n            return sb\n"),
        (a_tx, a_tx + '        if sb:\n            texto += f" · {sb}"   # subida v1\n'),
    ])


{"kalshi": kalshi, "pm": pm}[sys.argv[1]]()
