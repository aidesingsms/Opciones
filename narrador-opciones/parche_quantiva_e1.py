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
    noticias: 'Sin noticias en las últimas 24 h.', agenda: 'Sin eventos esta semana.' };   // agenda: solo impacto alto y medio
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
  // agenda en español: reglas fijas para los eventos más comunes (sin IA, costo $0); lo desconocido queda igual
  const PERSONA = /(?:Chair(?:person)?|Vice Chair(?: for Supervision)?|Governor|President)\s+([A-Z][a-z]+(?:\s+[A-Z]\.)?\s+[A-Z][a-z]+)/;
  const PALABRAS = [[/Core CPI/g, 'IPC subyacente'], [/Cleveland Fed CPI/g, 'IPC Fed Cleveland'], [/\bCPI\b/g, 'IPC'], [/Core PCE/g, 'PCE subyacente'], [/\bPPI\b/g, 'IPP'],
    [/Non-Farm Payrolls/g, 'Nóminas no agrícolas'], [/Unemployment Rate/g, 'Tasa de desempleo'], [/Initial Jobless Clm/g, 'Solicitudes iniciales de desempleo'],
    [/ADP National Employment/g, 'Empleo ADP'], [/ADP Weekly NER Pulse/g, 'ADP semanal (empleo)'], [/EIA Wkly Crude Stk/g, 'Inventarios de crudo EIA'],
    [/Retail Sales/g, 'Ventas minoristas'], [/Ex-Autos/g, 'sin autos'], [/ISM Manufacturing PMI/g, 'PMI manufacturero ISM'], [/ISM N-Mfg PMI/g, 'PMI de servicios ISM'],
    [/JOLTS Job Openings/g, 'Vacantes JOLTS'], [/\bGDP\b/g, 'PIB'], [/Consumer Confidence/g, 'Confianza del consumidor'], [/U Mich Sentiment/g, 'Sentimiento U. Michigan'],
    [/Existing Home Sales/g, 'Venta de viviendas usadas'], [/New Home Sales/g, 'Venta de viviendas nuevas'], [/Durable Goods/g, 'Bienes duraderos'],
    [/Final Demand/g, 'demanda final'], [/ex ?Food\/Energy\/Tr/g, 'sin alimentos/energía/comercio'], [/ex ?Food\/Energy/g, 'sin alimentos/energía'], [/Philly Fed/g, 'Fed Filadelfia'], [/Average Earnings/g, 'Salario promedio'], [/Price Index/g, 'índice de precios'], [/\bPrelim\b/g, 'preliminar'],
    [/\bF(?:i)?nal\b/g, 'final'], [/\bMM\b/g, 'm/m'], [/\bYY\b/g, 'a/a']];
  function traducirEvento(n) {
    const t = String(n || '');
    if (/FOMC/.test(t) && /starts/i.test(t)) return 'Fed (FOMC): empieza la reunión de tasas';
    if (/FOMC/.test(t) && /(announces|Decision)/i.test(t)) return 'Fed (FOMC): decisión de tasas';
    if (/^(\(.*?\)\s*)?(U\.?S\.? )?Federal Reserve/.test(t)) {
      const p = (t.match(PERSONA) || [])[1];
      if (/news conference/i.test(t)) return 'Fed: conferencia de prensa' + (p ? ' de ' + p : ' del presidente');
      if (p && /testifies/i.test(t)) return 'Fed: ' + p + ' testifica ante el Congreso';
      if (p) return 'Fed: habla ' + p;
      return t;
    }
    return PALABRAS.reduce((x, [re, es]) => x.replace(re, es), t);
  }
  const soloImportantes = (ev) => (ev || []).filter((e) => /^(alto|medio)$/i.test(e.impacto || ''));   // agenda: sin impacto bajo
  // Modos: vistas listas que encienden solo sus indicadores (el resto queda apagado)
  const MODOS = { facil: { bb: 1, vwap: 1, vol: 1 }, flujo: { vol: 1, vp: 1, vwap: 1 }, niveles: { vp: 1, vwap: 1, ob: 1 } };
  const aplicarModo = (nombre, ind) => Object.fromEntries(Object.keys(ind).map((k) => [k, !!(MODOS[nombre] || {})[k]]));
  function modoActual(ind) {
    for (const k of Object.keys(MODOS)) { const m = aplicarModo(k, ind); if (Object.keys(ind).every((x) => !!ind[x] === m[x])) return k; }
    return 'personal';
  }
  // Medir distancia entre dos precios
  const MED = { p1: null, p2: null, alBorrar: null };
  function medir(p1, p2, atr5) { const dif = p2 - p1; return { dif, pct: dif / p1 * 100, atr: atr5 ? dif / atr5 : null }; }
  function medirReset() { MED.p1 = null; MED.p2 = null; if (MED.alBorrar) MED.alBorrar(); }
  return { historialAgregar, agruparAgenda, textoVacio, diaET, soloImportantes, traducirEvento, MODOS, aplicarModo, modoActual, MED, medir, medirReset };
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
      const it = (n) => fila(n.ts ? hora(Date.parse(n.ts)) : '', null, n.titulo, /CALL|alc|bull|posit/i.test(n.sesgo || '') ? 'u' : /PUT|baj|bear|negat/i.test(n.sesgo || '') ? 'd' : null);
      const out = [];
      if (st.not.tk_l.length) { out.push(el('div', 'qdia', st.not.tk.toUpperCase())); out.push(lista(st.not.tk_l.map(it), '')); }
      if (st.not.mer.length) { out.push(el('div', 'qdia', 'MERCADO')); out.push(lista(st.not.mer.map(it), '')); }
      pan.replaceChildren(...(out.length ? out : [lista([], QE1.textoVacio('noticias'))])); return;
    }
    const hoy = QE1.diaET(Date.now()), g = QE1.agruparAgenda(QE1.soloImportantes(st.ag.ev), hoy), out = [];
    const nomDia = (d) => d === hoy ? 'HOY' : new Intl.DateTimeFormat('es', { weekday: 'long', day: 'numeric', month: 'short', timeZone: 'UTC' }).format(new Date(d + 'T12:00:00Z')).toUpperCase();
    for (const d of g) {
      out.push(el('div', 'qdia', nomDia(d.dia)));
      out.push(lista(d.eventos.map((e) => fila(hora(e.t), QE1.traducirEvento(e.nombre), [e.previo != null && e.previo !== '' ? 'previo ' + e.previo : '', e.pronostico ? 'pronóstico ' + e.pronostico : '', e.real ? 'real ' + e.real : ''].filter(Boolean).join(' · '), /alto/i.test(e.impacto || '') ? 'alto' : null)), ''));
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
if (typeof document !== 'undefined') (() => {   // Modos, Medir y miedo y codicia
  const NOM = { facil: ['Fácil', 'Velas, Bollinger, VWAP y volumen'], flujo: ['Flujo', 'Delta, operaciones grandes, ráfagas y footprint'],
    niveles: ['Niveles', 'Perfil de volumen, VWAP, order blocks, HVN y POC sin visitar'], personal: ['Personal', 'Lo que elegiste en Indicadores'] };
  const css = document.createElement('style');
  css.textContent = '#modm button{display:grid;text-align:left;min-height:0;padding:5px 8px;gap:1px}#modm button small{color:var(--muted);font-size:11px}'
    + '#modm button[aria-pressed=true]{border-color:var(--accent)}#medb[aria-pressed=true]{border-color:var(--gold);color:var(--gold)}'
    + '#qmed{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}#qfg{margin-left:auto;font-size:12px;color:var(--muted)}#qfg b{color:var(--ink)}';
  document.head.append(css);
  // menú Modos
  const w = el('span', 'indw'), b = el('button'), m = el('div', 'indm'); m.id = 'modm'; m.hidden = true; b.setAttribute('aria-expanded', 'false'); w.append(b, m);
  $('indb').parentNode.before(w);
  const etiqueta = () => { b.textContent = 'Modo: ' + NOM[QE1.modoActual(IND)][0] + ' ▾'; };
  function pintarModos() {
    const act = QE1.modoActual(IND); m.replaceChildren();
    for (const k of Object.keys(QE1.MODOS)) {
      const o = el('button'); o.setAttribute('aria-pressed', String(k === act)); o.append(el('b', null, NOM[k][0]), el('small', null, NOM[k][1]));
      o.addEventListener('click', () => { Object.assign(IND, QE1.aplicarModo(k, IND)); guardarInd(); m.hidden = true; b.setAttribute('aria-expanded', 'false'); etiqueta(); render(); });
      m.append(o);
    }
    if (act === 'personal') m.append(el('div', 'note', NOM.personal[1] + '.'));
  }
  b.addEventListener('click', (e) => { e.stopPropagation(); m.hidden = !m.hidden; b.setAttribute('aria-expanded', String(!m.hidden)); if (!m.hidden) pintarModos(); });
  document.addEventListener('click', (e) => { if (!w.contains(e.target)) { m.hidden = true; b.setAttribute('aria-expanded', 'false'); } });
  // Medir
  const mb = el('button', null, '📏 Medir'); mb.id = 'medb'; mb.setAttribute('aria-pressed', 'false'); mb.title = 'Toca dos precios en el gráfico'; w.after(mb);
  const NS = 'http://www.w3.org/2000/svg', capa = document.createElementNS(NS, 'svg'); capa.id = 'qmed'; capa.setAttribute('aria-hidden', 'true'); $('fig').append(capa);
  let activo = false, vista = '';
  QE1.MED.alBorrar = () => { capa.replaceChildren(); };
  const atr5 = () => { const B = agg(S.bars, 5); const a = atrArr(B); return a.length ? a[a.length - 1] : null; };
  function dibujar() {
    const C = S.chart; capa.replaceChildren(); if (!C || QE1.MED.p1 == null) return;
    const d3s = d3.select(capa).attr('viewBox', `0 0 ${C.W} ${C.H}`), col = '#f2c14e', y1 = C.y(QE1.MED.p1);
    d3s.append('line').attr('x1', C.x0).attr('x2', C.xa).attr('y1', y1).attr('y2', y1).attr('stroke', col).attr('stroke-dasharray', '2 3');
    if (QE1.MED.p2 == null) return;
    const y2 = C.y(QE1.MED.p2), r = QE1.medir(QE1.MED.p1, QE1.MED.p2, atr5()), sg = r.dif >= 0 ? '+' : '−';
    d3s.append('line').attr('x1', C.x0).attr('x2', C.xa).attr('y1', y2).attr('y2', y2).attr('stroke', col).attr('stroke-dasharray', '2 3');
    const xm = C.xa - 70; d3s.append('line').attr('x1', xm).attr('x2', xm).attr('y1', y1).attr('y2', y2).attr('stroke', col).attr('stroke-width', 2);
    const txt = sg + '$' + f2(Math.abs(r.dif)) + ' · ' + sg + Math.abs(r.pct).toFixed(2) + ' %' + (r.atr != null ? ' · ' + Math.abs(r.atr).toFixed(1) + ' ATR 5m' : '');
    d3s.append('text').attr('x', xm - 6).attr('y', (y1 + y2) / 2 + 4).attr('text-anchor', 'end').attr('font-size', 12).attr('font-weight', 700).attr('font-family', 'var(--display)').attr('fill', col).text(txt);
  }
  const apagar = () => { activo = false; mb.setAttribute('aria-pressed', 'false'); };
  mb.addEventListener('click', () => { if (activo) { apagar(); QE1.medirReset(); return; } QE1.medirReset(); activo = true; mb.setAttribute('aria-pressed', 'true'); });
  $('fig').addEventListener('click', (e) => {
    const C = S.chart; if (!activo || !C) return;
    const r = $('fig').getBoundingClientRect(), py = (e.clientY - r.top) * (C.H / r.height); if (py < C.top || py > C.bot) return;
    const p = C.y.invert(py);
    if (QE1.MED.p1 == null || QE1.MED.p2 != null) { QE1.MED.p1 = p; QE1.MED.p2 = null; } else { QE1.MED.p2 = p; apagar(); }
    dibujar();
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && (activo || QE1.MED.p1 != null)) { apagar(); QE1.medirReset(); } });
  // miedo y codicia (índice de Webull: solo en el panel)
  const fg = el('span'); fg.id = 'qfg'; fg.hidden = true; $('vivost').after(fg);
  const GRADO = { 'extreme fear': 'miedo extremo', fear: 'miedo', neutral: 'neutral', greed: 'codicia', 'extreme greed': 'codicia extrema' };
  function miedo() {
    const s = S.ctx && S.ctx.sentimiento; if (window.ACADEMIA || !s || s.indice == null) { fg.hidden = true; return; }
    fg.hidden = false; fg.replaceChildren('Miedo y codicia ', el('b', null, String(Math.round(+s.indice))), ' · ' + (GRADO[String(s.grado || '').toLowerCase()] || String(s.grado || '').toLowerCase()));
  }
  setInterval(() => {
    const v = S.tk + '|' + S.tf; if (v !== vista) { if (vista) { apagar(); QE1.medirReset(); } vista = v; }
    if (QE1.MED.p1 != null) dibujar();
    etiqueta(); miedo();
  }, 700);
  etiqueta(); miedo();
})();
""" + FIN + "\n"


def main():
    t = RUTA.read_text(encoding="utf-8")
    if INI in t:   # se reemplaza la versión anterior en el mismo lugar (el bloque e2 va después y usa QE1)
        a, b = t.index(INI), t.index(FIN)
        nuevo = t[:a] + JS + t[t.index("\n", b) + 1:]
    else:
        if t.count(ANCLA) != 1:
            sys.exit(f"ABORTO: el texto de referencia aparece {t.count(ANCLA)} veces")
        nuevo = t.replace(ANCLA, JS + ANCLA)
    if nuevo == t:
        print("sin cambios (quantiva-e1 al día)")
        return
    shutil.copy2(RUTA, RUTA.with_name(RUTA.name + ".bak-quantiva1-" + time.strftime("%Y%m%d-%H%M%S")))
    RUTA.write_text(nuevo, encoding="utf-8")
    print("quantiva-e1 aplicado al Narrador")

if __name__ == "__main__":
    main()
