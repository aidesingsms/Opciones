# Aidesing Bitcoin Predictions (página del Narrador) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Renombrar la página del Narrador y agregar rayo de giro, aviso de entradas grandes y niveles de 15 min / 1 h con rebotes.

**Architecture:** Todo en el navegador, dentro de `aidesing.html` (una sola página que pm-sombra sirve fresca en `/oficina/narrador/`). La lógica pura va en un bloque delimitado `/* extras v1 inicio */ … /* extras v1 fin */` dentro del `<script>`; las pruebas de Node leen el HTML, extraen ese bloque y lo ejecutan en `vm`. El dibujo se engancha en `draw()`, `render()` y el `feed` existentes.

**Tech Stack:** HTML + JS sin librerías (SVG propio), Node 22 `node --test` para pruebas, Playwright del VPS (`captura`) para verificar.

**Spec:** `docs/superpowers/specs/2026-12-18-narrador-aidesing-predictions-design.md`

## Global Constraints

- Copia de trabajo: `narrador-opciones/narrador-web/aidesing.html` (repo). En producción: `narrador:/opt/polymarket/aidesing.html`. Respaldo con fecha antes de subir (`aidesing.html.bak-predictions-<fecha>`).
- Solo muestra información: no tocar `sombra.py`, bots ni reglas. Sin reinicios.
- Textos en español. Nombre exacto: título de pestaña "Aidesing Bitcoin Predictions · BTC 5m · 15m"; cabecera "AIDESING BITCOIN PREDICTIONS"; subtítulo "POLYMARKET · KALSHI · BTC 5M · 15M".
- Giro: lado fuerte = p_up ≥ 0.70 (UP) o ≤ 0.30 (DOWN) de la ventana de 15 min; un rayo como máximo por ventana y por lado.
- Entrada grande: ≥ 2 BTC del mismo lado sumados en tramos de 5 s.
- Niveles: pivotes (2 velas a cada lado) de velas de 15 min y 1 h; los 2 más cercanos arriba y abajo del precio.
- Rebote: mínimo (máximo) de una vela de 1 min a ±0.03 % de un nivel y cierre alejándose más de 0.03 %.

## Review Focus

- Página abierta a mitad de ventana o recargada: no debe lanzar rayos ni avisos por lo que ya pasó antes de abrirla → prueba `sin aviso al cargar` (Task 2 y 3).
- p que oscila alrededor de 0.70/0.30: no debe repetir rayos → prueba `un rayo por ventana y lado` (Task 2).
- Las operaciones llegan repetidas por el poll y el WebSocket: no anunciar dos veces la misma ballena → prueba `sin duplicados` (Task 3).
- Falla la carga de velas de 15 min / 1 h: sin niveles y sin error → prueba `sin velas` (Task 4).
- Cambio de activo (botón de otro activo): se limpian rayos, ballenas y niveles del anterior → paso de verificación en Task 2.

---

### Task 1: Nombre nuevo y bloque de extras con su arnés de pruebas

**Files:**
- Modify: `narrador-opciones/narrador-web/aidesing.html` (líneas `<title>`, `<h1>`, `.sub`, función `labels()`; agregar bloque vacío de extras antes de `// ---------- ventanas`)
- Create: `narrador-opciones/narrador-web/pruebas/extras.test.mjs`

**Interfaces:**
- Produces: `cargarExtras(): object` en la prueba (lee el HTML, extrae el texto entre `/* extras v1 inicio */` y `/* extras v1 fin */`, lo corre con `vm.runInNewContext` y devuelve el contexto con las funciones). Constante `EXTRAS = { giroUmbral: 0.70, ballenaBtc: 2, ballenaMs: 5000, nivelTol: 0.0003, nivelesN: 2 }` dentro del bloque.

- [ ] **Step 1: Prueba que falla** — `test('nombre y bloque de extras')`: el HTML contiene `<title>Aidesing Bitcoin Predictions · BTC 5m · 15m</title>`, `<h1>AIDESING BITCOIN PREDICTIONS</h1>`, `POLYMARKET · KALSHI · BTC 5M · 15M`, y `cargarExtras().EXTRAS.giroUmbral === 0.70`.
- [ ] **Step 2:** `cd narrador-opciones/narrador-web && node --test pruebas/` → FAIL.
- [ ] **Step 3:** Cambiar título, `<h1>`, `.sub` y el `document.title` de `labels()` a `'Aidesing Bitcoin Predictions · ' + S.activo + ' 5m · 15m'`; agregar el bloque con `EXTRAS`.
- [ ] **Step 4:** `node --test pruebas/` → PASS.
- [ ] **Step 5: Commit** — `feat: narrador — nombre Aidesing Bitcoin Predictions y bloque de extras`.

