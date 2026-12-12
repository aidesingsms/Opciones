#!/usr/bin/env python3
"""probar_motor v1 — examen del Laboratorio para la regla nueva del motor (filtro-ab v1 + hora-corte v1, 11-dic-2026).
Usa los gatillos reales del Registro y las funciones del Lab (lab.py): R del subyacente, costo LAB_COSTO_R por operación.
Regla nueva: sin convicción ALTA · volumen relativo < 1.5× · puntaje < 75 · no RUPTURA · parcial < 1.5 ATR · stop < 2.5 ATR ·
entrada antes de las 15:30 ET (la ruptura del premercado no se filtra).
Salidas: "motor" (la salida real del motor, r_final) y "parcial" (vende todo al tocar la parcial; si no, sale como el motor)
calculada con los precios de Vigía cada 15 s.
Las 5 pruebas del Lab: 1 gana en prueba (primer 70 % de días) · 2 gana en datos nuevos · 3 ambas superan el costo ·
4 remuestreo ≥ 80 % y umbrales vecinos siguen positivos · 5 le gana a subconjuntos al azar del mismo tamaño (p < 0.05).
Uso (dentro del contenedor lab): python probar_motor.py
"""
import json
import random

import lab

COSTO = lab.COSTO_R


def score(t):
    try:
        return ((json.loads(t.get("snapshot") or "{}").get("scoreObj")) or {}).get("score")
    except ValueError:
        return None


def regla(t, volx=1.5, sc=75, parc=1.5, stp=2.5, hora=True):
    if t.get("ruta") == "premercado":
        return True
    atr = t.get("atr") or 0
    if atr <= 0 or t.get("conviccion") == "ALTA" or (t.get("volx") or 0) >= volx or t.get("modo") == "RUPTURA":
        return False
    s = score(t)
    if s is not None and s >= sc:
        return False
    if abs(t["parcial"] - t["entrada"]) / atr >= parc or abs(t["entrada"] - t["stop"]) / atr >= stp:
        return False
    return not (hora and t["_t"].hour * 60 + t["_t"].minute >= 927)   # vela que abre 15:27 cierra 15:30


def r_parcial(t, precios):
    """Vende todo al tocar la parcial; si no la toca, el resultado real del motor."""
    cam = lab.camino(t, precios)
    if len(cam) < 20 or not t.get("parcial"):
        return None
    rp = lab.r_de(t, float(t["parcial"]))
    for _, p in cam:
        r = lab.r_de(t, p)
        if r is None:
            return None
        if r <= -1:
            break
        if r >= rp:
            return rp
    return float(t["r_final"])


def examen(nombre, sel, R, dias_is, rnd):
    filas = [(t, R[t["id"]]) for t in sel if t["id"] in R]
    fi = [r for t, r in filas if t["_dia"] <= dias_is]; fo = [r for t, r in filas if t["_dia"] > dias_is]; todos = [r for _, r in filas]
    if len(fi) < 5 or len(fo) < 3:
        return {"nombre": nombre, "n": len(todos), "veredicto": "POCOS DATOS"}
    m_is, m_oos = lab.media(fi), lab.media(fo)
    p1, p2 = m_is > 0, m_oos > 0
    p3 = p1 and p2 and m_is - COSTO > 0 and m_oos - COSTO > 0
    boot = lab.bootstrap_ok(todos, COSTO, rnd=rnd)
    universo = list(R.values()); m = lab.media(todos)
    azar = [lab.media(rnd.sample(universo, len(todos))) for _ in range(1000)]
    p_azar = (sum(a >= m for a in azar) + 1) / 1001
    return {"nombre": nombre, "n": len(todos), "n_is": len(fi), "n_oos": len(fo), "r_is": round(m_is - COSTO, 3), "r_oos": round(m_oos - COSTO, 3),
            "r_neto": round(m - COSTO, 3), "acierto": round(sum(r > 0 for r in todos) / len(todos), 3), "boot": round(boot, 2),
            "p_azar": round(p_azar, 4), "pasa": [p1, p2, p3, boot >= 0.8, p_azar < 0.05]}


def main():
    rnd = random.Random(lab.SEMILLA)
    trades, precios, _ = lab.cargar()
    dias = sorted({t["_dia"] for t in trades}); corte = dias[max(1, min(len(dias) - 1, round(len(dias) * lab.PCT_IS))) - 1]
    R = {"motor": {t["id"]: max(-1.5, min(10.0, float(t["r_final"]))) for t in trades if t.get("r_final") not in (None, "")},
         "parcial": {t["id"]: v for t in trades if (v := r_parcial(t, precios)) is not None}}
    print(f"Examen del Lab · {len(trades)} gatillos ({dias[0]} a {dias[-1]}, {len(dias)} días) · prueba hasta {corte} · costo {COSTO}R")
    print("Pruebas: 1 prueba · 2 datos nuevos · 3 costos · 4 remuestreo ≥80 % · 5 mejor que el azar (p<0.05) · R netos de costo\n")
    for salida, txt in (("motor", "salida real del motor"), ("parcial", "vende todo en la parcial")):
        print(f"=== {txt} ({len(R[salida])} gatillos con resultado) ===")
        for nombre, f in (("Motor anterior (todos)", lambda t: True), ("Regla nueva (A+B + stop + 15:30)", regla)):
            e = examen(nombre, [t for t in trades if f(t)], R[salida], corte, rnd)
            if e.get("veredicto"):
                print(f"  {nombre:<34} n={e['n']} · {e['veredicto']}"); continue
            marcas = "".join("✔" if p else "·" for p in e["pasa"])
            print(f"  {nombre:<34} n={e['n']:>3} ({e['n_is']}/{e['n_oos']}) · prueba {e['r_is']:+.3f} · nuevos {e['r_oos']:+.3f} · neto {e['r_neto']:+.3f}R"
                  f" · acierto {e['acierto']:.0%} · remuestreo {e['boot']:.0%} · azar p={e['p_azar']} · {marcas} {'PASA LAS 5' if all(e['pasa']) else ''}")
        # umbrales vecinos (parte de la prueba 4): la regla no debe depender de un número exacto
        print("  umbrales vecinos (R neto por gatillo):")
        for txt2, kw in (("volumen 1.3×", {"volx": 1.3}), ("volumen 1.7×", {"volx": 1.7}), ("puntaje 65", {"sc": 65}), ("puntaje 85", {"sc": 85}),
                         ("parcial 1.25 ATR", {"parc": 1.25}), ("parcial 1.75 ATR", {"parc": 1.75}), ("stop 2.25 ATR", {"stp": 2.25}), ("stop 2.75 ATR", {"stp": 2.75})):
            v = [R[salida][t["id"]] for t in trades if t["id"] in R[salida] and regla(t, **kw)]
            print(f"    {txt2:<18} n={len(v):>3} · {lab.media(v) - COSTO:+.3f}R")
        print()


if __name__ == "__main__":
    main()
