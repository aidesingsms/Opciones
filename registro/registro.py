#!/usr/bin/env python3
"""
Registro de gatillos v2 — adaptado al motor de opciones.aidesing.com.

Cada 15 s lee /interno/estado y:
  - registra cada trade que el motor pone en ACTIVADO, con plan, fuentes, GEX y contrato
  - sigue PARCIAL, el mejor precio (best) y el stop actual
  - toma el resultado oficial del log del motor ("PUT cerrado: FALLIDA · -0.28R")
  - guarda cada cambio de estado (VIGILANDO, RETESTEO, ACTIVADO, PARCIAL)
Solo lectura: nunca coloca órdenes.

Uso:
  python registro.py config.toml            # servicio 24/7
  python registro.py config.toml --probar   # lee el motor una vez y muestra lo detectado
"""
import json
import logging
import os
import re
import sqlite3
import sys
import time
import tomllib
import urllib.request
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
BASE = Path(__file__).resolve().parent
ACTIVOS = ("ACTIVADO", "PARCIAL")
RE_CIERRE = re.compile(r"^\s*(CALL|PUT)\s+cerrado:\s*(.+?)\s*·\s*([+-]?\d+(?:[.,]\d+)?)\s*R", re.I)
CANDIDATOS_PRECIO = ["quotes", "precios", "prices", "px", "last", "spot"]
log = logging.getLogger("registro")


# ---------- utilidades ----------
def cargar_config(ruta):
    with open(ruta, "rb") as f:
        return tomllib.load(f)


def obtener(d, ruta, defecto=None):
    if not ruta:
        return defecto
    cur = d
    for p in str(ruta).split("."):
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return defecto
    return cur


def num(x):
    try:
        return float(x) if x not in (None, "") else None
    except (TypeError, ValueError):
        return None


def a_et(v):
    """ISO con Z o milisegundos -> datetime ET."""
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).astimezone(ET)
    dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(ET)


def favor_pct(lado, entrada, precio):
    d = (precio - entrada) / entrada * 100
    return d if lado == "CALL" else -d


def riesgo_pct(entrada, stop):
    return abs(entrada - stop) / entrada * 100 if stop and stop != entrada else None


def a_r(lado, entrada, stop, precio):
    rp = riesgo_pct(entrada, stop)
    return round(favor_pct(lado, entrada, precio) / rp, 3) if rp else None


def hhmm(s):
    h, m = s.split(":")
    return dtime(int(h), int(m))


# ---------- base de datos ----------
def abrir_db(cfg):
    ruta = Path(cfg["db"]["ruta"])
    if not ruta.is_absolute():
        ruta = BASE / ruta
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta)
    con.row_factory = sqlite3.Row
    con.executescript((BASE / "esquema.sql").read_text(encoding="utf-8"))
    asegurar_columnas_etrade(con)  # etrade v2
    return con


# ---------- lectura del motor ----------
def leer_motor(cfg):
    fuente = cfg["motor"]["fuente"]
    if not fuente.startswith("http"):
        with open(fuente, encoding="utf-8") as f:
            return json.load(f)
    hdrs = {"Accept": "application/json"}
    token = os.environ.get(cfg["motor"].get("token_env", ""), "")
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(fuente, headers=hdrs), timeout=10) as r:
        cuerpo = r.read()
        return json.loads(cuerpo) if r.status == 200 and cuerpo else None


def extraer_precios(s, cfg):
    ruta = cfg.get("precios", {}).get("ruta", "")
    for c in ([ruta] if ruta else CANDIDATOS_PRECIO):
        d = obtener(s, c)
        if not isinstance(d, dict):
            continue
        out = {}
        for tk, v in d.items():
            if isinstance(v, dict):
                p = next((num(v.get(k)) for k in ("last", "price", "precio", "px", "p", "c", "close")
                          if num(v.get(k))), None)
            else:
                p = num(v)
            if p:
                out[str(tk).upper()] = p
        if out:
            return out, c
    return {}, None


