"""interpreta v1 — mensajes de Telegram (HTML) y la pregunta para Claude."""
import html
import json
import re


def esc(s):
    return html.escape(str(s), quote=False)


def usd(x):
    if x is None:
        return "—"
    s = "−" if x < 0 else ""
    a = abs(x)
    if a >= 1e9:
        return f"{s}${a / 1e9:.2f}B"
    if a >= 1e6:
        return f"{s}${a / 1e6:.0f}M"
    if a >= 1e3:
        return f"{s}${a / 1e3:.0f}K"
    return f"{s}${a:.0f}"


def k(x):
    return "—" if x is None else (f"{x:.0f}" if float(x).is_integer() else f"{x:.2f}")


def pct(x):
    return "—" if x is None else f"{x:+.2f}%"


def cnt(x):
    return f"{x / 1000:.1f}k" if x >= 1000 else f"{x:.0f}"


def _siguiente(n, lado):
    """Objetivo después de romper el nodo inmediato: siguiente nodo, si no imán/muro."""
    S = n["spot"]
    if lado == "arriba":
        base = n["arriba"]["strike"] if n["arriba"] else S
        mas = [x["strike"] for x in n["nodos"] if x["strike"] > base]
        if mas:
            return min(mas)
        if n["iman"] and n["iman"]["strike"] > base:
            return n["iman"]["strike"]
        return n["call_wall"] if n["call_wall"] and n["call_wall"] > base else None
    base = n["abajo"]["strike"] if n["abajo"] else S
    menos = [x["strike"] for x in n["nodos"] if x["strike"] < base]
    if menos:
        return max(menos)
    return n["put_wall"] if n["put_wall"] and n["put_wall"] < base else None


def gatillos(n):
    arr, aba = n["arriba"], n["abajo"]
    t_arr, t_aba = _siguiente(n, "arriba"), _siguiente(n, "abajo")
    tope = arr["strike"] if arr else n["spot"]
    piso = aba["strike"] if aba else n["spot"]
    vac_arr = min((v for v in n["vacios"] if v["desde"] > tope), key=lambda v: v["desde"], default=None)
    vac_aba = max((v for v in n["vacios"] if v["hasta"] < piso), key=lambda v: v["hasta"], default=None)
    L = []
    if arr:
        x = f"🟢 <b>CALL</b>: cierre 3–5 min por encima de {k(arr['strike'])} → {k(t_arr)}"
        if vac_arr:
            x += f" (vacío {k(vac_arr['desde'])}–{k(vac_arr['hasta'])}: puede correr)"
        L.append(x)
    else:
        L.append(f"🟢 <b>CALL</b>: sin nodo arriba en ±1.5%; solo con ruptura clara → {k(t_arr)}")
    if aba:
        x = f"🔴 <b>PUT</b>: cierre 3–5 min por debajo de {k(aba['strike'])} → {k(t_aba)}"
        if vac_aba:
            x += f" (vacío {k(vac_aba['desde'])}–{k(vac_aba['hasta'])}: puede acelerar)"
        L.append(x)
    else:
        L.append(f"🔴 <b>PUT</b>: sin nodo abajo en ±1.5%; solo con ruptura clara → {k(t_aba)}")
    if arr and aba:
        L.append(f"⚪ <b>NO ENTRAR</b> entre {k(aba['strike'])} y {k(arr['strike'])}")
    else:
        L.append("⚪ <b>NO ENTRAR</b> sin cierre fuera del rango")
    if n["regimen"] == "POSITIVO":
        L.append("<i>Gamma positiva: las rupturas se frenan; mejor el retesteo que perseguir.</i>")
    else:
        L.append("<i>Gamma negativa: las rupturas tienden a seguir; el movimiento se acelera.</i>")
    return L


