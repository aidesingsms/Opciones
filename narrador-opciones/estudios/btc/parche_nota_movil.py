"""nota-movil v1 (12-dic-2026): en el celular, la tabla de operaciones del panel del bot muestra debajo de cada fila
el estado (No operó / Sin llenar / Ganada...) y el motivo, que antes quedaban fuera de la pantalla a la derecha.
Se corre en el servidor narrador: python3 parche_nota_movil.py /opt/polymarket/bot.html  (hace respaldo con fecha)."""
import shutil
import sys
from datetime import datetime

MARCA = "nota-movil v1"
CAMBIOS = [
    (".tw{overflow-x:auto}",
     ".tw{overflow-x:auto}\n.sub{display:none}.sub td{text-align:left;padding-top:0;color:var(--mut);font-size:12px;white-space:normal}\n"
     "@media(max-width:700px){th.ncol,td.nota{display:none}.sub{display:table-row}}   /* nota-movil v1 */"),
    ('<th class="l">Nota</th>', '<th class="l ncol">Nota</th>'),
    ('<td class="nota">${esc(r.nota)}</td></tr>`; }).join',
     '<td class="nota">${esc(r.nota)}</td></tr>\n      <tr class="sub"><td colspan="9"><span class="chip ${res[0]}">${res[1]}</span> ${esc(r.nota)}</td></tr>`; }).join'),
]


# v2: en el celular la tabla cabe en la pantalla (sin Ventana, Contratos, Costo ni Resultado: el estado va en la línea de abajo)
CAMBIOS_V2 = [
    ("@media(max-width:700px){th.ncol,td.nota{display:none}.sub{display:table-row}}   /* nota-movil v1 */",
     "@media(max-width:700px){th.ncol,td.nota{display:none}.sub{display:table-row}"
     ".opst tr:not(.sub)>:is(:nth-child(2),:nth-child(6),:nth-child(7),:nth-child(8)){display:none}}   /* nota-movil v1 · v2 */"),
    ('<table><thead><tr><th class="l">Hora ET</th>', '<table class="opst"><thead><tr><th class="l">Hora ET</th>'),
]
PASOS = [(MARCA, CAMBIOS), ("nota-movil v1 · v2", CAMBIOS_V2)]


def main():
    ruta = sys.argv[1]
    txt = open(ruta, encoding="utf-8").read()
    nuevo_txt = txt
    for marca, cambios in PASOS:
        if marca in nuevo_txt:
            print("ya tenía", marca)
            continue
        for viejo, nuevo in cambios:
            if nuevo_txt.count(viejo) != 1:
                raise SystemExit(f"no encontré una sola vez: {viejo[:60]!r}")
            nuevo_txt = nuevo_txt.replace(viejo, nuevo)
    if nuevo_txt == txt:
        return
    shutil.copy2(ruta, f"{ruta}.bak-notamovil-{datetime.now():%Y%m%d-%H%M%S}")
    open(ruta, "w", encoding="utf-8").write(nuevo_txt)
    print("parcheado", ruta)


if __name__ == "__main__":
    main()
