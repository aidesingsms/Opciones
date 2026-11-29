#!/usr/bin/env bash
# Parche Vigía · CORREDOR: deja correr las señales enviadas (stop del plan, trailing desde +1R)
# Solo avisos por Telegram, nunca opera. Toca solo bot/bot.py y bot/config.toml (con respaldo).
# No toca motor, registro, lab ni oficina. Reinicia SOLO el bot.
# Uso en la VPS:  bash /opt/opciones/parche-vigia-corredor.sh
set -euo pipefail
B=/opt/opciones/bot; cd "$B"
TS=$(date +%Y%m%d-%H%M%S)
cp bot.py "bot.py.bak-$TS"; cp config.toml "config.toml.bak-$TS"
echo "1) Respaldo: bot.py.bak-$TS y config.toml.bak-$TS"
restaurar(){ cp "bot.py.bak-$TS" bot.py; cp "config.toml.bak-$TS" config.toml; echo "↩️  Restauré los respaldos, no reinicié nada"; }
cat > /tmp/parche_corredor.py <<'PYEOF'
import sys, re
from pathlib import Path
bot, cfgp = Path(sys.argv[1]), Path(sys.argv[2])
s = bot.read_text()
def rep(a, b):
    global s
    assert s.count(a) == 1, "no encuentro (o está repetido): " + a[:70]
    s = s.replace(a, b)
if "class Corredor" in s:
    print("bot.py ya tiene el corredor")
