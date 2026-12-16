#!/usr/bin/env python3
"""quantiva-e1 v1 — etapa 1 del Narrador estilo Quantiva (panel y CallPut Academy):
pestañas Te cuento / Avisos / Noticias / Agenda debajo del gráfico (más Modos, Medir y miedo y codicia en la Task 4).
Solo lee: api/noticias y api/agenda (narrador-opciones en el panel; comunidad filtra en Academy).
Uso: python3 parche_quantiva_e1.py [ruta index.html]
Idempotente: si el bloque ya está, lo reemplaza por esta versión (respaldo con fecha antes de escribir).
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
INI = "// ---------- quantiva-e1 v1"
FIN = "// ---------- fin quantiva-e1"
ANCLA = "}\nif (window.ACADEMIA) document.querySelectorAll('.lvtf')"   # cierre del bloque if (!GRID) { ... }

JS = INI + r""": pestañas, historial de narración, noticias y agenda ----------
const QE1 = (() => {
  const VACIO = { tecuento: 'Todavía no he dicho nada hoy.', avisos: 'Sin avisos hoy todavía.',
    noticias: 'Sin noticias en las últimas 24 h.', agenda: 'Sin eventos esta semana.' };
  const diaET = (ms) => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(new Date(ms));
  function historialAgregar(H, item, max = 60) {
    return [item, ...H.filter((x) => x.key !== item.key)].slice(0, max);
  }
  function agruparAgenda(eventos, hoyET) {
    const dias = new Map();
    for (const e of [...(eventos || [])].sort((a, b) => a.t - b.t)) {
      const d = diaET(e.t); if (d < hoyET) continue;
      if (!dias.has(d)) dias.set(d, []); dias.get(d).push(e);
    }
    return [...dias.keys()].sort().map((dia) => ({ dia, eventos: dias.get(dia) }));
  }
  const textoVacio = (p) => VACIO[p] || '';
  return { historialAgregar, agruparAgenda, textoVacio, diaET };
})();
if (typeof document !== 'undefined') (() => {
  const PEST = [['tecuento', 'Te cuento'], ['avisos', 'Avisos'], ['noticias', 'Noticias'], ['agenda', 'Agenda']];
  const st = { tab: 'tecuento', hist: [], not: { tk: null, at: 0, tk_l: [], mer: [] }, ag: { at: 0, ev: [] } };
  try { const t = localStorage.getItem('no-qtab'); if (PEST.some(([k]) => k === t)) st.tab = t; } catch (e) {}
  const css = document.createElement('style');
  css.textContent = '#qtabs{order:2}#chartc{order:2}#qtabs .qhead{display:flex;gap:4px;flex-wrap:wrap;margin-bottom:8px}#qtabs .qhead button{min-height:30px;padding:2px 10px}'
    + '#qtabs .qpan{max-height:260px;overflow:auto}#qtabs [hidden]{display:none!important}#qtabs .qpan #evc{border:0;background:none;padding:0}#qtabs .qpan #evc>.nh{display:none}'
    + '#qtabs ul.ql{list-style:none;margin:0;padding:0;display:grid;gap:6px;font-size:13px}'
    + '#qtabs ul.ql li{border-left:2px solid var(--line);padding:2px 8px}#qtabs ul.ql li b{color:var(--accent)}'
    + '#qtabs ul.ql li.u{border-left-color:var(--up)}#qtabs ul.ql li.d{border-left-color:var(--down)}#qtabs ul.ql li.alto{border-left-color:var(--gold)}'
    + '#qtabs .qdia{font-size:11px;letter-spacing:.06em;color:var(--muted);margin:8px 0 2px}#qtabs .qh{color:var(--muted);font-variant-numeric:tabular-nums;margin-right:6px}';
  document.head.append(css);
  const sec = el('section', 'card'); sec.id = 'qtabs'; sec.setAttribute('aria-label', 'Te cuento, avisos, noticias y agenda');
  const head = el('div', 'qhead'), caja = el('div', 'qpan'), pan = el('div'); sec.append(head, caja);
  $('chartc').after(sec);
  const avisos = el('div'); avisos.append($('evc')); caja.append(avisos, pan);   // #feed sigue en la página: draw() lo busca por id
  const btn = {};
  for (const [k, n] of PEST) { const b = el('button', null, n); b.addEventListener('click', () => { st.tab = k; try { localStorage.setItem('no-qtab', k); } catch (e) {} pintar(); cargar(); }); btn[k] = b; head.append(b); }
  const hora = (ms) => etFmt.format(new Date(ms));
  const lista = (items, vacio) => { const ul = el('ul', 'ql'); if (!items.length) ul.append(el('li', 'muted', vacio)); else ul.append(...items); return ul; };
  function fila(h, titulo, texto, clase) { const li = el('li', clase || null); li.append(el('span', 'qh', h)); if (titulo) li.append(el('b', null, titulo + ' ')); if (texto) li.append(el('span', null, texto)); return li; }
  function pintar() {
    for (const [k] of PEST) btn[k].setAttribute('aria-pressed', String(k === st.tab));
    avisos.hidden = st.tab !== 'avisos'; pan.hidden = st.tab === 'avisos';
    if (st.tab === 'avisos') return;
    if (st.tab === 'tecuento') { pan.replaceChildren(lista(st.hist.map((x) => fila(hora(x.at), x.title, x.text)), QE1.textoVacio('tecuento'))); return; }
    if (st.tab === 'noticias') {
      const it = (n) => fila(n.ts ? hora(Date.parse(n.ts)) : '', null, n.titulo, /alc|bull|posit/i.test(n.sesgo || '') ? 'u' : /baj|bear|negat/i.test(n.sesgo || '') ? 'd' : null);
      const out = [];
      if (st.not.tk_l.length) { out.push(el('div', 'qdia', st.not.tk.toUpperCase())); out.push(lista(st.not.tk_l.map(it), '')); }
      if (st.not.mer.length) { out.push(el('div', 'qdia', 'MERCADO')); out.push(lista(st.not.mer.map(it), '')); }
      pan.replaceChildren(...(out.length ? out : [lista([], QE1.textoVacio('noticias'))])); return;
    }
    const hoy = QE1.diaET(Date.now()), g = QE1.agruparAgenda(st.ag.ev, hoy), out = [];
    const nomDia = (d) => d === hoy ? 'HOY' : new Intl.DateTimeFormat('es', { weekday: 'long', day: 'numeric', month: 'short', timeZone: 'UTC' }).format(new Date(d + 'T12:00:00Z')).toUpperCase();
    for (const d of g) {
      out.push(el('div', 'qdia', nomDia(d.dia)));
      out.push(lista(d.eventos.map((e) => fila(hora(e.t), e.nombre, [e.previo != null && e.previo !== '' ? 'previo ' + e.previo : '', e.pronostico ? 'pronóstico ' + e.pronostico : '', e.real ? 'real ' + e.real : ''].filter(Boolean).join(' · '), /alto/i.test(e.impacto || '') ? 'alto' : null)), ''));
    }
    pan.replaceChildren(...(out.length ? out : [lista([], QE1.textoVacio('agenda'))]));
  }
  async function leer(ruta) { try { const r = await fetch(API + ruta, { credentials: 'same-origin', cache: 'no-store' }); return r.ok ? await r.json() : null; } catch (e) { return null; } }
  async function cargar() {
    const ahora = Date.now();
    if (st.tab === 'noticias' && (st.not.tk !== S.tk || ahora - st.not.at > 300000)) {
      const tk = S.tk; st.not.at = ahora; st.not.tk = tk;
      const [a, b] = await Promise.all([leer('noticias?tk=' + encodeURIComponent(tk)), leer('noticias?tk=MERCADO')]);
      if (st.not.tk === tk) { st.not.tk_l = (a && a.noticias) || []; st.not.mer = (b && b.noticias) || []; pintar(); }
    }
    if (st.tab === 'agenda' && ahora - st.ag.at > 300000) { st.ag.at = ahora; const d = await leer('agenda?dias=5'); st.ag.ev = (d && d.eventos) || []; pintar(); }
  }
  const sayViejo = say;
  say = function (title, text, key, prio) {   // quantiva-e1 v1: lo que se muestra también queda en "Te cuento"
    const antes = S.narr && S.narr.key; sayViejo(title, text, key, prio);
    if (S.narr && S.narr.key === key && antes !== key) { st.hist = QE1.historialAgregar(st.hist, { at: Date.now(), title, text, key }); if (st.tab === 'tecuento') pintar(); }
  };
  pintar(); cargar(); setInterval(cargar, 3000);
})();
""" + FIN + "\n"


def main():
    t = RUTA.read_text(encoding="utf-8")
    base = t
    if INI in t:   # se quita la versión anterior y se vuelve a insertar en su lugar
        a, b = t.index(INI), t.index(FIN)
        base = t[:a] + t[t.index("\n", b) + 1:]
    if base.count(ANCLA) != 1:
        sys.exit(f"ABORTO: el texto de referencia aparece {base.count(ANCLA)} veces")
    nuevo = base.replace(ANCLA, JS + ANCLA)
    if nuevo == t:
        print("sin cambios (quantiva-e1 al día)")
        return
    shutil.copy2(RUTA, RUTA.with_name(RUTA.name + ".bak-quantiva1-" + time.strftime("%Y%m%d-%H%M%S")))
    RUTA.write_text(nuevo, encoding="utf-8")
    print("quantiva-e1 aplicado al Narrador")

if __name__ == "__main__":
    main()