# ---------- lógica ----------
def registrar_transicion(con, tk, lado, st, d, ahora):
    fila = con.execute("SELECT estado FROM estado_actual WHERE ticker=? AND direccion=?", (tk, lado)).fetchone()
    previo = fila["estado"] if fila else None
    if previo == st:
        return
    con.execute("INSERT OR REPLACE INTO estado_actual VALUES (?,?,?,?)", (tk, lado, st, ahora.isoformat()))
    if previo is not None:
        con.execute("INSERT OR IGNORE INTO transiciones VALUES (?,?,?,?,?,?,?)",
                    (ahora.isoformat(), tk, lado, previo, st, d.get("mode"), d.get("path")))


def nuevo_gatillo(con, cfg, s, tk, lado, d, clave, fill):
    plan = d.get("plan") or {}
    opt = d.get("opt") or {}
    bloqueo = plan.get("block") or plan.get("lastWhy")
    fuentes = {"entrada": plan.get("entrySrc"), "parcial": plan.get("partialSrc"),
               "final": plan.get("finalSrc"), "stop": plan.get("stopSrc"), "ob": plan.get("obNote")}
    cur = con.execute(
        """INSERT INTO gatillos (clave,ts,ticker,direccion,modo,ruta,conviccion,regimen,squeeze,volx,espera,
           entrada,entrada_plan,stop,parcial,final,atr,bloqueo,gex_viejo,fuentes,gex,contrato,prima,prima_stop,
           modo_global,version_reglas,snapshot,best,stop_actual)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (clave, a_et(d["at"]).isoformat(), tk, lado, d.get("mode"), d.get("path"), d.get("conv"),
         d.get("regime"), None if d.get("squeeze") is None else int(bool(d.get("squeeze"))),
         num(d.get("volx")), d.get("wait"), fill, num(plan.get("entry")), num(plan.get("stop")),
         num(plan.get("partial")), num(plan.get("final")), num(plan.get("atr")), bloqueo,
         int("GEX de hace" in (bloqueo or "")), json.dumps(fuentes, ensure_ascii=False),
         json.dumps(plan.get("gexSig"), ensure_ascii=False), opt.get("sym"), num(opt.get("entry")),
         num(opt.get("stopPx")), s.get("modo"), cfg.get("reglas", {}).get("version"),
         json.dumps(d, ensure_ascii=False), num(d.get("best")), num(d.get("stopNow"))),
    )
    try:  # etrade v2 — prima real del contrato ATM; si falla, el gatillo se registra igual
        datos = prima_etrade(cfg, tk, lado, fill)
        if datos:
            guardar_prima(con, cur.lastrowid, datos)
            log.info("PRIMA #%s %s · bid %s ask %s · delta %s · %s%s", cur.lastrowid, datos.get("et_contrato"),
                     datos.get("et_bid"), datos.get("et_ask"), datos.get("et_delta"), datos.get("et_quote"),
                     " · " + datos["et_error"] if datos.get("et_error") else "")
    except Exception as e:  # noqa: BLE001
        log.warning("Prima E*TRADE #%s falló: %s", cur.lastrowid, e)
    log.info("NUEVO #%s %s %s %s fill=%.2f conv=%s regimen=%s",
             cur.lastrowid, tk, lado, d.get("mode"), fill, d.get("conv"), d.get("regime"))
    return con.execute("SELECT * FROM gatillos WHERE id=?", (cur.lastrowid,)).fetchone()


# etrade v2 — prima real del contrato ATM (E*TRADE) al activarse el gatillo. Solo lectura.
ET_COLS = [("et_contrato", "TEXT"), ("et_vence", "TEXT"), ("et_dte", "INTEGER"), ("et_strike", "REAL"),
           ("et_bid", "REAL"), ("et_ask", "REAL"), ("et_mid", "REAL"), ("et_spread_pct", "REAL"),
           ("et_delta", "REAL"), ("et_iv", "REAL"), ("et_volumen", "INTEGER"), ("et_oi", "INTEGER"),
           ("et_quote", "TEXT"), ("et_ts", "TEXT"), ("et_error", "TEXT")]


def asegurar_columnas_etrade(con):
    tiene = {r[1] for r in con.execute("PRAGMA table_info(gatillos)")}
    for col, tipo in ET_COLS:
        if col not in tiene:
            con.execute(f"ALTER TABLE gatillos ADD COLUMN {col} {tipo}")
    con.commit()


def prima_etrade(cfg, tk, lado, precio, ahora=None):
    """Pide al puente etrade el contrato ATM del vencimiento más cercano. Nunca frena el registro."""
    import urllib.parse
    c = cfg.get("etrade") or {}
    if not c.get("activo", True) or not precio:
        return None
    ahora = ahora or datetime.now(ET)
    h24 = {t.upper() for t in cfg.get("seguimiento", {}).get("tickers_24h", [])}
    if tk in h24 or ahora.weekday() >= 5 or not (hhmm(c.get("desde", "09:30")) <= ahora.time() < hhmm(c.get("hasta", "16:00"))):
        return None
    url = c.get("url", "http://etrade:8081").rstrip("/") + "/prima?" + urllib.parse.urlencode(
        {"ticker": tk, "lado": lado, "precio": f"{precio:.2f}"})
    try:
        with urllib.request.urlopen(url, timeout=float(c.get("timeout_seg", 8))) as r:
            d = json.loads(r.read().decode() or "{}")
    except Exception as e:  # noqa: BLE001
        return {"et_error": f"{type(e).__name__}: {e}"[:200], "et_ts": ahora.isoformat()}
    if not d.get("ok"):
        return {"et_error": str(d.get("error", "sin datos"))[:200], "et_ts": ahora.isoformat()}
    return {"et_contrato": d.get("contrato"), "et_vence": d.get("vence"), "et_dte": d.get("dte"),
            "et_strike": num(d.get("strike")), "et_bid": num(d.get("bid")), "et_ask": num(d.get("ask")),
            "et_mid": num(d.get("mid")), "et_spread_pct": num(d.get("spread_pct")), "et_delta": num(d.get("delta")),
            "et_iv": num(d.get("iv")), "et_volumen": d.get("volumen"), "et_oi": d.get("oi"),
            "et_quote": d.get("quote_type"), "et_ts": ahora.isoformat()}


def guardar_prima(con, gid, datos):
    cols = [k for k in datos if k in dict(ET_COLS)]
    if cols:
        con.execute(f"UPDATE gatillos SET {', '.join(c + '=?' for c in cols)} WHERE id=?",
                    [datos[c] for c in cols] + [gid])


def seguir_activo(con, cfg, s, tk, lado, d, precio, ahora):
    at, fill = d.get("at"), num(d.get("fill"))
    if not at or not fill:
        return
    clave = f"{tk}|{lado}|{at}"
    g = con.execute("SELECT * FROM gatillos WHERE clave=?", (clave,)).fetchone()
    if g is None:
        g = nuevo_gatillo(con, cfg, s, tk, lado, d, clave, fill)
    if g["estado"] == "CERRADO":
        return
    e, stop = g["entrada"], g["stop"]
    rp = riesgo_pct(e, stop)
    best = num(d.get("best"))
    mfe = g["mfe_pct"]
    if best:
        mfe = max(mfe, favor_pct(lado, e, best))
    mae = g["mae_pct"]
    if precio is not None:
        mov = favor_pct(lado, e, precio)
        mfe, mae = max(mfe, mov), max(mae, -mov)
        mins = (ahora - datetime.fromisoformat(g["ts"])).total_seconds() / 60
        for h in cfg["seguimiento"].get("horizontes_min", [5, 15, 30, 60]):
            if mins >= h:
                con.execute("INSERT OR IGNORE INTO horizontes VALUES (?,?,?,?,?,?)",
                            (g["id"], h, ahora.isoformat(), precio, round(mov, 4), a_r(lado, e, stop, precio)))
    con.execute(
        """UPDATE gatillos SET best=COALESCE(?,best), stop_actual=COALESCE(?,stop_actual),
           mfe_pct=?, mfe_r=?, mae_pct=?, mae_r=?, ts_salida=NULL,
           ts_parcial=CASE WHEN ?='PARCIAL' AND ts_parcial IS NULL THEN ? ELSE ts_parcial END
           WHERE id=?""",
        (best, num(d.get("stopNow")), round(mfe, 4), round(mfe / rp, 3) if rp else None,
         round(mae, 4), round(mae / rp, 3) if rp and precio is not None else g["mae_r"],
         d.get("state"), ahora.isoformat(), g["id"]),
    )


def cerrar(con, g, resultado, motivo, r, ahora, precio=None):
    if r is None and precio is not None:
        r = a_r(g["direccion"], g["entrada"], g["stop"], precio)
    mov = favor_pct(g["direccion"], g["entrada"], precio) if precio is not None else None
    con.execute(
        """UPDATE gatillos SET estado='CERRADO', resultado=?, motivo_cierre=?, r_final=?,
           mov_final_pct=?, ts_cierre=? WHERE id=?""",
        (resultado, motivo, r, None if mov is None else round(mov, 4), ahora.isoformat(), g["id"]),
    )
    log.info("CERRADO #%s %s %s -> %s %sR (%s)", g["id"], g["ticker"], g["direccion"], resultado,
             "?" if r is None else r, motivo)


def procesar_log(con, entradas, ahora):
    fecha = ahora.date().isoformat()
    for e in entradas if isinstance(entradas, list) else []:
        if not isinstance(e, dict):
            continue
        tk, txt = str(e.get("tk", "")).upper(), str(e.get("txt", ""))
        clave = f"{fecha}|{e.get('t')}|{tk}|{txt}"
        cur = con.execute("INSERT OR IGNORE INTO log_motor VALUES (?,?,?,?,?)",
                          (clave, ahora.isoformat(), e.get("t"), tk, txt))
        if cur.rowcount == 0:
            continue
        m = RE_CIERRE.match(txt)
        if not m:
            continue
        lado, res, r = m.group(1).upper(), m.group(2).strip().upper(), float(m.group(3).replace(",", "."))
        g = con.execute("""SELECT * FROM gatillos WHERE ticker=? AND direccion=? AND estado='ABIERTO'
                           ORDER BY ts DESC LIMIT 1""", (tk, lado)).fetchone()
        if g:
            cerrar(con, g, res, "log del motor", r, ahora)


def ultimo_precio(con, tk):
    f = con.execute("SELECT precio FROM precios WHERE ticker=? ORDER BY ts DESC LIMIT 1", (tk,)).fetchone()
    return f["precio"] if f else None


def revisar_abiertos(con, cfg, activos, precios, ahora):
    seg = cfg["seguimiento"]
    espera = seg.get("espera_sin_log_seg", 120)
    cierre = hhmm(seg.get("cierre_dia", "16:05"))
    h24 = {t.upper() for t in seg.get("tickers_24h", [])}
    for g in con.execute("SELECT * FROM gatillos WHERE estado='ABIERTO'").fetchall():
        tk = g["ticker"]
        precio = precios.get(tk) or ultimo_precio(con, tk)
        t0 = datetime.fromisoformat(g["ts"])
        if tk not in h24 and (ahora.date() > t0.date() or ahora.time() >= cierre):
            cerrar(con, g, "FIN_DIA", "cierre del día sin resultado del motor", None, ahora, precio)
            continue
        if (tk, g["direccion"]) in activos:
            continue
        if g["ts_salida"] is None:
            con.execute("UPDATE gatillos SET ts_salida=? WHERE id=?", (ahora.isoformat(), g["id"]))
        elif (ahora - datetime.fromisoformat(g["ts_salida"])).total_seconds() >= espera:
            cerrar(con, g, "SIN_LOG", "salió de ACTIVADO sin cierre en el log", None, ahora, precio)


def procesar(con, cfg, s, ahora=None):
    """Un ciclo completo. 'ahora' se puede inyectar para pruebas."""
    ahora = ahora or datetime.now(ET)
    precios, _ = extraer_precios(s, cfg)
    for tk, p in precios.items():
        con.execute("INSERT OR IGNORE INTO precios VALUES (?,?,?)", (tk, ahora.isoformat(), p))
    procesar_log(con, s.get("log"), ahora)
    activos = set()
    for tk, lados in (s.get("trades") or {}).items():
        if not isinstance(lados, dict):
            continue
        tk = str(tk).upper()
        for lado, d in lados.items():
            lado = str(lado).upper()
            if lado not in ("CALL", "PUT") or not isinstance(d, dict):
                continue
            st = d.get("state")
            registrar_transicion(con, tk, lado, st, d, ahora)
            if st in ACTIVOS:
                activos.add((tk, lado))
                seguir_activo(con, cfg, s, tk, lado, d, precios.get(tk), ahora)
    revisar_abiertos(con, cfg, activos, precios, ahora)
    con.commit()


def purgar(con, cfg):
    dias = cfg["seguimiento"].get("retencion_precios_dias", 30)
    con.execute("DELETE FROM precios WHERE ts < ?", ((datetime.now(ET) - timedelta(days=dias)).isoformat(),))
    con.commit()


def probar(cfg):
    s = leer_motor(cfg)
    if not s:
        print("El motor respondió vacío (204): todavía no ha publicado estado.")
        return
    print("Claves del JSON:", list(s.keys()), "· modo:", s.get("modo"))
    precios, ruta = extraer_precios(s, cfg)
    print(f"Precios en vivo: {'SÍ, en ' + repr(ruta) + f' ({len(precios)} tickers)' if precios else 'NO encontrados (sin MAE ni horizontes)'}")
    conteo = {}
    for tk, lados in (s.get("trades") or {}).items():
        for lado, d in lados.items():
            st = d.get("state")
            conteo[st] = conteo.get(st, 0) + 1
            if st in ACTIVOS:
                plan = d.get("plan") or {}
                print(f"  {st:9} {tk:6} {lado:4} fill={d.get('fill')} stop={plan.get('stop')} "
                      f"parcial={plan.get('partial')} final={plan.get('final')} conv={d.get('conv')} "
                      f"regimen={d.get('regime')} contrato={(d.get('opt') or {}).get('sym')}")
    print("Estados:", conteo)
    cierres = [e for e in (s.get("log") or []) if RE_CIERRE.match(str(e.get("txt", "")))]
    print(f"Cierres en el log: {len(cierres)}")
    for e in cierres[:5]:
        m = RE_CIERRE.match(e["txt"])
        print(f"  {e.get('t')} {e.get('tk')} {m.group(1)} -> {m.group(2)} {m.group(3)}R")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cfg = cargar_config(sys.argv[1])
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if "--probar" in sys.argv:
        probar(cfg)
        return
    con = abrir_db(cfg)
    intervalo = cfg["motor"].get("intervalo_seg", 15)
    log.info("Registro v2 iniciado · fuente=%s · cada %ss", cfg["motor"]["fuente"], intervalo)
    ultima_purga, avisos = 0.0, 0
    while True:
        try:
            s = leer_motor(cfg)
            if s:
                procesar(con, cfg, s)
                avisos = 0
            else:
                if avisos % 40 == 0:
                    log.info("Motor sin estado todavía (204)")
                avisos += 1
            if time.time() - ultima_purga > 86400:
                purgar(con, cfg)
                ultima_purga = time.time()
        except Exception as e:  # el servicio nunca se cae por un ciclo malo
            con.rollback()
            log.warning("Ciclo con error: %s", e)
        time.sleep(intervalo)


if __name__ == "__main__":
    main()
