#!/usr/bin/env python3
"""grafico-tv v3 — ajustes pedidos sobre la v2:
  - el ticker se cambia en el título del gráfico (donde decía "Velas de SPY" ahora dice solo "SPY ▾")
  - "Cuadrículas ▾": cada "Nueva cuadrícula" abre una ventana nueva; las cuadrículas se guardan (nombre, ticker y
    temporalidad de cada gráfico) en este navegador y se pueden volver a abrir o borrar
  - las velas se pueden arrastrar hacia la izquierda dejando espacio vacío a la derecha, como en TradingView
Uso: python3 parche_grafico_tv3.py [ruta index.html]   (idempotente)
"""
import sys
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "grafico-tv v3"

GRID_VIEJO_INI = "if (GRID) { // grafico-tv v2: ventana con 4 gráficos; cada uno es la misma página en modo \"solo gráfico\" (sin voz)"
GRID_NUEVO = r"""// grafico-tv v3: cuadrículas guardadas en este navegador { id: { n: nombre, tks: [4], tfs: [4], at } }
function grids() { try { return JSON.parse(localStorage.getItem('no-grids') || '{}'); } catch (e) { return {}; } }
function guardarGrids(G) { try { localStorage.setItem('no-grids', JSON.stringify(G)); } catch (e) {} }
function abrirGrid(id) { window.open(location.pathname + '?cuadricula=' + encodeURIComponent(id), 'cp-' + id, 'width=1600,height=900'); }
function nuevaGrid() { const G = grids(), id = 'c' + Date.now().toString(36); G[id] = { n: 'Cuadrícula ' + (Object.keys(G).length + 1), tks: ['SPY', 'QQQ', 'IWM', 'NVDA'], tfs: [1, 1, 1, 1], at: Date.now() }; guardarGrids(G); abrirGrid(id); }
if (GRID) { // ventana con 4 gráficos; cada uno es la misma página en modo "solo gráfico" (sin voz)
  const id = QS.get('cuadricula'), G = grids();
  if (!G[id]) { G[id] = { n: 'Cuadrícula ' + (Object.keys(G).length + 1), tks: ['SPY', 'QQQ', 'IWM', 'NVDA'], tfs: [1, 1, 1, 1], at: Date.now() }; guardarGrids(G); }
  const C = G[id]; document.title = C.n + ' · CallPut';
  const st = document.createElement('style');
  st.textContent = 'html,body{height:100%;margin:0;overflow:hidden;background:#061210;color:#e8f5ef;font:13px system-ui,sans-serif}.gbar{display:flex;gap:8px;align-items:center;height:34px;padding:0 8px}.gbar input{background:#0b1c18;border:1px solid #1d3a33;border-radius:6px;color:#e8f5ef;padding:4px 8px;font:700 13px system-ui;min-width:200px}.gbar button{background:#0a1a16;border:1px solid #1d3a33;border-radius:6px;color:#e8f5ef;padding:4px 10px;cursor:pointer}.gbar span{color:#86a89c;font-size:12px}.grid4{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:4px;height:calc(100vh - 34px);padding:0 4px 4px;box-sizing:border-box}.grid4 iframe{width:100%;height:100%;border:1px solid #1d3a33;border-radius:8px;background:#061210}';
  document.head.append(st);
  const bar = document.createElement('div'); bar.className = 'gbar';
  const nom = document.createElement('input'); nom.value = C.n; nom.title = 'Nombre de esta cuadrícula';
  nom.addEventListener('change', () => { const G2 = grids(); if (G2[id]) { G2[id].n = nom.value.trim() || G2[id].n; guardarGrids(G2); document.title = G2[id].n + ' · CallPut'; } });
  const nb = document.createElement('button'); nb.textContent = '+ Nueva cuadrícula'; nb.addEventListener('click', nuevaGrid);
  const tx = document.createElement('span'); tx.textContent = 'Se guarda sola en este navegador (tickers y temporalidades).';
  bar.append(nom, nb, tx);
  const g = document.createElement('div'); g.className = 'grid4';
  [0, 1, 2, 3].forEach((i) => { const f = document.createElement('iframe'); f.src = '?solo=1&grid=' + encodeURIComponent(id) + '&slot=' + i + '&tk=' + encodeURIComponent(C.tks[i] || 'SPY') + '&tf=' + ((C.tfs || [])[i] || 1); f.title = 'Gráfico ' + (i + 1); g.append(f); });
  document.body.replaceChildren(bar, g);
}
function gridSet(campo, v) { if (!SOLO) return; const id = QS.get('grid'), i = +(QS.get('slot') || 0), G = grids(); if (!G[id]) return; (G[id][campo] = G[id][campo] || [])[i] = v; guardarGrids(G); }
if (false) { // (cuadrícula v2 reemplazada)"""