def mensaje_b(n, ctx, ia=True):
    S = n["spot"]
    hora = (n.get("hora") or "")[11:16]
    reg = "POSITIVA (frena, rangos)" if n["regimen"] == "POSITIVO" else "NEGATIVA (acelera)"
    nv = len(n.get("vencimientos") or []) or "todos los"
    L = [f"📊 <b>GEX {esc(n['ticker'])}</b> · {S:.2f} · {esc(hora)} ET",
         f"Gamma 0DTE <b>{reg}</b> · GEX 0DTE {usd(n['gex_0dte'])}/1% · total {nv} venc. {usd(n['gex_total'])}"]
    linea = []
    if n["flip"]:
        linea.append(f"Flip {k(n['flip'])} (precio {pct(n['dist_flip_pct'])} "
                     f"{'por encima' if n['dist_flip_pct'] >= 0 else 'por debajo'})")
    if n["dex"] is not None:
        linea.append(f"DEX {usd(n['dex'])}")
    if linea:
        L.append(" · ".join(linea))
    L.append(f"Muros OI: CALL {k(n['call_wall'])} ({pct(n['call_wall_dist_pct'])}) · "
             f"PUT {k(n['put_wall'])} ({pct(n['put_wall_dist_pct'])})")
    if n["iman"]:
        L.append(f"Imán principal: <b>{k(n['iman']['strike'])}</b> (fuerza {n['iman']['fuerza']}, "
                 f"{pct(n['iman']['dist_pct'])})")

    filas = [(x["strike"], f"{k(x['strike']):>7}  {('IMÁN' if x['tipo'] == 'IMÁN' else 'ACEL'):<5} "
                           f"{x['fuerza']:>3}  {pct(x['dist_pct'])}") for x in n["nodos"]]
    filas.append((S, f"►{S:>6.2f}  precio"))
    filas.sort(key=lambda r: -r[0])
    L += ["", "<b>Nodos ±1.5%</b>", "<pre>" + esc("\n".join(r[1] for r in filas)) + "</pre>"]
    for v in sorted(n["vacios"], key=lambda v: abs(v["dist_pct"]))[:3]:
        L.append(f"Vacío {k(v['desde'])}–{k(v['hasta'])} ({v['lado']}, {pct(v['dist_pct'])}): sin gamma que frene")

    vol = n["volumen"]
    L += ["", f"<b>Volumen {esc(n['venc_0'][5:])}</b>"]
    if vol["calls"]:
        L.append("CALL: " + " · ".join(f"{k(x['strike'])} {cnt(x['vol'])}" for x in vol["calls"]))
    if vol["puts"]:
        L.append("PUT: " + " · ".join(f"{k(x['strike'])} {cnt(x['vol'])}" for x in vol["puts"]))
    extra = []
    if vol["pc"] is not None:
        extra.append(f"P/C vol {vol['pc']:.2f}")
    if n["max_pain"]:
        extra.append(f"Max pain {k(n['max_pain'])}")
    if extra:
        L.append(" · ".join(extra))
    if n["vol_oi"]:
        L.append("Dinero nuevo (Vol/OI): " + " · ".join(
            f"{x['tipo']} {k(x['strike'])} {'nuevo' if x['nuevo'] else str(x['ratio']) + 'x'}"
            + (f" ({usd(x['prima'])})" if x["prima"] else "") for x in n["vol_oi"][:4]))

    c = n.get("cinta")
    if c and c.get("sesgo"):
        L.append(f"Agresor (cinta): sesgo <b>{esc(c['sesgo'])}</b> · prima neta {usd(c.get('prima_neta_alcista'))}")
    else:
        L.append("<i>Vol/OI no dice el lado: sin cinta de agresor para este ticker.</i>")

    if ctx:
        reg_v = (ctx.get("regimen") or {})
        mov = (ctx.get("movimiento_esperado") or {}).get(n["ticker"])
        x = f"VIX {esc(reg_v.get('banda') or '—')}"
        if mov:
            x += f" · mov. esperado del día ±{mov['pct']}% (±${mov['usd']})"
        L.append(x)
        ve = ctx.get("ventana_evento") or {}
        if ve.get("activa"):
            L.append(f"⚠️ Ventana de evento: {esc(ve.get('evento'))} hasta {esc(ve.get('hasta_et'))}")

    L += ["", "<b>Gatillos</b>"] + gatillos(n)
    L.append("<i>Solo lectura. Nunca opero." + (" La interpretación de Claude llega en unos segundos." if ia else "")
             + "</i>")
    return "\n".join(L)


SISTEMA = """Eres el analista de opciones 0DTE/1DTE de Orlando. Respondes en español, breve y directo.
Usa siempre CALL/PUT (nunca comprar/vender, buy/sell, alcista-compra). Texto plano: sin HTML, sin tablas,
como mucho **negritas**. Máximo 1300 caracteres.

"regimen" es el del 0DTE; "regimen_total" suma todos los vencimientos leídos.
Usa SOLO los números del paquete; no inventes niveles ni precios. Estructura:
1. Lectura (2–3 frases): régimen de gamma, dónde está el precio respecto a nodos, imán, muros y flip.
2. Qué dice el flujo: volumen, Vol/OI y agresor. Si no hay cinta de agresor, di que el volumen no indica
   si se abrió comprando o vendiendo.
3. Escenarios: CALL si…, PUT si…, con nivel de confirmación y objetivo.
4. **Veredicto ahora**: CALL, PUT o NO ENTRAR, con la condición exacta que lo cambiaría.
En gamma positiva favorece reversión y rangos; en negativa, continuación de rupturas. Si el movimiento
esperado hasta el siguiente nodo es menor que lo que cuesta el theta de un 0DTE, dilo."""


def prompt_a(n, ctx):
    paquete = {"niveles": n, "contexto": {
        "vix": (ctx or {}).get("regimen"),
        "movimiento_esperado": ((ctx or {}).get("movimiento_esperado") or {}).get(n["ticker"]),
        "ventana_evento": (ctx or {}).get("ventana_evento")}}
    return SISTEMA, f"Paquete {n['ticker']}:\n" + json.dumps(paquete, ensure_ascii=False, default=str)


def limpiar_ia(txt, maximo=3500):
    t = (txt or "").strip()
    if len(t) > maximo:
        t = t[:maximo].rsplit("\n", 1)[0] + "\n…"
    t = esc(t)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