else:
    rep('''  ultimo_ts INTEGER, terminado INTEGER DEFAULT 0
);
"""''', '''  ultimo_ts INTEGER, terminado INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS corredor (
  gatillo_id INTEGER PRIMARY KEY,
  ticker TEXT, direccion TEXT, t_act INTEGER,
  entrada REAL, stop REAL, riesgo REAL,
  mejor REAL, mfe_r REAL, trail REAL,
  estado TEXT DEFAULT 'ESPERA',                    -- ESPERA (antes de +1R) / TRAIL / FIN
  vela_aviso TEXT, r_aviso REAL,
  r_salida REAL, motivo TEXT, ts_fin TEXT
);
"""''')
    rep('''class FiltroRiesgo:''', '''class Corredor:
    """Deja correr las señales enviadas: stop del plan hasta +activar_r; luego trailing a distancia_r del mejor precio.
    Solo avisa por Telegram. Nunca opera."""

    def __init__(self, cfg, logger, tg, silenciado):
        self.c = cfg.get("corredor") or {}
        self.tks24 = (cfg.get("riesgo") or {}).get("tickers_24h", [])
        self.L, self.tg, self.silenciado = logger, tg, silenciado

    @property
    def activo(self):
        return bool(self.c.get("activo"))

    def _lado(self, d):
        return 1 if d == "CALL" else -1

    def linea_senal(self, g):
        if not self.activo or g.get("entrada") is None or g.get("stop") is None:
            return ""
        rg = abs(g["entrada"] - g["stop"])
        return (f"\\n🏃 <b>Dejar correr</b>: stop del plan {f2(g['stop'])} (sin FALLIDA) · trailing desde "
                f"+{self.c.get('activar_r', 1.0):g}R a {self.c.get('distancia_r', 1.0):g}R del mejor precio (1R = {f2(rg)})")

    def alta(self, g):
        if not self.activo or g.get("entrada") is None or g.get("stop") is None or g["entrada"] == g["stop"]:
            return
        t = parse_ts(g.get("ts")) or ahora_et()
        vela = (self.c.get("vela_min") or 3)
        self.L.con.execute("insert or ignore into corredor(gatillo_id,ticker,direccion,t_act,entrada,stop,riesgo,mejor,mfe_r) "
                           "values(?,?,?,?,?,?,?,?,0)", (g["id"], g["ticker"], g["direccion"],
                                                         int((t + timedelta(minutes=vela)).timestamp() * 1000),
                                                         g["entrada"], g["stop"], abs(g["entrada"] - g["stop"]), g["entrada"]))
        self.L.con.commit()

    def _avisar(self, s, texto):
        self.L.decision(tipo="CORREDOR", gatillo_id=s["gatillo_id"], ticker=s["ticker"], direccion=s["direccion"],
                        etapa="corredor", aprobada=1, mensaje=texto)
        if not self.silenciado():
            self.tg.enviar(texto)

    def _fin(self, s, r, motivo, icono, precio):
        self.L.con.execute("update corredor set estado='FIN', r_salida=?, motivo=?, ts_fin=? where gatillo_id=?",
                           (round(r, 3), motivo, ahora_et().isoformat(timespec="seconds"), s["gatillo_id"]))
        self._avisar(s, f"{icono} <b>{esc(s['ticker'])} {s['direccion']}</b> · {motivo} en {f2(precio)} · "
                        f"<b>{r:+.2f}R</b> · MFE {s['mfe_r'] or 0:+.2f}R")

    def actualizar(self, px, ahora=None):
        if not self.activo:
            return
        a = ahora or ahora_et()
        act, dist = float(self.c.get("activar_r", 1.0)), float(self.c.get("distancia_r", 1.0))
        paso, hc = float(self.c.get("paso_r", 0.25)), self.c.get("hora_cierre", "15:55")
        vela_min = int(self.c.get("vela_min") or 3)
        en_sesion = a.weekday() < 5 and hm("09:30") <= minutos(a) < hm("16:00")
        for s in [dict(r) for r in self.L.con.execute("select * from corredor where estado<>'FIN'").fetchall()]:
            q = px.get(s["ticker"])
            es24 = s["ticker"] in self.tks24
            if not q or (not es24 and not en_sesion and minutos(a) < hm("16:00")):
                continue
            if a.timestamp() * 1000 < s["t_act"]:
                continue                                  # la vela de activación todavía no cerró
            p, lado, e, rg = float(q[0]), self._lado(s["direccion"]), s["entrada"], s["riesgo"]
            r = lado * (p - e) / rg
            mejor = p if lado * (p - s["mejor"]) > 0 else s["mejor"]
            mfe = lado * (mejor - e) / rg
            s["mfe_r"] = round(max(mfe, s["mfe_r"] or 0), 3)
            sets = {"mejor": mejor, "mfe_r": s["mfe_r"]}
            if not es24 and minutos(a) >= hm(hc):
                self.L.con.execute("update corredor set mejor=?, mfe_r=? where gatillo_id=?", (mejor, s["mfe_r"], s["gatillo_id"]))
                self._fin(s, r, "cierre del día", "🔔", p); continue
            if s["estado"] == "ESPERA":
                if r <= -1:
                    self._fin(s, -1.0, "tocó el stop del plan", "⛔", p); continue
                if mfe >= act:
                    trail = mejor - lado * dist * rg
                    sets.update(estado="TRAIL", trail=trail, r_aviso=round(mfe - dist, 2))
                    self._avisar(s, f"🔒 <b>{esc(s['ticker'])} {s['direccion']}</b> llegó a {mfe:+.2f}R · "
                                    f"trailing activo: stop en <b>{f2(trail)}</b> (asegura {mfe - dist:+.2f}R)")
            else:
                trail = s["trail"]
                nuevo = mejor - lado * dist * rg
                if lado * (nuevo - trail) > 0:
                    trail = nuevo; sets["trail"] = trail
                if lado * (p - trail) <= 0:
                    self.L.con.execute("update corredor set mejor=?, mfe_r=?, trail=? where gatillo_id=?",
                                       (mejor, s["mfe_r"], trail, s["gatillo_id"]))
                    self._fin(s, lado * (trail - e) / rg, "salida por trailing", "🏁", trail); continue
                asegura = lado * (trail - e) / rg
                vela = f"{a:%Y-%m-%d}-{(minutos(a) - 570) // vela_min}"
                if asegura - (s["r_aviso"] or 0) >= paso and vela != s["vela_aviso"]:
                    sets.update(r_aviso=round(asegura, 2), vela_aviso=vela)
                    self._avisar(s, f"⬆️ <b>{esc(s['ticker'])} {s['direccion']}</b> trailing sube a <b>{f2(trail)}</b> · "
                                    f"asegura {asegura:+.2f}R (máx {mfe:+.2f}R)")
            self.L.con.execute("update corredor set " + ",".join(f"{k}=?" for k in sets) + " where gatillo_id=?",
                               list(sets.values()) + [s["gatillo_id"]])
        self.L.con.commit()

    def nota_cierre(self, gid):
        if not self.activo or not self.c.get("avisar_cierre_motor", True):
            return ""
        s = self.L.con.execute("select * from corredor where gatillo_id=?", (gid,)).fetchone()
        if not s or s["estado"] == "FIN":
            return ""
        nivel = s["trail"] if s["estado"] == "TRAIL" else s["stop"]
        return (f"\\n🏃 Es la salida del motor (referencia). El corredor sigue: stop en <b>{f2(nivel)}</b>"
                + (" (trailing)" if s["estado"] == "TRAIL" else " (stop del plan)"))

    def texto(self):
        filas = self.L.con.execute("select * from corredor order by gatillo_id desc limit 12").fetchall()
        if not filas:
            return "🏃 Corredor: sin trades seguidos todavía."
        L = ["<b>🏃 Corredor</b> (últimos)"]
        for s in filas:
            if s["estado"] == "FIN":
                L.append(f"{esc(s['ticker'])} {s['direccion']} · {esc(s['motivo'] or '')} · {s['r_salida']:+.2f}R · MFE {s['mfe_r'] or 0:+.2f}R")
            else:
                nivel = s["trail"] if s["estado"] == "TRAIL" else s["stop"]
                L.append(f"{esc(s['ticker'])} {s['direccion']} · {s['estado']} · stop {f2(nivel)} · MFE {s['mfe_r'] or 0:+.2f}R")
        return "\\n".join(L)


class FiltroRiesgo:''')
    rep('''        self.seguidor = Seguidor(cfg, self.f, self.L)
''', '''        self.seguidor = Seguidor(cfg, self.f, self.L)
        self.corredor = Corredor(cfg, self.L, self.tg, self.silenciado)
''')
    rep('''        self.seguidor.actualizar()
        for tipo, g in self.scanner.eventos():''', '''        self.seguidor.actualizar()
        try:
            self.corredor.actualizar(self.seguidor.px)
        except Exception as e:  # noqa: BLE001
            log.exception("Corredor falló: %s", e)
        for tipo, g in self.scanner.eventos():''')
    rep('''                    self.avisar("CIERRE", g, self.redactor.cierre(g))''',
        '''                    self.avisar("CIERRE", g, self.redactor.cierre(g) + self.corredor.nota_cierre(g["id"]))''')
    rep('''        texto = self.redactor.senal(g, ctx, riesgo, conv, notas, None)
''', '''        texto = self.redactor.senal(g, ctx, riesgo, conv, notas, None) + self.corredor.linea_senal(g)
''')
    rep('''            self.L.marcar_enviado(did); enviado = True
''', '''            self.L.marcar_enviado(did); enviado = True
            try:
                self.corredor.alta(g)
            except Exception as e:  # noqa: BLE001
                log.warning("Corredor no pudo dar de alta #%s: %s", g["id"], e)
''')
    rep('''        if c == "/silencio":''', '''        if c == "/corredor":
            return self.corredor.texto()
        if c == "/silencio":''')
    rep('''"/silencio 30 · /reanudar\\n"''', '''"/corredor · /silencio 30 · /reanudar\\n"''')
    bot.write_text(s); print("bot.py: corredor agregado")
