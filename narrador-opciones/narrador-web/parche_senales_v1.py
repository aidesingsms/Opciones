from pathlib import Path
p = Path("aidesing.html"); s = p.read_text()
def rep(a, b, n=1):
    global s
    assert s.count(a) == n, (s.count(a), a[:80])
    s = s.replace(a, b)

# constantes
rep("const HIT = 0.99, LIFE = 9000;",
    "const HIT = 0.99, LIFE = 9000, COBRO = 0.99;   // señales v1: cobro anticipado cuando el bid del lado llega a 99¢")
rep("rowsSeen: null, lockSeen: new Set(), lastTk: 0 };",
    "rowsSeen: null, lockSeen: new Set(), lastTk: 0, cobro: {}, velaLado: null };   // señales v1")

# objetivo oficial (se muestra; la probabilidad la calcula el servidor como antes)
rep("S.cur[W] = { st: v.inicio, fin: v.fin, target: v.objetivo, p: v.p_up, lock, pm: v.pm, imp: v.impulso };   // impulso v1",
    "S.cur[W] = { st: v.inicio, fin: v.fin, target: v.objetivo_oficial || v.objetivo, est: v.objetivo, oficial: !!v.objetivo_oficial, p: v.p_up, lock, pm: v.pm, imp: v.impulso };   // impulso v1 · señales v1: objetivo oficial")

# resultado con cobro
rep("say(res === 'W' ? 'GANADA ' + W + ' MIN' : 'PERDIDA ' + W + ' MIN', 'La ventana de ' + W + ' minutos cerró ' + (res === 'W' ? 'a favor de la llamada.' : 'en contra de la llamada.'), 'res' + W + Date.now());",
    "const cb = S.cobro[W], cbt = cb && Date.now() - cb.at < W * 60000 + 120000 ? ' Cobro anticipado: llamada a ' + Math.round(cb.precio * 100) + '¢, primer bid ' + Math.round(cb.bid * 100) + '¢.' : '';   // señales v1\n"
    "  say(res === 'W' ? 'GANADA ' + W + ' MIN' : 'PERDIDA ' + W + ' MIN', 'La ventana de ' + W + ' minutos cerró ' + (res === 'W' ? 'a favor de la llamada.' : 'en contra de la llamada.') + cbt, 'res' + W + Date.now());")

# tarjeta: etiqueta del objetivo, precio de la llamada y cobro
rep("    q('.tgt').textContent = C ? '$' + f2(C.target) : '—';",
    "    q('.tgt').textContent = C ? '$' + f2(C.target) : '—';\n"
    "    q('.tl').textContent = (W === 5 ? '— objetivo 5m' : '--- objetivo 15m') + (C ? (C.oficial ? ' · oficial' : ' · estimado') : '');   // señales v1")
rep("q('.cl').replaceChildren(el('b', lock ? (lock.side === 'UP' ? 'up' : 'down') : 'muted', lock ? 'Llamada ' + (pSide * 100).toFixed(1) + '%' : 'Llamada —'));",
    "q('.cl').replaceChildren(el('b', lock ? (lock.side === 'UP' ? 'up' : 'down') : 'muted', lock ? 'Llamada ' + (pSide * 100).toFixed(1) + '%' + (lock.precio != null ? ' · a ' + Math.round(lock.precio * 100) + '¢' : '') : 'Llamada —'));   // señales v1: precio de la llamada")
rep("""    const ex = q('.ex'); ex.replaceChildren();
    if (lock && pSide >= HIT) ex.append(el('span', 'hit', (lock.side === 'UP' ? 'Cobro ↑' : 'Cobro ↓') + ' LISTO · ' + Math.round(pSide * 100) + '%'));
    else ex.append(el('span', 'muted', 'Salida'), el('span', null, lock ? (pSide >= 0.95 ? 'En el techo' : 'Al cierre de la vela') : 'Tras la llamada'));
    const pm = (C && C.pm) || {}, up = pm.ask, dn = pm.bid == null ? null : 1 - pm.bid;""",
"""    const pm = (C && C.pm) || {}, up = pm.ask, dn = pm.bid == null ? null : 1 - pm.bid;
    salida(W, C, lock, pSide, pm, q('.ex'));   // señales v1: cobro anticipado, riesgo de giro, llamada invalidada""")

