#!/usr/bin/env python3
"""ejecutor v1 — ejecuta en SIMULADO las señales que Vigía envía a Telegram.

- Lee las señales y el corredor de Vigía en solo lectura (bot.db).
- Elige un contrato ITM (delta 0.60–0.70) con cotizaciones reales del servicio `datos`.
- "Llena" en simulado: P&L paper al precio medio y P&L realista (entrada al ask, salida al bid).
- Sale por: cierre 15:50, fin del corredor de Vigía, stop/trailing propio en el subyacente, stop de prima o señal opuesta.
- Avisa por Telegram (solo sendMessage). No tiene llaves de broker: no puede enviar órdenes.

Uso: python ejecutor.py            (bucle)
     python ejecutor.py --estado | --on | --off | --una-vez
"""
import html
import logging
import os
import sys
import time
import tomllib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import reglas as R
from fuentes import Datos, ErrorDatos, Telegram, Vigia
from libro import Libro

ET = ZoneInfo("America/New_York")
log = logging.getLogger("ejecutor")
VENTANA_LECTURA_MIN = 10  # minutos hacia atrás que se leen en bot.db en cada ciclo


def ahora_et():
    return datetime.now(ET)


def cargar_config(ruta):
    with open(ruta, "rb") as f:
        c = tomllib.load(f)
    return {**c["ejecutor"], **c["contrato"], **c["riesgo"], **c.get("avisos", {})}


def f2(x):
    return "—" if x is None else f"{x:,.2f}"


