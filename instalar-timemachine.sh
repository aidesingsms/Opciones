#!/usr/bin/env bash
# Fase 1: instala el Time Machine (day-trader-skill, MIT) en /opt/opciones/daytrader.
# NO reinicia nada: ni la app, ni el motor, ni Vigía. Solo instala y prueba.
set -euo pipefail
SHA=3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd
DEST=/opt/opciones/daytrader
cd /opt/opciones || { echo "ERROR: no existe /opt/opciones"; exit 1; }
command -v python3 >/dev/null || { echo "ERROR: falta python3"; exit 1; }

echo "== 1. Descargar day-trader-skill (versión fija ${SHA:0:7}) =="
TS=$(date +%s); TMP=$(mktemp -d)
[ -d "$DEST" ] && mv "$DEST" "$DEST.respaldo.$TS" && echo "Respaldo anterior: $DEST.respaldo.$TS"
mkdir -p "$DEST"
curl -fsSL "https://codeload.github.com/Jakeschincariol/day-trader-skill/tar.gz/$SHA" | tar xz -C "$TMP"
mv "$TMP"/day-trader-skill-* "$DEST/repo"
cp "$DEST/repo/trader-timemachine/timemachine.py" "$DEST/"
cp "$DEST/repo/LICENSE" "$DEST/LICENSE-day-trader-skill"
cp "$DEST/repo/tests/fixtures/trader-timemachine/TSLA-60d5m.json.gz" "$DEST/prueba-TSLA-60d5m.json.gz"

echo "== 2. Instalar probabilidad.py (CALL/PUT, en español) =="
cat > "$DEST/probabilidad.py" <<'PYEOF'
#!/usr/bin/env python3
"""Probabilidad de un gatillo (CALL/PUT) con el Time Machine de day-trader-skill.

Toma la entrada, el stop y el objetivo del SUBYACENTE y simula el resto de la
sesion 10.000 veces con las velas de 5 min del propio ticker (ultimos ~60 dias,
Yahoo). Devuelve: % objetivo primero, % stop primero, % ninguno, R promedio y
un veredicto en espanol. Es una simulacion, no una prediccion, y mide el
subyacente, no la prima (theta/IV no entran).

Uso:
  python3 probabilidad.py SPY CALL 590.10 588.90 592.50             # hora = ultima vela cerrada
  python3 probabilidad.py QQQ PUT 510.2 511.4 508.0 --hora 10:15 --json
  python3 probabilidad.py --demo SPY                                 # sesion anterior, 10:15
  python3 probabilidad.py --prueba                                   # sin red, datos guardados de TSLA

Desde Python:
  from probabilidad import calcular
  r = calcular("SPY", "CALL", 590.10, 588.90, 592.50)   # dict; r["linea"] es el texto para Telegram
"""

import argparse
import datetime
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timemachine as tm  # noqa: E402

AQUI = os.path.dirname(os.path.abspath(__file__))
CACHE_SEG = 120          # reusar la descarga de Yahoo por ticker durante 2 min
HASTA_DEF = "15:55"      # fin de cada simulacion (salida 0DTE)
REPLAYS_DEF = 10000
_cache = {}
_lock = threading.Lock()

# Tickers que no siguen la sesion NYSE: no se simulan con esta herramienta.
NO_NYSE = {"BTC", "BTCUSD", "BTC-USD", "ETH", "ETHUSD"}


class ErrorProb(Exception):
    pass


def _chart(sym, offline=None):
    if offline:
        return tm.read_offline(offline, sym), "offline"
    ahora = time.time()
    with _lock:
        c = _cache.get(sym)
        if c and ahora - c[0] < CACHE_SEG:
            return c[1], "yahoo (cache)"
    txt = tm.fetch_chart(sym)
    with _lock:
        _cache[sym] = (ahora, txt)
    return txt, "yahoo"