CAMBIOS = [
    ("GRID = QS.get('cuadricula') === '1',", "GRID = !!QS.get('cuadricula'),"),
    # título = selector de ticker
    ('<div class="chead"><h2 id="chtitle">Velas de SPY</h2>',
     '<div class="chead"><h2 id="chtitle"><span class="sym" id="symw"><button id="symb" aria-haspopup="true" title="Cambiar de ticker">SPY ▾</button>'
     '<div class="symm" id="symm" hidden><input id="symq" placeholder="Buscar ticker" autocomplete="off"><div id="syml" style="display:grid;gap:3px"></div></div></span></h2>'),
    ('<div class="fig" id="fig"><div class="sym" id="symw"><button id="symb" aria-haspopup="true">SPY ▾</button><div class="symm" id="symm" hidden><input id="symq" placeholder="Buscar ticker" autocomplete="off"><div id="syml" style="display:grid;gap:3px"></div></div></div><svg id="svg"',
     '<div class="fig" id="fig"><svg id="svg"'),
    (".sym{position:absolute;top:6px;right:68px;z-index:20}.sym>button{min-height:28px;padding:2px 10px;font:700 13px var(--display);background:rgb(6 18 16/.85)}",
     ".sym{position:relative;display:inline-block;z-index:25}.sym>button{min-height:32px;padding:2px 12px;font:800 18px var(--display);background:transparent;border-color:transparent;color:var(--ink)}.sym>button:hover{border-color:var(--line);background:#0a1a16}"),
    (".symm{position:absolute;right:0;top:110%;", ".symm{position:absolute;left:0;top:110%;"),
    ("$('chtitle').textContent = 'Velas de ' + tk;", "$('symb').textContent = tk + ' ▾';"),
    # cuadrículas guardadas
    (GRID_VIEJO_INI, GRID_NUEVO),
    ('<button id="gridb" title="Abre 4 gráficos en una ventana aparte (se puede llevar a otra pantalla)">Cuadrícula 4</button>',
     '<span class="indw" id="gridw"><button id="gridb" title="Ventanas con 4 gráficos (se pueden llevar a otra pantalla)">Cuadrículas ▾</button><div class="indm" id="gridm" hidden></div></span>'),
    ("$('gridb').addEventListener('click', () => window.open(location.pathname + '?cuadricula=1', 'cp-cuadricula', 'width=1600,height=900'));",
     "function pintarGrids() { const m = $('gridm'), G = grids(); m.replaceChildren();\n"
     "  const nb = el('button', null, '+ Nueva cuadrícula'); nb.addEventListener('click', () => { m.hidden = true; nuevaGrid(); }); m.append(nb);\n"
     "  const ids = Object.keys(G).sort((a, b) => (G[b].at || 0) - (G[a].at || 0)); m.append(el('div', 'sec', ids.length ? 'MIS CUADRÍCULAS' : 'Todavía no hay cuadrículas guardadas'));\n"
     "  for (const id of ids) { const r = el('div'); r.style.cssText = 'display:flex;gap:4px;align-items:center';\n"
     "    const ab = el('button', null, G[id].n + ' · ' + (G[id].tks || []).join(' ')); ab.style.flex = '1'; ab.style.textAlign = 'left'; ab.addEventListener('click', () => { m.hidden = true; abrirGrid(id); });\n"
     "    const bo = el('button', null, '✕'); bo.title = 'Borrar'; bo.addEventListener('click', (e) => { e.stopPropagation(); if (confirm('¿Borrar ' + G[id].n + '?')) { const G2 = grids(); delete G2[id]; guardarGrids(G2); pintarGrids(); } });\n"
     "    r.append(ab, bo); m.append(r); } }\n"
     "$('gridb').addEventListener('click', (e) => { e.stopPropagation(); const m = $('gridm'); m.hidden = !m.hidden; if (!m.hidden) pintarGrids(); });"),
    ("document.addEventListener('click', (e) => { if (!e.target.closest('.indw')) $('indm').hidden = true;",
     "document.addEventListener('click', (e) => { if (!e.target.closest('.indw')) { $('indm').hidden = true; $('gridm').hidden = true; }"),
    (".indm[hidden],.symm[hidden]{display:none!important}", ".indm[hidden],.symm[hidden],#gridm[hidden]{display:none!important}\n#gridm{min-width:280px}"),
    # cada gráfico de la cuadrícula recuerda su ticker y temporalidad
    ("if (SOLO) { S.voice = false; const t = (QS.get('tk') || '').toUpperCase(); if (TKS.includes(t)) S.tk = t; }",
     "if (SOLO) { S.voice = false; const t = (QS.get('tk') || '').toUpperCase(); if (TKS.includes(t)) S.tk = t; const tf = +QS.get('tf'); if ([1, 3, 5, 15, 60, 240, 1440].includes(tf)) S.tf = tf; }"),
    ("  S.tk = tk; try { if (SOLO) localStorage.setItem('no-grid-' + (QS.get('slot') || '0'), tk); else localStorage.setItem('no-tk', tk); } catch (e) {}",
     "  S.tk = tk; try { if (SOLO) gridSet('tks', tk); else localStorage.setItem('no-tk', tk); } catch (e) {}"),
    ("$('tfs').addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; S.tf = +b.dataset.tf;",
     "if (SOLO) document.querySelectorAll('#tfs button').forEach((x) => x.setAttribute('aria-pressed', String(+x.dataset.tf === S.tf)));\n"
     "$('tfs').addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; S.tf = +b.dataset.tf; gridSet('tfs', S.tf);"),
    # espacio vacío a la derecha al arrastrar hacia la izquierda (como TradingView)
    ("S.view.off = Math.max(0, Math.min(all.length - n, Math.round(S.view.off || 0)));",
     "S.view.off = Math.max(-Math.floor(n * 0.8), Math.min(all.length - n, Math.round(S.view.off || 0)));"),
    ("  const fin = all.length - S.view.off, bars = all.slice(Math.max(0, fin - n), fin)",
     "  const vac = Math.max(0, -S.view.off), fin = all.length - Math.max(0, S.view.off), bars = all.slice(Math.max(0, fin - (n - vac)), fin)"),
    ("for (let t = lb.t + ms; t <= fin && extra.length < lim; t += ms) extra.push(t); }",
     "for (let t = lb.t + ms; t <= fin && extra.length < lim; t += ms) extra.push(t); }\n"
     "  for (let k = extra.length; k < vac; k++) extra.push(lb.t + ms * (k + 1)); // espacio vacío a la derecha"),
    ("    else { S.view.off = Math.max(0, D.off + Math.round((e.clientX - D.x) / Math.max(2, S.chart.step)));",
     "    else { S.view.off = Math.max(-Math.floor((S.view.n || S.view.vis || 30) * 0.8), D.off + Math.round((e.clientX - D.x) / Math.max(2, S.chart.step)));"),
    ("(S.view.off ? ' · −' + S.view.off : '')", "(S.view.off > 0 ? ' · −' + S.view.off : S.view.off < 0 ? ' · espacio ' + (-S.view.off) : '')"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: grafico-tv v3 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:90]!r}")
            return 1
        t = t.replace(ref, nuevo)
    t = t.replace("// grafico-tv v3: cuadrículas guardadas", "// " + MARCA + ": cuadrículas guardadas", 1)
    RUTA.write_text(t, encoding="utf-8")
    print("grafico-tv v3 aplicado en", RUTA)
    return 0


if __name__ == "__main__":
    sys.exit(main())