class Ejecutor:
    def __init__(self, cfg, vigia, datos, libro, tg, reloj=ahora_et):
        self.cfg, self.vigia, self.datos, self.libro, self.tg, self.reloj = cfg, vigia, datos, libro, tg, reloj

    # ───────────── ciclo ─────────────
    def ciclo(self):
        ahora = self.reloj()
        self.libro.put("latido", ahora.isoformat(timespec="seconds"))
        self.revisar_posiciones(ahora)
        self.nuevas_senales(ahora)
        self.resumen_si_toca(ahora)

    # ───────────── entradas ─────────────
    def nuevas_senales(self, ahora):
        desde = (ahora - timedelta(minutes=VENTANA_LECTURA_MIN)).isoformat(timespec="seconds")
        for s in self.vigia.senales_desde(desde):
            if self.libro.vista(s["gatillo_id"]):
                continue
            accion, motivo = self.decidir(s, ahora)
            if accion is None:
                continue  # todavía no se puede decidir (falta el corredor o falló datos): reintenta el próximo ciclo
            self.libro.marcar(s, accion, motivo, ahora)
            log.info("Señal #%s %s %s -> %s (%s)", s["gatillo_id"], s["ticker"], s["direccion"], accion, motivo)

    def decidir(self, s, ahora):
        """(accion, motivo) o (None, motivo) si hay que reintentar."""
        edad = R.edad_min(s["ts"], ahora)
        vieja = edad > float(self.cfg["edad_max_senal_min"])
        if s["ticker"] in self.cfg["tickers_excluidos"]:
            return "SALTADA", "ticker excluido"
        if vieja:
            return "SALTADA", f"señal vieja ({edad:.1f} min)"
        abiertas = self.libro.abiertas()
        mismo = [p for p in abiertas if p["ticker"] == s["ticker"]]
        if mismo and mismo[0]["direccion"] != s["direccion"]:
            self.cerrar_por_motivo(mismo[0], "señal opuesta", ahora)
            return "SALTADA", "señal opuesta: cerró la posición abierta y no abre otra"
        if mismo:
            return "SALTADA", "ya hay posición en el ticker"
        bloqueo = self.bloqueo_entrada(ahora, len(abiertas))
        if bloqueo:
            return "SALTADA", bloqueo
        if s.get("entrada") is None or s.get("stop") is None:
            return None, "esperando el plan del corredor"
        try:
            return self.abrir(s, ahora)
        except (ErrorDatos, OSError, ValueError, KeyError) as e:
            log.warning("No se pudo abrir #%s: %s", s["gatillo_id"], e)
            return None, "error de datos"

    def bloqueo_entrada(self, ahora, n_abiertas):
        if not self.libro.activo():
            return "ejecutor apagado"
        parado = self.libro.get(f"parado:{ahora.date()}")
        if parado:
            return f"día apagado: {parado}"
        if not R.en_ventana_entrada(ahora, self.cfg["hora_ultima_entrada"]):
            return "fuera del horario de entradas"
        if n_abiertas >= int(self.cfg["max_posiciones"]):
            return f"máximo {self.cfg['max_posiciones']} posiciones"
        return None

    def abrir(self, s, ahora):
        tk, dirn, stop = s["ticker"], s["direccion"], float(s["stop"])
        precio = self.datos.precios([tk]).get(tk)
        if precio is None:
            return None, "sin precio del subyacente"
        if R.cruzo_nivel(dirn, precio, stop):
            return "SALTADA", "el precio ya pasó el stop"
        objetivo = R.vencimiento_objetivo(ahora, self.cfg["hora_corte_0dte"])
        vence, snaps = self.datos.cadena_itm(tk, dirn, objetivo, precio, self.cfg)
        c = R.elegir_contrato(snaps, self.cfg["delta_min"], self.cfg["delta_max"], self.cfg["delta_ideal"])
        if not c:
            return "SALTADA", f"sin contrato con delta {self.cfg['delta_min']}–{self.cfg['delta_max']}"
        delta, bid, ask = float(c["delta"]), float(c["bid"]), float(c["ask"])
        riesgo1 = R.riesgo_un_contrato(delta, precio - stop, bid, ask)
        n = R.contratos_a_operar(riesgo1, self.cfg["riesgo_por_trade"], self.cfg["riesgo_max_un_contrato"])
        if n == 0:
            return "SALTADA", f"1 contrato arriesga {riesgo1:.0f} (> {self.cfg['riesgo_max_un_contrato']:g})"
        mid = R.medio(bid, ask)
        t = {"gatillo_id": s["gatillo_id"], "modo": self.cfg["modo"], "ticker": tk, "direccion": dirn,
             "conviccion": s.get("conviccion_final"), "contrato": c["symbol"], "vence": vence.isoformat(),
             "strike": float(c.get("strike_price") or 0), "delta": delta, "contratos": n,
             "riesgo_estimado": round(riesgo1 * n, 2), "ts_entrada": ahora.isoformat(timespec="seconds"),
             "und_entrada": precio, "stop_und": stop, "bid_e": bid, "ask_e": ask, "entrada_paper": mid,
             "entrada_real": ask, "slippage": round(ask - mid, 4)}
        self.libro.abrir(t)
        self.avisar_entrada(t, vence != objetivo)
        return "EJECUTADA", c["symbol"]

    # ───────────── salidas ─────────────
    def revisar_posiciones(self, ahora):
        abiertas = self.libro.abiertas()
        if not abiertas:
            return
        try:
            precios = self.datos.precios({p["ticker"] for p in abiertas})
        except (ErrorDatos, OSError, ValueError) as e:
            log.warning("Sin precios del subyacente: %s", e)
            precios = {}
        for p in abiertas:
            try:
                self.revisar_una(p, ahora, precios.get(p["ticker"]))
            except (ErrorDatos, OSError, ValueError) as e:
                log.warning("No se pudo revisar %s: %s", p["contrato"], e)

    def revisar_una(self, p, ahora, precio):
        cot = self.datos.cotizacion(p["contrato"])
        mid = R.medio(*cot) if cot else None
        corredor = self.vigia.corredor(p["gatillo_id"])
        motivo = self.libro.get(f"cerrar:{p['id']}") or R.motivo_salida(p, ahora, corredor, precio, mid, self.cfg)
        if motivo:
            self.cerrar(p, motivo, ahora, cot, precio)

    def cerrar_por_motivo(self, p, motivo, ahora):
        self.libro.put(f"cerrar:{p['id']}", motivo)  # si no hay cotización ahora, revisar_una lo reintenta
        try:
            cot = self.datos.cotizacion(p["contrato"])
            precio = self.datos.precios([p["ticker"]]).get(p["ticker"])
        except (ErrorDatos, OSError, ValueError) as e:
            log.warning("Sin cotización para cerrar %s: %s", p["contrato"], e)
            cot, precio = None, None
        self.cerrar(p, motivo, ahora, cot, precio)

    def cerrar(self, p, motivo, ahora, cot, precio):
        tarde = R.minutos(ahora) >= R.hm(self.cfg["hora_cierre"]) + 8
        if not cot and not tarde:
            log.warning("Sin cotización de %s: reintento el cierre (%s)", p["contrato"], motivo)
            return
        bid, ask = cot if cot else (0.0, 0.0)
        if not cot:
            motivo += " · sin cotización: se asume pérdida total"
        salida_paper = R.medio(bid, ask)
        datos = {"ts_salida": ahora.isoformat(timespec="seconds"), "und_salida": precio, "bid_s": bid, "ask_s": ask,
                 "salida_paper": salida_paper, "salida_real": bid, "motivo_salida": motivo,
                 "pnl_paper": R.pnl(p["entrada_paper"], salida_paper, p["contratos"]),
                 "pnl_real": R.pnl(p["entrada_real"], bid, p["contratos"])}
        self.libro.cerrar(p["id"], datos)
        self.avisar_salida({**p, **datos})
        self.revisar_limites(ahora)

    def revisar_limites(self, ahora):
        clave = f"parado:{ahora.date()}"
        if self.libro.get(clave):
            return
        pnls = [t["pnl_real"] for t in self.libro.cerradas_del_dia(ahora.date().isoformat())]
        motivo = R.dia_parado(pnls, int(self.cfg["perdidas_seguidas_max"]), float(self.cfg["perdida_diaria_max"]))
        if motivo:
            self.libro.put(clave, motivo)
            self.tg.enviar(f"🛑 <b>Ejecutor</b>: sin entradas nuevas hoy — {html.escape(motivo)}. "
                           f"Las posiciones abiertas siguen con su salida.")

    # ───────────── avisos ─────────────
    def avisar_entrada(self, t, vence_lejano):
        nota = " (sin vencimiento diario)" if vence_lejano else ""
        self.tg.enviar(
            f"🤖 <b>Ejecutor [{t['modo']}]</b> · {'🟢' if t['direccion'] == 'CALL' else '🔴'} {t['direccion']} "
            f"<b>{html.escape(t['ticker'])}</b>\n"
            f"<code>{html.escape(t['contrato'])}</code> vence {t['vence']}{nota} · delta {abs(t['delta']):.2f}\n"
            f"{t['contratos']} contrato(s) · medio {f2(t['entrada_paper'])} · ask {f2(t['entrada_real'])}\n"
            f"Stop subyacente {f2(t['stop_und'])} · riesgo estimado ${t['riesgo_estimado']:,.0f} · "
            f"convicción {html.escape(str(t['conviccion'] or '—'))}")

    def avisar_salida(self, t):
        icono = "✅" if (t["pnl_real"] or 0) >= 0 else "❌"
        self.tg.enviar(
            f"{icono} <b>Ejecutor [{t['modo']}]</b> cierra {t['direccion']} <b>{html.escape(t['ticker'])}</b> · "
            f"{html.escape(t['motivo_salida'])}\n"
            f"<code>{html.escape(t['contrato'])}</code> · salida medio {f2(t['salida_paper'])} · bid {f2(t['salida_real'])}\n"
            f"P&L realista <b>{t['pnl_real']:+,.2f}</b> · paper {t['pnl_paper']:+,.2f}")

    def resumen_si_toca(self, ahora):
        dia = ahora.date().isoformat()
        if ahora.weekday() >= 5 or R.minutos(ahora) < R.hm(self.cfg["hora_resumen"]) or self.libro.get(f"resumen:{dia}"):
            return
        self.libro.put(f"resumen:{dia}", "1")
        self.tg.enviar(self.texto_resumen(dia))

    def texto_resumen(self, dia):
        ts = self.libro.cerradas_del_dia(dia)
        sen = {r["accion"]: r["n"] for r in self.libro.resumen_senales(dia)}
        real, paper = sum(t["pnl_real"] for t in ts), sum(t["pnl_paper"] for t in ts)
        gan = sum(1 for t in ts if t["pnl_real"] >= 0)
        L = [f"📒 <b>Ejecutor [{self.cfg['modo']}] — {dia}</b>",
             f"Señales: {sum(sen.values())} · ejecutadas {sen.get('EJECUTADA', 0)} · saltadas {sen.get('SALTADA', 0)}",
             f"Trades cerrados: {len(ts)} · ganados {gan} · perdidos {len(ts) - gan}",
             f"P&L realista <b>{real:+,.2f}</b> · paper {paper:+,.2f} · diferencia {paper - real:,.2f}"]
        L += [f"• {html.escape(t['ticker'])} {t['direccion']} {t['pnl_real']:+,.0f} ({html.escape(t['motivo_salida'])})"
              for t in ts]
        parado = self.libro.get(f"parado:{dia}")
        if parado:
            L.append(f"🛑 Día apagado: {html.escape(parado)}")
        return "\n".join(L)

    def estado(self):
        ab = self.libro.abiertas()
        L = [f"Ejecutor [{self.cfg['modo']}] · {'ENCENDIDO' if self.libro.activo() else 'APAGADO'} · "
             f"último ciclo {self.libro.get('latido', '—')}", f"Posiciones abiertas: {len(ab)}"]
        L += [f"  {p['ticker']} {p['direccion']} {p['contrato']} x{p['contratos']} desde {p['ts_entrada']}" for p in ab]
        return "\n".join(L)