# funciones nuevas: salida(), avisosVivos(), patrones()
rep("// ---------- eventos en cierres de 1 min ----------",
"""// ---------- señales v1: cobro, avisos en vivo y patrones de vela ----------
function salida(W, C, lock, pSide, pm, ex) {
  ex.replaceChildren();
  if (!lock) { ex.append(el('span', 'muted', 'Salida'), el('span', null, 'Tras la llamada')); return; }
  const bid = lock.side === 'UP' ? pm.bid : pm.ask == null ? null : 1 - pm.ask, flecha = lock.side === 'UP' ? '↑' : '↓', k = W + '|' + C.st, lado = lock.side === 'UP' ? 'arriba' : 'abajo';
  if (bid != null && bid >= COBRO - 1e-9) {
    if (!S.cobro[W] || S.cobro[W].st !== C.st) { S.cobro[W] = { st: C.st, precio: lock.precio, bid, at: Date.now() };
      say('COBRO ' + W + ' MIN', 'Cobro de ' + W + ' minutos ' + lado + ': el bid llegó a ' + Math.round(bid * 100) + ' centavos en Polymarket. Vender ahora asegura la ganancia; esperar al cierre paga un dólar.', 'cobro' + k); }
    ex.append(el('span', 'hit', 'Cobro ' + flecha + ' LISTO · bid ' + Math.round(bid * 100) + '¢'));
  } else if (pSide != null && pSide < 0.5) {
    say('LLAMADA INVALIDADA ' + W + ' MIN', 'El precio cruzó el objetivo en contra de la llamada de ' + W + ' minutos. Revisa el bid antes de decidir.', 'inval' + k);
    ex.append(el('span', 'down', 'Llamada invalidada · revisa el bid'));
  } else if (pSide != null && pSide < 0.7) {
    say('RIESGO DE GIRO ' + W + ' MIN', 'La llamada de ' + W + ' minutos perdió fuerza. Revisa el bid en vivo.', 'giro' + k);
    ex.append(el('span', 'warn', 'Riesgo de giro · revisa el bid'));
  } else ex.append(el('span', 'muted', 'Cobro en ' + Math.round(COBRO * 100) + '¢'), el('span', null, bid == null ? 'bid —' : 'bid ahora ' + Math.round(bid * 100) + '¢'));
}
function avisosVivos() {
  const now = now_(), B = S.bars, lb = B[B.length - 1], A = atr1(closedBars()), px = S.last.p;
  if (lb && px != null && A && lb.t + 60000 > now) {   // movimiento de precio: la vela en curso pierde o recupera su apertura
    const lado = px >= lb.o ? 'arriba' : 'abajo', V = S.velaLado;
    if (!V || V.t !== lb.t) S.velaLado = { t: lb.t, s: lado };
    else if (lado !== V.s && Math.abs(px - lb.o) >= 0.15 * A) {
      S.velaLado = { t: lb.t, s: lado };
      if (Date.now() - S.narr.at > 5000) say('MOVIMIENTO DE PRECIO', lado === 'abajo' ? 'La vela de un minuto perdió su apertura. Un cierre abajo y un retesteo fallido favorecerían a los vendedores.' : 'La vela de un minuto recuperó su apertura. Sostenerse arriba al cierre apoyaría a los compradores.', 'mov' + lb.t + lado);
    }
  }
  const C = S.cur[15];   // inclinación temprana de 15 min (no oficial): antes del bloqueo
  if (C && !C.lock && C.p != null) {
    const t = now - C.st, sideUp = C.p >= 0.5, pl = sideUp ? C.p : 1 - C.p;
    if (t >= 180000 && t < 315000 && pl >= 0.70) say('INCLINACIÓN 15M · NO OFICIAL', 'Inclinación temprana ' + (sideUp ? 'arriba' : 'abajo') + ' para la ventana de 15 minutos. Todavía no es llamada.', 'lean' + C.st + sideUp);
  }
}
function patrones(B) {   // nombre por vela cerrada de 1 min: {t -> [nombre, lado]}
  const A = atr1(B), out = new Map(); if (!A || B.length < 4) return out;
  let comp = 0, ultComp = -9;
  for (let j = 1; j < B.length; j++) {
    const p = B[j - 1], b = B[j], rg = b.h - b.l || 1e-9, body = Math.abs(b.c - b.o), pb = Math.abs(p.c - p.o), up = b.c > b.o;
    comp = rg < 0.5 * A ? comp + 1 : 0;
    let n = null;
    if (up && p.c < p.o && b.c >= p.o && b.o <= p.c && body >= 0.6 * A && body > pb) n = ['ENVOLVENTE ↑', 'u'];
    else if (!up && p.c > p.o && b.c <= p.o && b.o >= p.c && body >= 0.6 * A && body > pb) n = ['ENVOLVENTE ↓', 'd'];
    else if (body >= 0.85 * rg && rg >= 1.2 * A) n = [up ? 'MARUBOZU ↑' : 'MARUBOZU ↓', up ? 'u' : 'd'];
    else if (rg >= 0.35 * A && body <= 0.1 * rg) n = ['DOJI', 'n'];
    else if (j >= 3) {
      const q = B.slice(j - 2, j + 1), s = q.every((x) => x.c > x.o) ? 1 : q.every((x) => x.c < x.o) ? -1 : 0, bd = q.map((x) => Math.abs(x.c - x.o));
      if (s && bd[0] >= 0.8 * A && bd[1] < bd[0] && bd[2] < bd[1] * 0.7) n = [s > 0 ? 'EMPUJE ↑ SE APAGA' : 'EMPUJE ↓ SE APAGA', s > 0 ? 'd' : 'u'];
    }
    if (!n && comp >= 3 && j - ultComp >= 4) { n = ['COMPRESIÓN', 'n']; ultComp = j; }
    if (!n && rg < 0.3 * A) n = ['VELA ESTRECHA', 'n'];
    if (n) out.set(b.t, n);
  }
  return out;
}

// ---------- eventos en cierres de 1 min ----------""")

