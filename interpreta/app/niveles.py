"""interpreta v1 — niveles GEX a partir de los contratos del panel (/api/patas de cadena).

Funciones puras: no hacen red ni leen archivos. Todo lo que sale de aquí son números;
la IA solo redacta sobre ellos.
"""
import math
from datetime import datetime, date
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")

VENTANA_NODOS_PCT = 1.5    # nodos cerca del precio
VENTANA_IMAN_PCT = 4.0     # imán principal y escala de fuerza
NODO_MIN = 0.25            # |GEX| mínimo de un nodo, como fracción del mayor
VACIO_MAX = 0.10           # |GEX| por debajo de esto = sin gamma que frene
VOL_OI_MIN_VOL = 500       # contratos mínimos para entrar en la lista Vol/OI


class SinDatos(Exception):
    pass


def _num(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else 0.0
    except (TypeError, ValueError):
        return 0.0


def bs_gamma(S, K, T, iv, r=0.04):
    if S <= 0 or K <= 0 or T <= 0 or iv <= 0:
        return 0.0
    st = iv * math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * iv * iv) * T) / st
    return math.exp(-0.5 * d1 * d1) / (math.sqrt(2 * math.pi) * S * st)


def _fecha(exp):
    s = str(exp or "").replace("-", "")
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except ValueError:
        return None


def _anios(venc, ahora):
    cierre = datetime(venc.year, venc.month, venc.day, 16, 0, tzinfo=ET)
    return max((cierre - ahora).total_seconds() / 60.0, 5.0) / (365.0 * 24 * 60)


def _limpias(legs):
    out = []
    for x in legs or []:
        if not isinstance(x, dict):
            continue
        k, tipo, venc = _num(x.get("strike")), str(x.get("type") or "").upper(), _fecha(x.get("exp"))
        if k <= 0 or tipo not in ("CALL", "PUT") or not venc:
            continue
        out.append({"strike": k, "tipo": tipo, "venc": venc, "oi": max(_num(x.get("oi")), 0.0),
                    "vol": max(_num(x.get("vol")), 0.0), "gamma": _num(x.get("gamma")),
                    "iv": _num(x.get("iv")), "prem": _num(x.get("prem"))})
    return out


def _pct(S, k):
    return round((k - S) / S * 100, 2)


def _nodos(S, gex, escala):
    """Máximos locales de |GEX| a ±VENTANA_NODOS_PCT con fuerza 0–100 sobre `escala`."""
    ks = [k for k in sorted(gex) if abs(k - S) / S * 100 <= VENTANA_NODOS_PCT]
    out = []
    for i, k in enumerate(ks):
        a = abs(gex[k])
        if not escala or a < NODO_MIN * escala:
            continue
        izq = abs(gex[ks[i - 1]]) if i > 0 else 0
        der = abs(gex[ks[i + 1]]) if i + 1 < len(ks) else 0
        if a >= izq and a >= der:
            out.append({"strike": k, "gex": round(gex[k]), "tipo": "IMÁN" if gex[k] > 0 else "ACELERADOR",
                        "fuerza": min(100, round(100 * a / escala)), "dist_pct": _pct(S, k)})
    return out


def _vacios(S, gex, escala):
    ks = [k for k in sorted(gex) if abs(k - S) / S * 100 <= VENTANA_NODOS_PCT]
    runs, cur = [], []
    for k in ks:
        if escala and abs(gex[k]) < VACIO_MAX * escala:
            cur.append(k)
        else:
            if len(cur) >= 2:
                runs.append(cur)
            cur = []
    if len(cur) >= 2:
        runs.append(cur)
    out = []
    for r in runs:
        lado = "arriba" if r[0] > S else ("abajo" if r[-1] < S else "en el precio")
        borde = r[0] if lado == "arriba" else (r[-1] if lado == "abajo" else S)
        out.append({"desde": r[0], "hasta": r[-1], "lado": lado, "dist_pct": _pct(S, borde)})
    return out


def _max_pain(filas):
    ks = sorted({f["strike"] for f in filas})
    if not ks:
        return None
    def dolor(x):
        return sum(f["oi"] * (max(0.0, x - f["strike"]) if f["tipo"] == "CALL" else max(0.0, f["strike"] - x))
                   for f in filas)
    return min(ks, key=dolor)


