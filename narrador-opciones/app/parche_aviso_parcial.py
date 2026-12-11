#!/usr/bin/env python3
"""aviso-parcial v1 — tarjetas del motor (Narrador y CallPut Academy): cuando el gatillo TOCA LA PARCIAL la tarjeta deja de
estar en verde/rojo "activado" y pasa a ámbar "PARCIAL TOCADA · TÚ DECIDES", con cuánto ha devuelto del recorrido y el recordatorio
de que la prima de la opción pierde valor con el tiempo. Solo visual: la regla del motor no cambia.
Uso: python3 parche_aviso_parcial.py [index.html] (idempotente; respalda antes de escribir)
"""
import shutil, sys, time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "aviso-parcial v1"
CAMBIOS = [
    (".mlado.ret{border-color:var(--warn)}\n",
     ".mlado.ret{border-color:var(--warn)}\n"
     "/* aviso-parcial v1 */ .mlado.parc{background:rgb(255 191 71/.13)!important;border-color:var(--warn)!important;box-shadow:0 0 18px rgb(255 191 71/.22)!important}"
     ".mest.parc{color:var(--warn)}.mparc{border:1px dashed var(--warn);border-radius:8px;padding:6px 8px;font-size:12.5px;line-height:1.35;color:var(--text,#e6edf7)}"
     ".mparc b{color:var(--warn)}.mparc.dev{border-style:solid;background:rgb(255 95 126/.10)}.mparc.dev b{color:var(--down)}.mact button.parc{color:var(--warn)!important;border-color:var(--warn)!important}\n"),
    ("const MEST = { ACTIVADO: 'ACTIVADO', PARCIAL: 'PARCIAL HECHA',", "const MEST = { ACTIVADO: 'ACTIVADO', PARCIAL: 'PARCIAL ✓',"),
    ("    const x = ladoMotor(tk, side), cls = side === 'CALL' ? 'call' : 'put', c = el('div', 'mlado ' + cls + (x && x.act ? ' on' : x && x.ret ? ' ret' : ''));\n"
     "    const est = x && x.t ? x.t.state : 'VIGILANDO', lt = el('div', 'lt'); lt.append(el('b', null, side), el('span', 'mest' + (x && x.act ? ' on' : x && x.ret ? ' ret' : ''), ",
     "    const x = ladoMotor(tk, side), cls = side === 'CALL' ? 'call' : 'put', pz = !!(x && x.act && x.t && x.t.state === 'PARCIAL'), c = el('div', 'mlado ' + cls + (x && x.act ? ' on' : x && x.ret ? ' ret' : '') + (pz ? ' parc' : ''));\n"
     "    const est = x && x.t ? x.t.state : 'VIGILANDO', lt = el('div', 'lt'); lt.append(el('b', null, side), el('span', 'mest' + (pz ? ' parc' : x && x.act ? ' on' : x && x.ret ? ' ret' : ''), "),
    ("    c.append(el('div', 'mpor', por.join(' · '))); lados.append(c);\n",
     "    if (pz) c.append(avisoParcial(x, side, px)); // aviso-parcial v1\n"
     "    c.append(el('div', 'mpor', por.join(' · '))); lados.append(c);\n"),
    ("const MEST = {",
     "function avisoParcial(x, side, px) { // aviso-parcial v1: la decisión de tomar ganancia es del trader\n"
     "  const P = x.P, t = x.t, d = side === 'CALL' ? 1 : -1, ent = t.fill != null ? t.fill : P.entry, best = t.best;\n"
     "  const rec = best != null ? d * (best - ent) : null, dev = rec > 0 && px != null ? Math.max(0, d * (best - px)) / rec : null, malo = dev != null && dev >= 0.5;\n"
     "  const box = el('div', 'mparc' + (malo ? ' dev' : ''));\n"
     "  box.append(el('b', null, '✓ Tocó la parcial ' + f2(P.partial) + (best != null ? ' (mejor ' + f2(best) + ')' : '') + '. '),\n"
     "    document.createTextNode((dev != null ? 'Ya devolvió ' + Math.round(dev * 100) + '% del recorrido. ' : '') +\n"
     "      'El motor sigue hacia el final ' + f2(P.final) + ' con stop en la entrada ' + f2(t.stopNow != null ? t.stopNow : ent) + '. ' +\n"
     "      'Con 1 contrato tú decides: tomar la ganancia aquí o seguir. Ojo: la prima pierde valor con el tiempo (theta), volver a la entrada ya es pérdida en la opción.'));\n"
     "  return box;\n}\n"
     "const MEST = {"),
    ("b = el('button', sd === 'CALL' ? 'call' : 'put', t2 + ' ' + sd + (st === 'PARCIAL' ? ' ✓' : ''));",
     "b = el('button', (sd === 'CALL' ? 'call' : 'put') + (st === 'PARCIAL' ? ' parc' : ''), t2 + ' ' + sd + (st === 'PARCIAL' ? ' ✓ parcial' : ''));"),
    ("'marcó la parcial del ' + side :", "'tocó la parcial del ' + side + ' en ' + f2(x.P.partial) + ': tú decides si tomas la ganancia o sigues' :"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: aviso-parcial v1 ya está aplicado"); return 0
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:90]!r}"); return 1
        t = t.replace(ref, nuevo)
    resp = RUTA.with_name(RUTA.name + ".bak-avisoparcial-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp); RUTA.write_text(t, encoding="utf-8")
    print("aviso-parcial v1 aplicado · respaldo:", resp.name); return 0


if __name__ == "__main__":
    sys.exit(main())