def _hhmm(m):
    return "%02d:%02d" % (m // 60, m % 60)


def _veredicto(mc):
    lv = tm.lean(mc)
    if lv is None:
        return "Ninguna simulación tocó objetivo ni stop: decide el precio al final", "⚪"
    d = lv[0]
    if abs(d) < tm.COIN_FLIP:
        return "Moneda al aire", "🟡"
    if abs(d) < tm.STRONG:
        return ("Inclina al objetivo", "🟢") if d > 0 else ("Inclina al stop", "🟠")
    return ("Fuerte al objetivo", "🟢") if d > 0 else ("Fuerte al stop", "🔴")


def calcular(ticker, direccion, entrada, stop, objetivo, hora=None, fecha=None,
             hasta=HASTA_DEF, replays=REPLAYS_DEF, offline=None, ahora_utc=None):
    """CALL = largo en el subyacente (stop < entrada < objetivo); PUT = corto (objetivo < entrada < stop).
    hora: "HH:MM" ET del gatillo; se usa la ultima vela de 5 min CERRADA a esa hora."""
    sym = str(ticker).strip().upper()
    if sym in NO_NYSE:
        raise ErrorProb("%s no sigue la sesión NYSE; el Time Machine no aplica" % sym)
    d = str(direccion).strip().upper()
    if d not in ("CALL", "PUT"):
        raise ErrorProb("dirección debe ser CALL o PUT, llegó %r" % direccion)
    side = "buy" if d == "CALL" else "sell"
    entrada, stop, objetivo = float(entrada), float(stop), float(objetivo)
    if d == "CALL" and not stop < entrada < objetivo:
        raise ErrorProb("un CALL necesita stop < entrada < objetivo (stop %s, entrada %s, objetivo %s)"
                        % (stop, entrada, objetivo))
    if d == "PUT" and not objetivo < entrada < stop:
        raise ErrorProb("un PUT necesita objetivo < entrada < stop (objetivo %s, entrada %s, stop %s)"
                        % (objetivo, entrada, stop))
    now = ahora_utc or datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    et = tm.to_eastern(now)
    fecha = fecha or et.date().isoformat()
    if hora is None:
        hora = et.strftime("%H:%M")
    hh, mm = (int(x) for x in str(hora).split(":")[:2])
    cierre = ((hh * 60 + mm) // 5) * 5          # cierre de la ultima vela de 5 min completa
    try:
        txt, fuente = _chart(sym, offline)
        meta, bars, _ = tm.parse_bars(tm.chart_result(txt, sym), now)
        dia = tm.split_sessions(bars).get(fecha, {})
        k = (cierre - tm.OPEN_MIN) // 5 - 1
        k_disp = [i for i in dia if i <= k]
        if not k_disp:
            raise ErrorProb("todavía no hay velas de 5 min cerradas de %s el %s antes de las %s"
                            % (sym, fecha, _hhmm(cierre)))
        k_usado = max(k_disp)                       # Yahoo puede venir 1-2 velas atrasado
        plan = tm.normalize_plan({
            "symbol": sym, "side": side, "date": fecha, "entry": entrada, "stop": stop,
            "target": objetivo, "entry_bar": k_usado, "setup": "vigia", "interval": "5m"})
        doc = tm.time_machine(txt, plan, now, replays=replays, until=hasta, source=fuente)
    except tm.TMError as e:
        raise ErrorProb(str(e))
    mc = doc["mc"]
    ver, icono = _veredicto(mc)
    r = {
        "ticker": sym, "direccion": d, "fecha": fecha,
        "entrada": entrada, "stop": stop, "objetivo": objetivo,
        "vela_usada": _hhmm(tm.OPEN_MIN + 5 * (k_usado + 1)),
        "velas_atraso": k - k_usado, "hasta": mc["until"],
        "r_objetivo": mc["r_at_target"],
        "p_objetivo": mc["p_target"], "p_stop": mc["p_stop"], "p_ninguno": mc["p_neither"],
        "p_verde": mc["p_green"], "r_promedio": mc["avg_R"],
        "cierre_mediana": mc["median_close"], "cierre_p5": mc["p5_close"], "cierre_p95": mc["p95_close"],
        "sesiones": mc["pool_sessions"], "replays": mc["replays"],
        "veredicto": ver, "icono": icono, "fuente": fuente,
        "avisos": doc.get("warnings", []),
    }
    r["linea"] = ("🎲 Time Machine %s · Obj %.0f%% · Stop %.0f%% · Ninguno %.0f%% · R prom %+.2f · %s"
                  % (icono, 100 * r["p_objetivo"], 100 * r["p_stop"], 100 * r["p_ninguno"],
                     r["r_promedio"], ver))
    return r


def _demo(sym, offline=None, ahora_utc=None):
    """La sesion completa mas reciente, vela de las 10:15, stop -0.25 %, objetivo +0.50 % (CALL)."""
    now = ahora_utc or datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    txt, _ = _chart(sym, offline)
    _, bars, _ = tm.parse_bars(tm.chart_result(txt, sym), now)
    dias = tm.split_sessions(bars)
    k = (10 * 60 + 15 - tm.OPEN_MIN) // 5 - 1
    fechas = sorted(f for f, v in dias.items() if k in v and len(v) >= tm.SESSION_BARS - 1)
    if len(fechas) < tm.MIN_SESSIONS + 1:
        raise ErrorProb("pocos días con datos de %s para la demo" % sym)
    f = fechas[-1]
    e = round(dias[f][k]["c"], 2)
    return calcular(sym, "CALL", e, round(e * 0.9975, 2), round(e * 1.005, 2), hora="10:15", fecha=f,
                    offline=offline, ahora_utc=now)


def main(argv=None):
    p = argparse.ArgumentParser(description="Probabilidad de un gatillo con el Time Machine")
    p.add_argument("ticker", nargs="?")
    p.add_argument("direccion", nargs="?", help="CALL o PUT")
    p.add_argument("entrada", nargs="?", type=float)
    p.add_argument("stop", nargs="?", type=float)
    p.add_argument("objetivo", nargs="?", type=float)
    p.add_argument("--hora", help="HH:MM ET del gatillo (por defecto ahora)")
    p.add_argument("--fecha", help="YYYY-MM-DD (por defecto hoy, NY)")
    p.add_argument("--hasta", default=HASTA_DEF)
    p.add_argument("--replays", type=int, default=REPLAYS_DEF)
    p.add_argument("--offline", help="JSON de Yahoo guardado (.json/.json.gz)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--demo", action="store_true", help="prueba con la sesión anterior (necesita red)")
    p.add_argument("--prueba", action="store_true", help="prueba sin red con datos guardados de TSLA")
    a = p.parse_args(argv)
    try:
        if a.prueba:
            r = calcular("TSLA", "CALL", 364.18, 358.32, 370.04, hora="10:15", fecha="2026-10-19",
                         hasta="16:00", offline=os.path.join(AQUI, "prueba-TSLA-60d5m.json.gz"),
                         ahora_utc=datetime.datetime(2026, 10, 19, 21, 0))
            esperado = (0.294, 0.255)
            ok = abs(r["p_objetivo"] - esperado[0]) < 0.002 and abs(r["p_stop"] - esperado[1]) < 0.002
            print(r["linea"])
            print("PRUEBA OK (coincide con el ejemplo del repo: 29.4% / 25.5%)" if ok else
                  "PRUEBA FALLÓ: esperado 29.4%% / 25.5%%, salió %.1f%% / %.1f%%"
                  % (100 * r["p_objetivo"], 100 * r["p_stop"]))
            return 0 if ok else 1
        if a.demo:
            if not a.ticker:
                p.error("--demo necesita un ticker")
            r = _demo(a.ticker.upper(), a.offline)
        else:
            if None in (a.ticker, a.direccion, a.entrada, a.stop, a.objetivo):
                p.error("faltan datos: TICKER CALL|PUT ENTRADA STOP OBJETIVO")
            r = calcular(a.ticker, a.direccion, a.entrada, a.stop, a.objetivo, a.hora, a.fecha,
                         a.hasta, a.replays, a.offline)
    except (ErrorProb, tm.TMError) as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print("%s %s %s · entrada %s · stop %s · objetivo %s (%.2fR) · vela %s · hasta %s"
              % (r["ticker"], r["direccion"], r["fecha"], r["entrada"], r["stop"], r["objetivo"],
                 r["r_objetivo"], r["vela_usada"], r["hasta"]))
        print(r["linea"])
        print("Cierre simulado: mediana %s · rango 5–95%% %s – %s · %d sesiones · %d simulaciones"
              % (r["cierre_mediana"], r["cierre_p5"], r["cierre_p95"], r["sesiones"], r["replays"]))
        for w in r["avisos"]:
            print("Aviso:", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
PYEOF
chmod +x "$DEST/probabilidad.py"; rm -rf "$TMP"

echo "== 3. Prueba sin red (debe decir PRUEBA OK) =="
python3 -I "$DEST/probabilidad.py" --prueba

echo "== 4. Prueba real con Yahoo desde el VPS (sesión anterior, 10:15) =="
for T in SPY QQQ; do python3 -I "$DEST/probabilidad.py" --demo "$T" || echo "($T falló: pégame el error)"; sleep 1; done

echo
echo "== 5. Diagnóstico para la fase 2 (conectarlo a Vigía). Pégame TODO desde aquí =="
echo "-- Dockerfile del bot:"; grep -nE '^(FROM|COPY|ADD|WORKDIR|CMD)' bot/Dockerfile || true
echo "-- Volúmenes del bot en docker-compose:"; python3 - <<'PY' || true
import re
s=open("docker-compose.yml").read() if __import__("os").path.exists("docker-compose.yml") else open("compose.yaml").read()
m=re.search(r"\n  bot:\n(.*?)(?=\n  \w[\w-]*:\n|\Z)", s, re.S); print(m.group(1) if m else "no encontré el servicio bot")
PY
echo "-- Dónde arma Vigía la señal:"; grep -nE 'SEÑAL|def (enviar|mensaje|formatear|armar_mensaje|aviso)|class Signal|class Escritor|conviccion_final' bot/bot.py | head -30 || true
echo "-- Tabla gatillos:"; DB=$(find /opt/opciones -name 'registro.db' -not -path '*respaldo*' 2>/dev/null | head -1); echo "$DB"
[ -n "$DB" ] && command -v sqlite3 >/dev/null && sqlite3 "$DB" ".schema gatillos" || true

cat <<FIN

=== FASE 1 LISTA ===
Probar a mano cuando quieras (no envía nada):
  python3 $DEST/probabilidad.py SPY CALL 590.10 588.90 592.50
  python3 $DEST/probabilidad.py QQQ PUT 510.20 511.40 508.00 --hora 10:15
FIN