def calcular(patas, gex_cadena, cinta, ahora):
    """patas: respuesta de cadena /api/patas · gex_cadena: /api/gex (o None) · cinta: /api/cinta (o None)."""
    S = _num((patas or {}).get("spot"))
    filas = _limpias((patas or {}).get("legs"))
    if S <= 0 or not filas:
        raise SinDatos(f"sin contratos de {(patas or {}).get('ticker') or '?'}")
    tk = patas.get("ticker")
    venc0 = min(f["venc"] for f in filas)

    gex, gex0 = {}, 0.0
    oi_call, oi_put = {}, {}
    for f in filas:
        g = f["gamma"] if f["gamma"] > 0 else bs_gamma(S, f["strike"], _anios(f["venc"], ahora), f["iv"])
        v = (1 if f["tipo"] == "CALL" else -1) * g * f["oi"] * 100 * S * S * 0.01
        gex[f["strike"]] = gex.get(f["strike"], 0.0) + v
        if f["venc"] == venc0:
            gex0 += v
        dst = oi_call if f["tipo"] == "CALL" else oi_put
        dst[f["strike"]] = dst.get(f["strike"], 0.0) + f["oi"]

    total = sum(gex.values())
    cerca = {k: v for k, v in gex.items() if abs(k - S) / S * 100 <= VENTANA_IMAN_PCT}
    escala = max((abs(v) for v in cerca.values()), default=0.0)
    positivos = {k: v for k, v in cerca.items() if v > 0}
    iman = None
    if positivos:
        k = max(positivos, key=positivos.get)
        iman = {"strike": k, "gex": round(positivos[k]), "fuerza": min(100, round(100 * positivos[k] / escala)),
                "dist_pct": _pct(S, k)}

    def muro(d, cond):
        c = {k: v for k, v in d.items() if cond(k) and v > 0}
        if not c:
            return None, 0
        k = max(c, key=c.get)
        return k, round(c[k])

    cw, cw_oi = muro(oi_call, lambda k: k >= S)
    pw, pw_oi = muro(oi_put, lambda k: k <= S)

    nodos = _nodos(S, gex, escala)
    arriba = min((n for n in nodos if n["strike"] > S), key=lambda n: n["strike"], default=None)
    abajo = max((n for n in nodos if n["strike"] <= S), key=lambda n: n["strike"], default=None)

    # volumen y Vol/OI del vencimiento más cercano
    hoy = [f for f in filas if f["venc"] == venc0]
    vc, vp = {}, {}
    for f in hoy:
        d = vc if f["tipo"] == "CALL" else vp
        d[f["strike"]] = d.get(f["strike"], 0.0) + f["vol"]
    top = lambda d: [{"strike": k, "vol": round(v)} for k, v in sorted(d.items(), key=lambda x: -x[1])[:5] if v > 0]
    svc, svp = sum(vc.values()), sum(vp.values())
    voloi = []
    for f in hoy:
        if f["vol"] < VOL_OI_MIN_VOL:
            continue
        nuevo = f["oi"] <= 0
        voloi.append({"strike": f["strike"], "tipo": f["tipo"], "vol": round(f["vol"]), "oi": round(f["oi"]),
                      "ratio": None if nuevo else round(f["vol"] / f["oi"], 1), "nuevo": nuevo,
                      "prima": round(f["prem"])})
    voloi.sort(key=lambda x: (not x["nuevo"], -(x["ratio"] or 0)))

    res = (gex_cadena or {}).get("resumen") or {}
    flip = res.get("zero_gamma")
    regimen = "POSITIVO" if gex0 >= 0 else "NEGATIVO"           # 0DTE (vencimiento más cercano)
    regimen_total = "POSITIVO" if total >= 0 else "NEGATIVO"    # todos los vencimientos leídos
    return {
        "ticker": tk, "spot": S, "hora": patas.get("hora"), "venc_0": venc0.isoformat(),
        "dte_0": (venc0 - ahora.date()).days, "vencimientos": patas.get("exps") or [],
        "gex_total": round(total), "gex_0dte": round(gex0), "regimen": regimen,
        "regimen_total": regimen_total, "regimen_cadena": res.get("regimen"),
        "flip": flip, "dist_flip_pct": round((S - flip) / S * 100, 2) if flip else None,
        "dex": res.get("dex_neto"),
        "call_wall": cw, "call_wall_oi": cw_oi, "call_wall_dist_pct": _pct(S, cw) if cw else None,
        "put_wall": pw, "put_wall_oi": pw_oi, "put_wall_dist_pct": _pct(S, pw) if pw else None,
        "iman": iman, "nodos": nodos, "vacios": _vacios(S, gex, escala), "arriba": arriba, "abajo": abajo,
        "volumen": {"calls": top(vc), "puts": top(vp), "pc": round(svp / svc, 2) if svc else None},
        "vol_oi": voloi[:6], "max_pain": _max_pain(hoy),
        "cinta": ({k: cinta.get(k) for k in ("sesgo", "prima_neta_alcista", "grandes")} if cinta else None),
    }