### Task 2: Rayo de giro

**Files:** Modify `aidesing.html` (bloque de extras, CSS, `.fig`, `render()`/`draw()`, `feed`, `selectActivo()`); Test `pruebas/extras.test.mjs`

**Interfaces:**
- Produces: `giro(estado: {ventana:number|null, fuerte:'u'|'d'|null, hechos:string[]}, ventana: number, pUp: number|null, umbral: number) -> {estado, lado: 'u'|'d'|null}` (pura). `S.extra: Array<{k, at, bt, side, text, price, tipo}>` (eventos extra persistentes del día, se muestran en el feed junto a `E.ev`). `rayo(lado)`: anima `#rayo`.

- [ ] **Step 1: Pruebas que fallan:**
  - `primer lado fuerte no es giro`: estado vacío, ventana 1, pUp 0.80 → `lado === null`, `estado.fuerte === 'u'`.
  - `giro de u a d`: tras 0.80, luego 0.25 en la misma ventana → `lado === 'd'`.
  - `un rayo por ventana y lado`: 0.80 → 0.25 (giro d) → 0.75 (giro u) → 0.20 → `lado === null` (d ya usado en esa ventana).
  - `ventana nueva reinicia`: tras giro en ventana 1, ventana 2 con 0.20 → `lado === null`, `fuerte === 'd'`.
  - `zona media no cambia el lado fuerte`: 0.80 → 0.50 → 0.80 → `lado === null`.
  - `pUp nulo no hace nada`.
- [ ] **Step 2:** `node --test pruebas/` → FAIL.
- [ ] **Step 3:** Implementar `giro` en el bloque. En `render()`, con `S.cur[15]` (`st`, `p`): llamar `giro(S.giro, C15.st, C15.p, EXTRAS.giroUmbral)`; si `S.giroListo` es falso (primer render tras cargar o cambiar de activo) solo guardar estado; si devuelve lado → `rayo(lado)`, `say('GIRO ' + (↑|↓), …)` y `S.extra.push({tipo:'giro', text:'GIRO ↑'|'GIRO ↓', side, price:S.last.p, at:Date.now(), bt: minuto actual})`. CSS: `#rayo` absoluto dentro de `.fig`, SVG de rayo (path en zigzag) con `@keyframes rayo` 1.4 s (destello y desvanecido), verde `var(--up)` / rojo `var(--down)`. `feed`: mezclar `E.ev` y `S.extra` ordenados por `at`. `selectActivo()`: vaciar `S.extra`, `S.giro`, `S.giroListo=false`.
- [ ] **Step 4:** `node --test pruebas/` → PASS.
- [ ] **Step 5: Commit** — `feat: narrador — rayo de giro de la ventana de 15 min`.

### Task 3: Entradas grandes

**Files:** Modify `aidesing.html` (bloque de extras, `render()`, `draw()`); Test `pruebas/extras.test.mjs`

**Interfaces:**
- Consumes: `S.ticks` (`{t, p, v, s}` con `s` 1 compra / −1 venta), `S.extra`, `say()`.
- Produces: `ballenas(ticks, umbralBtc: number, tramoMs: number) -> Array<{k:string, t:number, lado:'u'|'d', btc:number, usd:number, precio:number}>` (pura; `k = lado + '|' + inicio del tramo`).

- [ ] **Step 1: Pruebas que fallan:**
  - `suma por lado y tramo`: compras 1.2 + 0.9 BTC en el mismo tramo de 5 s → una ballena `lado 'u'`, `btc 2.1`, `usd ≈ Σ p·v`.
  - `debajo del umbral no avisa`: 1.9 BTC → `[]`.
  - `lados no se mezclan`: 1.5 compra + 1.5 venta → `[]`.
  - `sin duplicados`: el mismo trade repetido dos veces (mismo `t`, `p`, `v`) cuenta una sola vez (deduplicar por `t|p|v|s`).
