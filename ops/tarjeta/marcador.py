"""Marcador de la prueba "premercado en índices". Condición aprobada por Orlando el 21-dic-2026, ANTES de ver los datos.
NO cambiar estos valores mientras la prueba esté en curso: moverlos invalida el resultado.
Cuenta las primeras 30 operaciones del simulador (papel) de PREMERCADO en SPY, QQQ e IWM desde el 22-dic-2026, con prima real.
Aprueba solo si, con comisión y en las DOS salidas (parcial y motor): total > 0, cada mitad > 0 y total sin las 3 mejores > 0."""
import sqlite3

SIM = "file:/opt/opciones/simulador/datos/simulador.db?mode=ro"
DESDE, META, SIN_MEJORES, COMISION = "2026-12-22", 30, 3, 1.30   # comisión US$0.65 por contrato, ida y vuelta
TICKERS = ("SPY", "QQQ", "IWM")
SALIDAS = ("parcial", "motor")


def leer(uri=SIM):
    c = sqlite3.connect(uri, uri=True); c.row_factory = sqlite3.Row
    try:
        filas = c.execute(f"""select dia, tk, lado, entrada, parcial_prima, cierre_prima from posiciones
            where modo='PREMERCADO' and estado='CERRADA' and aproximada=0 and entrada>0 and cierre_prima is not null and dia>=?
            and tk in ({','.join('?' * len(TICKERS))}) order by abierta_ts, id""", (DESDE, *TICKERS)).fetchall()
    finally:
        c.close()
    ops = []
    for r in filas:
        parcial = r["parcial_prima"] if r["parcial_prima"] is not None else r["cierre_prima"]
        ops.append({"dia": r["dia"], "tk": r["tk"], "lado": r["lado"], "parcial": round((parcial - r["entrada"]) * 100 - COMISION, 2),
                    "motor": round((r["cierre_prima"] - r["entrada"]) * 100 - COMISION, 2)})
    return ops


def evaluar(ops):
    ops = ops[:META]; n = len(ops); listo = n >= META; pruebas = []
    for s in SALIDAS:
        v = [o[s] for o in ops]; mitad = META // 2
        pruebas.append({"salida": s, "total": round(sum(v)), "mitad1": round(sum(v[:mitad])), "mitad2": round(sum(v[mitad:])) if n > mitad else None,
                        "sinMejores": round(sum(sorted(v)[:-SIN_MEJORES])) if n > SIN_MEJORES else None,
                        "ok": listo and sum(v) > 0 and sum(v[:mitad]) > 0 and sum(v[mitad:]) > 0 and sum(sorted(v)[:-SIN_MEJORES]) > 0})
    estado = "EN CURSO" if not listo else "APROBADA" if all(p["ok"] for p in pruebas) else "NO APROBADA"
    return {"n": n, "meta": META, "estado": estado, "pruebas": pruebas, "ultimas": ops[-5:][::-1]}