def sin_llaves_de_broker():
    """El ejecutor v1 no debe tener llaves de Webull ni de otro broker en su entorno."""
    prohibidas = [k for k in os.environ if k.startswith(("WEBULL", "ETRADE", "TRADIER", "IBKR"))]
    if prohibidas:
        sys.exit(f"Se niega a arrancar: hay variables de broker en el entorno ({', '.join(prohibidas)}).")


def construir():
    cfg = cargar_config(os.environ.get("CONFIG", "/config/config.toml"))
    if cfg.get("modo") != "simulado":
        sys.exit("La v1 solo tiene modo 'simulado'.")
    vigia = Vigia(os.environ.get("VIGIA_DB", "/bot/bot.db"))
    datos = Datos(os.environ.get("DATOS_URL", "http://datos:8000/tool"))
    libro = Libro(os.environ.get("EJECUTOR_DB", "/datos/ejecutor.db"))
    return Ejecutor(cfg, vigia, datos, libro, Telegram(bool(cfg.get("telegram", True))))


def main(argv):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    sin_llaves_de_broker()
    ej = construir()
    if "--on" in argv or "--off" in argv:
        ej.libro.put("activo", "1" if "--on" in argv else "0")
        print(ej.estado())
        return
    if "--estado" in argv:
        print(ej.estado())
        return
    if "--una-vez" in argv:
        ej.ciclo()
        return
    log.info("Ejecutor v1 [%s] arrancó · %d posiciones abiertas", ej.cfg["modo"], len(ej.libro.abiertas()))
    while True:
        try:
            ej.ciclo()
        except Exception:  # noqa: BLE001 — se registra y sigue; un ciclo fallido no apaga el servicio
            log.exception("Error en el ciclo")
        time.sleep(float(ej.cfg["ciclo_seg"]))


if __name__ == "__main__":
    main(sys.argv[1:])
