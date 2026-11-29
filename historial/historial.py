#!/usr/bin/env python3
"""Historial del motor: guarda el estado completo del motor (GEX, niveles, gatillos)
cada 5 minutos en horario de mercado, para poder hacer backtests con GEX real.
Solo lee: nunca toca el motor, el bot ni órdenes. Sin dependencias salvo tzdata.

Uso:
  python historial.py              # servicio 24/7
  python historial.py --probar     # lee una vez y muestra qué trae el JSON (no guarda)
  python historial.py --ahora      # guarda un snapshot ya, aunque esté fuera de horario
  python historial.py --resumen    # snapshots guardados por día
  python historial.py --exportar 2026-11-20 > dia.jsonl
"""
import hashlib, json, os, sqlite3, sys, time, urllib.request, zlib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
DB = os.environ.get("HIST_DB", "/app/datos/historial.db")
CONFIG = os.environ.get("HIST_CONFIG", "/config/config.toml")
CADA_MIN = int(os.environ.get("HIST_CADA_MIN", "5"))
INICIO, FIN = (9, 25), (16, 5)          # ventana ET, lunes a viernes
CLAVES_GEX = ("gex", "gamma", "flip", "wall", "muro", "pared", "dex", "zero", "cero", "vanna", "charm")


def log(*a):
    print(datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S ET"), *a, flush=True)


def fuente():
    url = os.environ.get("HIST_FUENTE")
    if url:
        return url
    import tomllib
    with open(CONFIG, "rb") as f:
        return tomllib.load(f)["motor"]["fuente"]


def leer():
    req = urllib.request.Request(fuente())
    tok = os.environ.get("REGISTRO_TOKEN_MOTOR", "")
    if tok:
        req.add_header("Authorization", "Bearer " + tok)
    with urllib.request.urlopen(req, timeout=20) as r:
        if r.status == 204:
            return None
        return r.read()


def db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB)
    c.executescript("""
    create table if not exists snapshots(
      id integer primary key, ts_utc text not null, ts_et text not null, fecha text not null,
      bytes integer, sha1 text, json_z blob not null);
    create index if not exists ix_snap_fecha on snapshots(fecha);
    create table if not exists kv(k text primary key, v text);
    """)
    return c


def guardar(c, crudo):
    json.loads(crudo)                      # valida que sea JSON
    sha = hashlib.sha1(crudo).hexdigest()
    ult = c.execute("select sha1 from snapshots order by id desc limit 1").fetchone()
    if ult and ult[0] == sha:
        return "repetido"                  # el motor no publicó nada nuevo
    ahora = datetime.now(timezone.utc)
    et = ahora.astimezone(ET)
    c.execute("insert into snapshots(ts_utc,ts_et,fecha,bytes,sha1,json_z) values(?,?,?,?,?,?)",
              (ahora.isoformat(timespec="seconds"), et.isoformat(timespec="seconds"),
               et.date().isoformat(), len(crudo), sha, zlib.compress(crudo, 9)))
    c.commit()
    return "guardado"


def en_horario(t):
    return t.weekday() < 5 and INICIO <= (t.hour, t.minute) <= FIN


def servicio():
    c = db()
    log(f"Historial iniciado · cada {CADA_MIN} min · {INICIO[0]}:{INICIO[1]:02d}–{FIN[0]}:{FIN[1]:02d} ET · {DB}")
    ultimo = None
    while True:
        t = datetime.now(ET)
        bloque = (t.date(), t.hour, t.minute // CADA_MIN)
        if en_horario(t) and t.minute % CADA_MIN == 0 and bloque != ultimo:
            ultimo = bloque
            try:
                crudo = leer()
                r = "sin estado (204)" if crudo is None else guardar(c, crudo)
                n = c.execute("select count(*) from snapshots where fecha=?", (t.date().isoformat(),)).fetchone()[0]
                log(f"{r} · hoy {n}")
            except Exception as e:
                log("error:", repr(e)[:300])
        time.sleep(10)


def recorrer(o, ruta="", out=None, prof=0):
    out = [] if out is None else out
    if prof > 6 or len(out) > 400:
        return out
    if isinstance(o, dict):
        for k, v in o.items():
            recorrer(v, f"{ruta}.{k}" if ruta else str(k), out, prof + 1)
    elif isinstance(o, list):
        if o:
            recorrer(o[0], ruta + "[]", out, prof + 1)
    else:
        out.append((ruta, o))
    return out


def probar():
    crudo = leer()
    if crudo is None:
        print("HTTP 204: el motor todavía no publicó estado. Repite en un minuto."); return
    d = json.loads(crudo)
    print(f"OK · {len(crudo):,} bytes · comprimido {len(zlib.compress(crudo, 9)):,} bytes")
    if isinstance(d, dict):
        print("Claves principales:", ", ".join(list(d)[:30]))
    hojas = recorrer(d)
    gex = [(r, v) for r, v in hojas if any(k in r.lower() for k in CLAVES_GEX)]
    print(f"\nCampos de GEX/niveles encontrados: {len(gex)}")
    vistos = set()
    for r, v in gex:
        corto = ".".join(p for p in r.split(".") if not p.isupper() or "[]" in p)  # quita nombres de ticker
        if corto in vistos:
            continue
        vistos.add(corto)
        print(f"  {r} = {str(v)[:40]}")
        if len(vistos) >= 40:
            break
    if not gex:
        print("  ⚠️ No veo campos de GEX. Pega esta salida en el chat para revisarlo.")
        for r, v in hojas[:40]:
            print(f"  {r} = {str(v)[:40]}")


def resumen():
    c = db()
    filas = c.execute("select fecha, count(*), min(substr(ts_et,12,5)), max(substr(ts_et,12,5)), "
                      "sum(length(json_z)) from snapshots group by fecha order by fecha").fetchall()
    if not filas:
        print("Todavía no hay snapshots."); return
    print("fecha       snaps  desde  hasta   tamaño")
    for f, n, a, b, z in filas:
        print(f"{f}  {n:5d}  {a}  {b}  {z/1024:7.0f} KB")
    print(f"Total en disco: {os.path.getsize(DB)/1048576:.1f} MB")


def exportar(fecha):
    c = db()
    for ts, z in c.execute("select ts_et, json_z from snapshots where fecha=? order by id", (fecha,)):
        sys.stdout.write(json.dumps({"ts_et": ts, "estado": json.loads(zlib.decompress(z))}) + "\n")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        servicio()
    elif a[0] == "--probar":
        probar()
    elif a[0] == "--ahora":
        c = db(); crudo = leer()
        print("sin estado (204)" if crudo is None else guardar(c, crudo))
    elif a[0] == "--resumen":
        resumen()
    elif a[0] == "--exportar" and len(a) > 1:
        exportar(a[1])
    else:
        print(__doc__)