k = cfgp.read_text()
if re.search(r"(?m)^\[corredor\]", k):
    print("config.toml ya tiene [corredor]")
else:
    k = k.rstrip("\n") + '''

[corredor]                     # dejar correr las señales enviadas (solo avisos, nunca opera)
activo = true
activar_r = 1.0                # antes de +1R: stop del plan (sin FALLIDA)
distancia_r = 1.0              # después: stop a 1R del mejor precio, solo se mueve a favor
paso_r = 0.25                  # avisa cuando el trailing asegura +0.25R más (máx. 1 aviso por vela)
hora_cierre = "15:55"          # aviso de cierre del día (acciones)
avisar_cierre_motor = true     # al cerrar el motor (FALLIDA, etc.) recuerda que el corredor sigue
'''
    cfgp.write_text(k); print("config.toml: [corredor] agregado")
PYEOF
echo "2) Parchando"
python3 /tmp/parche_corredor.py bot.py config.toml || { echo "❌ El código no coincide con lo esperado"; restaurar; exit 1; }
if ! python3 -m py_compile bot.py || ! python3 -c "import tomllib;c=tomllib.load(open('config.toml','rb'));assert c['corredor']['activo'] is True"; then
  echo "❌ Error de sintaxis"; restaurar; exit 1
fi
echo "3) [corredor] quedó así:"; sed -n '/^\[corredor\]/,/^$/p' config.toml
echo "4) Reiniciando SOLO el bot"
cd /opt/opciones && docker compose up -d --build --no-deps bot
sleep 8; docker compose ps bot; docker compose logs --tail 10 bot
echo
echo "✅ Listo. En Telegram: /corredor muestra los trades que sigue."
echo "   Apagar sin desinstalar: activo = false en [corredor] y docker compose restart bot"
echo "   Volver atrás: cp $B/bot.py.bak-$TS $B/bot.py && cp $B/config.toml.bak-$TS $B/config.toml && cd /opt/opciones && docker compose up -d --build --no-deps bot"