# voz y marcador para envolventes y marubozu (los demás solo se rotulan)
rep("    if (rg < 0.3 * A && j - lastTight >= 6) { lastTight = j; push(b, 'tight', 'n', 'VELA ESTRECHA', b.c); }",
"""    if (rg < 0.3 * A && j - lastTight >= 6) { lastTight = j; push(b, 'tight', 'n', 'VELA ESTRECHA', b.c); }
    if (b.c > b.o && p.c < p.o && b.c >= p.o && b.o <= p.c && body >= 0.6 * A && body > Math.abs(p.c - p.o)) push(b, 'eng', 'u', 'ENVOLVENTE ↑', b.c);   // señales v1
    else if (b.c < b.o && p.c > p.o && b.c <= p.o && b.o >= p.c && body >= 0.6 * A && body > Math.abs(p.c - p.o)) push(b, 'eng', 'd', 'ENVOLVENTE ↓', b.c);
    else if (body >= 0.85 * rg && rg >= 1.2 * A) push(b, 'maru', b.c > b.o ? 'u' : 'd', b.c > b.o ? 'MARUBOZU ↑' : 'MARUBOZU ↓', b.c);""")
rep("const TITLE = { xvwap: 'CRUCE DEL VWAP',", "const TITLE = { eng: 'VELA ENVOLVENTE', maru: 'VELA MARUBOZU', xvwap: 'CRUCE DEL VWAP',")
rep("    case 'tight': return 'Vela muy pequeña: el mercado está comprimido. Suele venir un movimiento más grande; espera la dirección.';",
"""    case 'tight': return 'Vela muy pequeña: el mercado está comprimido. Suele venir un movimiento más grande; espera la dirección.';
    case 'eng': return u ? 'Vela alcista envolvente: el cuerpo cubrió toda la vela bajista anterior. Los compradores tomaron el control.' : 'Vela bajista envolvente: el cuerpo cubrió toda la vela alcista anterior. Los vendedores tomaron el control.';
    case 'maru': return u ? 'Marubozu alcista: vela grande casi sin mechas, compradores de principio a fin.' : 'Marubozu bajista: vela grande casi sin mechas, vendedores de principio a fin.';""")

# rótulos de patrones en el gráfico (solo 1m)
rep("  if (S.tf === 1 && NH.length) for (const r of rebotes(bars, NH.map((l) => l[2]), EXTRAS.nivelTol)) {",
"""  if (S.tf === 1) {   // señales v1: nombre del patrón sobre o bajo cada vela
    const PT = patrones(closedBars()), fsP = narrow ? 8.5 : 9.5, desde = Math.max(0, bars.length - (narrow ? 14 : 30));
    for (let i = desde; i < bars.length; i++) {
      const b = bars[i], n = PT.get(b.t); if (!n) continue;
      const w = n[0].length * fsP * 0.62 + 8, abajo = n[1] === 'd', yy = abajo ? Math.min(H - m.b - 16, y(b.l) + 22) : Math.max(m.t + 2, y(b.h) - 30), c = col(n[1]);
      const x0 = Math.max(m.l, Math.min(xa - w - 2, cx(i) - w / 2)), g = sv(svg, 'g', { class: 'patron' });
      sv(g, 'rect', { x: x0, y: yy, width: w, height: fsP + 6, rx: 3, fill: 'rgb(6 18 16 / .9)', stroke: c, 'stroke-width': 1 });
      sv(g, 'text', { x: x0 + w / 2, y: yy + fsP + 1.5, 'text-anchor': 'middle', 'font-size': fsP, 'font-weight': 800, 'font-family': 'var(--display)', fill: c }, n[0]);
    }
  }
  if (S.tf === 1 && NH.length) for (const r of rebotes(bars, NH.map((l) => l[2]), EXTRAS.nivelTol)) {""")

# vigilancia del mercado en los avisos de ambiente
rep("  if (!opts.length) return;\n  const o = opts[Math.floor(Date.now() / 18000) % opts.length];",
"""  if (!(S.cur[5] && S.cur[5].lock) && !(S.cur[15] && S.cur[15].lock)) opts.push(['VIGILANCIA DEL MERCADO', 'Atento a la próxima llamada o a un movimiento grande.']);   // señales v1
  if (!opts.length) return;
  const o = opts[Math.floor(Date.now() / 18000) % opts.length];""")
rep("  ambient();\n}", "  avisosVivos();   // señales v1\n  ambient();\n}")
p.write_text(s)
print("parche aplicado")
