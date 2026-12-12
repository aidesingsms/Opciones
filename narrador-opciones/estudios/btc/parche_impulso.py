"""impulso v1 (aprobado por Orlando el 12-dic-2026): Narrador no bloquea mientras el precio viene de un impulso fuerte
(|mom_5| >= 0.5 o |mom_15| >= 0.6 en unidades de σ, velas de 1 min cerradas). Espera a que se calme y bloquea si
p sigue >= 0.80. Estudio de 180 días: 5m 86.9 % -> 88.8 %, 15m 86.7 % -> 88.9 % (ver contexto/LEEME.md).
Se corre en el servidor narrador: python3 parche_impulso.py /opt/polymarket  (hace respaldos con fecha)."""
import shutil
import sys
from datetime import datetime

MARCA = "impulso v1"

SOMBRA = [
    # 1) columnas nuevas
    ('"p_viejo", "objetivo_oficial", "fuente"]',
     '"p_viejo", "objetivo_oficial", "fuente", "mom_5", "mom_15", "espera_impulso"]   # impulso v1'),
    # 2) función del filtro, después del modelo
    ('''def prob_up(px, objetivo, cerradas, ms_restantes):
    return phi(math.log(px / objetivo) / (sigma1(cerradas) * math.sqrt(minutos_efectivos(ms_restantes))))
''',
     '''def prob_up(px, objetivo, cerradas, ms_restantes):
    return phi(math.log(px / objetivo) / (sigma1(cerradas) * math.sqrt(minutos_efectivos(ms_restantes))))


MOM5_MAX, MOM15_MAX = 0.5, 0.6   # impulso v1


def impulso(cerradas):
    """impulso v1: movimiento de los últimos 5 y 15 min en unidades de σ. Si es fuerte, no se bloquea: se espera."""
    c = [b["c"] for b in cerradas[-15:]]
    if len(c) < 15 or min(c) <= 0:
        return 0.0, 0.0, False
    s = sigma1(cerradas)
    m5 = math.log(c[-1] / c[-5]) / (s * math.sqrt(5))
    m15 = math.log(c[-1] / c[-15]) / (s * math.sqrt(15))
    return m5, m15, abs(m5) >= MOM5_MAX or abs(m15) >= MOM15_MAX
'''),
    # 3) el filtro antes de bloquear
    ('''            if (now - st) / ms >= LOCK_AFTER and pl >= LOCK:
                bid = ask = last = None''',
     '''            if (now - st) / ms >= LOCK_AFTER and pl >= LOCK:
                m5, m15, fuerte = impulso(cerradas)   # impulso v1
                if fuerte:
                    if not getattr(C, "espera_imp", ""):
                        C.espera_imp = lado
                        log.info("ESPERA %s %sm %s %.1f%%: impulso fuerte (mom5 %.2f, mom15 %.2f)", activo, w, lado, pl * 100, m5, m15)
                        self.evento("espera", activo, w, f"{activo} {w}m espera: impulso fuerte {'↑' if lado == 'UP' else '↓'} {pl*100:.0f}%")
                    C.imp_ahora = True
                    continue
                bid = ask = last = None'''),
    # 3b) el aviso de la página se apaga solo si ya no hay impulso o p bajó de 0.80
    ('''            C.ultimo = px
''', '''            C.ultimo = px
            C.imp_ahora = False   # impulso v1
'''),
    # 4) guardar el impulso en el bloqueo
    ('''"p_viejo": round(pv if lado == "UP" else 1 - pv, 4), "fuente": fuente}''',
     '''"p_viejo": round(pv if lado == "UP" else 1 - pv, 4), "fuente": fuente,
                          "mom_5": round(m5, 3), "mom_15": round(m15, 3)}   # impulso v1'''),
    # 5) fila del CSV
    ('''                "objetivo_oficial": getattr(C, "ptb", "") or ""}   # modelo v2''',
     '''                "objetivo_oficial": getattr(C, "ptb", "") or "",   # modelo v2
                "mom_5": L.get("mom_5", "") if L else "", "mom_15": L.get("mom_15", "") if L else "",
                "espera_impulso": getattr(C, "espera_imp", "") or ""}   # impulso v1'''),
    # 6) la página sabe si la ventana está esperando por impulso
    ('''"pm": self.pm_actual(C.slug, now)}''',
     '''"pm": self.pm_actual(C.slug, now), "impulso": bool(getattr(C, "imp_ahora", False) and not C.lock)}   # impulso v1'''),
]

PAGINA = [
    ("lock, pm: v.pm };", "lock, pm: v.pm, imp: v.impulso };   // impulso v1"),
    ("cb.textContent = lock ? (lock.side === 'UP' ? '↑ ARRIBA' : '↓ ABAJO') : 'ESPERA';",
     "cb.textContent = lock ? (lock.side === 'UP' ? '↑ ARRIBA' : '↓ ABAJO') : (C && C.imp ? 'ESPERA · IMPULSO' : 'ESPERA');   // impulso v1"),
    ("q('.lk').textContent = lock ? 'Bloqueada' : 'Revisando';",
     "q('.lk').textContent = lock ? 'Bloqueada' : (C && C.imp ? 'Impulso fuerte: espera a que se calme' : 'Revisando');   // impulso v1"),
]


def parchear(ruta, cambios, sello):
    txt = open(ruta, encoding="utf-8").read()
    if MARCA in txt:
        print("ya tenía", MARCA, ruta)
        return
    for viejo, nuevo in cambios:
        if txt.count(viejo) != 1:
            raise SystemExit(f"no encontré una sola vez en {ruta}: {viejo[:70]!r}")
        txt = txt.replace(viejo, nuevo)
    shutil.copy2(ruta, f"{ruta}.bak-impulso-{sello}")
    open(ruta, "w", encoding="utf-8").write(txt)
    print("parcheado", ruta)


def main():
    base = sys.argv[1]
    sello = datetime.now().strftime("%Y%m%d-%H%M%S")
    parchear(f"{base}/sombra.py", SOMBRA, sello)
    parchear(f"{base}/aidesing.html", PAGINA, sello)


if __name__ == "__main__":
    main()