- [ ] **Step 2:** `node --test pruebas/` → FAIL.
- [ ] **Step 3:** Implementar `ballenas`. En `render()`: `S.balVistas` (Set de `k`); en el primer render tras cargar/cambiar de activo marcar todas como vistas sin avisar; nuevas → `say('🐋 COMPRA GRANDE' | '🐋 VENTA GRANDE', btc + ' BTC · ' + money(usd) + ' · empuje alcista|bajista')` y `S.extra.push({tipo:'ballena', …})`. En `draw()` (solo `S.tf <= 15`): para cada `S.extra` de tipo ballena cuya vela esté visible, texto `🐋` sobre la vela (arriba si venta, abajo si compra) con `title` del detalle. Limpiar `S.balVistas` en `selectActivo()`.
- [ ] **Step 4:** `node --test pruebas/` → PASS.
- [ ] **Step 5: Commit** — `feat: narrador — aviso de entradas grandes`.

### Task 4: Niveles de 15 min / 1 h y rebotes

**Files:** Modify `aidesing.html` (bloque de extras, `draw()` lista `LV`, dibujo de rebotes); Test `pruebas/extras.test.mjs`

**Interfaces:**
- Consumes: `cargarHist(15)` + `S.hist[15].bars` (velas 15 min de Crypto.com), `cargarHTF(60)` + `S.htf[60].bars` (API `/api/velas`), `closedBars()`.
- Produces: `nivelesHTF(bars: Array<{h,l}>, precio: number, n: number) -> {res:number[], sup:number[]}` (pivotes con 2 velas a cada lado; `res` = los n más cercanos por encima, `sup` = por debajo, ordenados por cercanía). `rebotes(bars1m: Array<{t,o,h,l,c}>, niveles: number[], tol: number) -> Array<{bt, lado:'u'|'d', nivel, precio}>`.

- [ ] **Step 1: Pruebas que fallan:**
  - `pivotes arriba y abajo`: serie con picos en 110 y 120 y valles en 90 y 80, precio 100, n 2 → `res [110,120]`, `sup [90,80]`.
  - `sin velas`: `nivelesHTF([], 100, 2)` → `{res: [], sup: []}`.
  - `rebote alcista`: vela con `l` = 99.98 (nivel 100, tol 0.0003) y `c` = 100.10 → `[{lado:'u', nivel:100}]`.
  - `rebote bajista`: `h` = 100.02, `c` = 99.90 → `lado 'd'`.
  - `toque sin alejarse no es rebote`: `l` 99.99, `c` 100.01 → `[]`.
- [ ] **Step 2:** `node --test pruebas/` → FAIL.
- [ ] **Step 3:** Implementar ambas. En `draw()`: si `S.tf <= 15`, pedir `cargarHist(15)` y `cargarHTF(60)` (ya cachean); agregar a `LV` las entradas `['r15','R15',v,'#e08ea8',null]`, `['s15','S15',v,'#7fd1a8',null]`, `['r1h','R1H',v,'#ff9db8',null]`, `['s1h','S1H',v,'#9be8c0',null]` con trazo 2 (más grueso que R/S de 1 min) y etiqueta en la escala derecha (ya la pinta el bloque de etiquetas). Rebotes de las velas visibles contra todos esos niveles: círculo hueco de 5 px en `y(nivel)` de la vela, verde/rojo, con `title` "Rebote en S15 45,737". Solo en `S.tf === 1`.
- [ ] **Step 4:** `node --test pruebas/` → PASS.
- [ ] **Step 5: Commit** — `feat: narrador — niveles de 15 min / 1 h y rebotes`.

### Task 5: Publicar y verificar

**Files:** `narrador:/opt/polymarket/aidesing.html`

- [ ] **Step 1:** `node --test narrador-opciones/narrador-web/pruebas/` → todas PASS.
- [ ] **Step 2:** Respaldo y subida: `ssh narrador "cp /opt/polymarket/aidesing.html /opt/polymarket/aidesing.html.bak-predictions-$(date +%Y%m%d-%H%M%S)"` y `scp narrador-opciones/narrador-web/aidesing.html narrador:/opt/polymarket/aidesing.html`.
- [ ] **Step 3:** `captura https://opciones.aidesing.com/oficina/narrador/ /tmp/aidesing.png 15 1400` → "errores JS: ninguno"; en la imagen: nombre nuevo, líneas R15/S15/R1H/S1H en la escala, gráfico intacto.
- [ ] **Step 4:** Probar el rayo a mano en la captura: abrir la página con `?demo=rayo` (parámetro que llama `rayo('u')` una vez al cargar, solo para verificar; no cambia nada más) y capturar a los 0.5 s → se ve el rayo.
- [ ] **Step 5: Commit** — `feat: narrador — publicar Aidesing Bitcoin Predictions` (copia del repo ya al día).
