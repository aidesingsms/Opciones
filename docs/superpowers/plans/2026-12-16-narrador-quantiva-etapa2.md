# Narrador estilo Quantiva — Etapa 2 (servicio flujo + capas) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un servicio `flujo` graba las operaciones de Webull (con su lado) de SPY, QQQ e IWM, y el Narrador dibuja delta por vela, operaciones grandes, ráfagas, absorción, desequilibrio, zonas de volumen (HVN), POC no visitados y footprint. En el panel el flujo es real (Webull); en Academy, estimado con Tradier.

**Architecture:** `flujo/app/agregador.py` (lógica pura, probada) + `flujo/app/flujo.py` (lazo de lectura, SQLite propia, API HTTP), proyecto docker aparte como `radar`. La oficina reenvía `/oficina/flujo/` solo al panel. El Narrador agrega un parche `parche_quantiva_e2.py` con sus capas; HVN y POC se calculan en el navegador con las velas de 1 min (sirven igual en panel y Academy).

**Tech Stack:** Python 3.12 stdlib (sqlite3, http.server, tomllib, unittest), imagen `python:3.12-slim` sin build, JS/D3 en `index.html`, `node --test`, `captura`.

**Spec:** `docs/superpowers/specs/2026-12-16-narrador-estilo-quantiva-design.md` (Etapa 2).

## Nota sobre el diseño

- HVN, POC por día y POC no visitados se calculan en el navegador con las velas de 1 min (volumen por precio), no en el servicio: no dependen del lado de la operación y así Academy los tiene con sus propias velas de Tradier.
- El servicio no sigue "el ticker que esté mirando el panel" (no sabe cuál es): para otros tickers el panel usa las operaciones que ya lee cada 4 s (`S.ticks`), marcadas "desde que abriste la página".
- Academy no recibe nada del servicio `flujo` (Webull). Sus capas salen de `S.ticks` (lado estimado de Tradier) y se rotulan "estimado".

## Global Constraints

- Solo lectura: `get_stock_tick` vía `http://datos:8000/tool`. Ninguna orden (regla 2). Sin Telegram.
- Ritmo de Webull: una consulta `get_stock_tick` (`count` 1000, `trading_sessions` RTH) por ticker cada 4 s, solo 9:30–16:00 ET de lunes a viernes. Tickers en `flujo/datos/config.toml` (por defecto SPY, QQQ, IWM).
- Base propia `flujo/datos/flujo.db`; guarda 10 días.
- Proyecto docker aparte: `cd flujo && docker compose -p flujo up -d`, red `opciones_default`, `cpus: 0.5`, `mem_limit: 256m`, puerto 8770.
- Reiniciar `oficina` solo con confirmación de Orlando y fuera de 9:30–16:00 ET (regla 9).
- `bash ops/verificar.sh` antes, `bash ops/guardar.sh "…"` después (regla 8). Respaldo `*.bak-quantiva2-*` de cada archivo existente (regla 9).
- Capas apagadas por defecto salvo las del modo elegido; nuevas claves en `IND_DEF`.
- En Academy toda capa de flujo dice "estimado"; ningún dato de Webull llega a Academy.

## Review Focus

1. Webull devuelve 1,000 operaciones sin ninguna ya vista (se perdió un tramo) → el minuto queda marcado `hueco: true` y la capa lo pinta tenue, no como dato completo (Task 1, prueba `test_hueco`).
2. `datos` cae o responde error → el servicio sigue vivo, `/salud` dice el último error y la hora del último dato; el Narrador no rompe (Task 2, prueba `test_error_datos`).
3. Ticker que el servicio no graba (p. ej. TSLA) → el panel usa `S.ticks` y lo rotula "desde que abriste la página" (Task 4, prueba `fuenteFlujo`).
4. Fuera de horario o fin de semana → no consulta a Webull y la API sirve lo guardado del último día (Task 2, prueba `test_horario`).
5. Lados G y L de Webull sin significado confirmado → cuentan como neutro hasta comprobarlo, configurable en `config.toml` (Task 1, prueba `test_lados`).

---

### Task 1: Lógica pura del flujo (`agregador.py`)

**Files:**
- Create: `flujo/app/agregador.py`
- Test: `flujo/pruebas/test_agregador.py` (unittest)

**Interfaces:**
- Produces:
  - `lado(side: str, extra: dict | None = None) -> int` — `B` → 1, `S` → −1, `N` → 0; `G`/`L` → `extra.get(side, 0)`.
  - `paso(precio: float) -> float` — < 50: 0.01; < 200: 0.05; < 500: 0.10; si no 0.25.
  - `nivel(precio: float) -> float` — `round(round(precio / paso) * paso, 2)`.
  - `class Agregador(tk: str, umbral_grande_usd: float, extra_lados: dict | None = None)`:
    - `agregar(ticks: list[dict]) -> int` — ticks de Webull (`time` ms str, `price`, `volume`, `side`); deduplica por `time|price|volume|side`; devuelve cuántos son nuevos; si el lote trae ≥ 1000 y ninguno estaba visto (y no es el primer lote), marca `hueco` en el minuto del más viejo.
    - `velas(desde_ms: int) -> list[dict]` — por minuto: `{t, compra, venta, neutro, delta, hueco, niveles: {precio: [compra, venta]}}` (volumen en acciones).
    - `eventos(desde_ms: int) -> list[dict]` — `{t, tipo, precio, lado, valor}` con `tipo` en `GRANDE`, `RAFAGA`, `ABSORCION`, `DESEQUILIBRIO`.
- Reglas de eventos (valores en `config.toml`, estos por defecto):
  - `GRANDE`: una operación con `precio × volumen ≥ umbral_grande_usd` (SPY/QQQ 1,000,000; IWM 500,000).
  - `RAFAGA`: volumen agresor de un lado en 10 s ≥ 4 × la media de ventanas de 10 s de los últimos 30 min (mínimo 30 ventanas de historia).
  - `ABSORCION`: en 60 s, |delta| ≥ 3 × la media de |delta| por minuto (últimos 30 min) y el precio avanzó < 2 niveles a favor de ese delta.
  - `DESEQUILIBRIO`: al cerrar un minuto, 3+ niveles seguidos donde un lado ≥ 3 × el otro (lado con > 0).

- [ ] **Step 1: Pruebas** — `test_lados` (B/S/N/G/L con y sin `extra={'G': 1}`), `test_nivel` (`nivel(687.66) == 687.7`, `nivel(45.123) == 45.12`), `test_dedup` (mismo lote dos veces → 2.º `agregar` devuelve 0), `test_velas_delta` (3 B de 100 y 1 S de 50 en el mismo minuto → `delta == 250`, niveles con compra/venta), `test_hueco` (lote 1 de 10, lote 2 de 1000 todos nuevos → `hueco` en su minuto más viejo), `test_grande` (una de 1,500 × 690 → evento GRANDE), `test_rafaga`, `test_absorcion`, `test_desequilibrio` (datos sintéticos que cumplen y que no cumplen cada regla).
- [ ] **Step 2: Correr y ver que fallan** — `cd flujo && python3 -m unittest pruebas/test_agregador.py -v` → FAIL (no existe el módulo).
- [ ] **Step 3: Implementar** `agregador.py` (sin dependencias, estructuras por minuto en diccionarios; recorta lo de más de 2 días en memoria).
- [ ] **Step 4: Pruebas** → PASS.
- [ ] **Step 5: Commit** — `bash ops/guardar.sh "feat: flujo — agregador de operaciones con lado (quantiva etapa 2)"`.

### Task 2: Servicio `flujo` (lazo, base, API) y arranque

**Files:**
- Create: `flujo/app/flujo.py`, `flujo/docker-compose.yml`, `flujo/datos/config.toml` (no va a git: `datos/` está excluido; copia de ejemplo en `flujo/config.ejemplo.toml`)
- Test: `flujo/pruebas/test_servicio.py`

**Interfaces:**
- Consumes: `Agregador`, `lado`, `nivel` de Task 1.
- Produces:
  - `en_horario(ahora: datetime) -> bool` (lun–vie 9:30–16:00 ET).
  - `guardar(db, tk, velas, eventos) -> None` / `leer_velas(db, tk, desde_ms) -> list[dict]` / `leer_eventos(db, tk, desde_ms) -> list[dict]` (tablas `velas(tk, t, compra, venta, neutro, delta, hueco, niveles_json, PRIMARY KEY(tk, t))` y `eventos(tk, t, tipo, precio, lado, valor, PRIMARY KEY(tk, t, tipo, precio))`).
  - HTTP en :8770 (con y sin prefijo `/oficina/flujo`): `GET /salud` → `{ok, tickers, ultimo_dato: {tk: ms}, error, consultas_min}`; `GET /api/flujo?tk=&desde=` → `{tk, velas}`; `GET /api/eventos?tk=&desde=` → `{tk, eventos}`. `tk` alfanumérico ≤ 8 y en la lista; si no → 404 `{"error": "ticker no grabado"}`. `desde` por defecto: 9:30 ET de hoy (o del último día con datos).
- [ ] **Step 1: Pruebas** — `test_horario` (sábado y 9:29 → False; martes 10:00 → True), `test_guardar_leer` (ida y vuelta con SQLite temporal), `test_ticker_no_grabado` (`tk=TSLA` → 404), `test_error_datos` (función de lectura que lanza → el ciclo registra el error en `ESTADO["error"]` y sigue).
- [ ] **Step 2: Correr y ver que fallan** — `cd flujo && python3 -m unittest pruebas/test_servicio.py -v`.
- [ ] **Step 3: Implementar** `flujo.py` (hilo por ciclo de 4 s que recorre los tickers; guarda cada minuto cerrado y los eventos; borra lo de más de 10 días una vez al día) y `docker-compose.yml` (imagen `python:3.12-slim`, `./app:/app:ro`, `./datos:/datos`, `TZ=America/New_York`, `DATOS_URL`, healthcheck a `/salud`, alias `flujo`).
- [ ] **Step 4: Pruebas** → PASS.
- [ ] **Step 5: Arrancar** — `cd flujo && docker compose -p flujo up -d`. Verificar: `docker exec flujo python -c "import urllib.request as u;print(u.urlopen('http://localhost:8770/salud').read())"` → `"ok": true`. En horario de mercado, a los 2 min `/api/flujo?tk=SPY` trae velas con `delta`.
- [ ] **Step 6: Commit** — `bash ops/guardar.sh "feat: flujo — servicio que graba el flujo de SPY, QQQ e IWM (quantiva etapa 2)"`.

### Task 3: Ruta `/oficina/flujo/` (solo panel)

**Files:**
- Create: `flujo/parche_rutas.py` (como `radar/parche_rutas.py`: respaldo, marca `flujo-ruta v1`, idempotente)
- Modify (vía parche): `oficina/servidor.py`

**Interfaces:**
- Produces: `GET /oficina/flujo/api/flujo|eventos|salud` → reenvío a `http://flujo:8770` con la sesión del panel (igual que radar). Nada en `comunidad`.
- [ ] **Step 1: Aplicar el parche dos veces** → la segunda dice "sin cambios".
- [ ] **Step 2: Diff a Orlando, confirmación, reinicio** `docker compose up -d --build --no-deps oficina` (fuera de horario).
- [ ] **Step 3: Verificar** — `captura`-sesión: `GET https://opciones.aidesing.com/oficina/flujo/salud` con la sesión → 200 JSON; sin sesión → redirige al login.
- [ ] **Step 4: Commit** — `bash ops/guardar.sh "feat: oficina — ruta /oficina/flujo (quantiva etapa 2)"`.

### Task 4: Capas de flujo y niveles en el Narrador

**Files:**
- Create: `narrador-opciones/parche_quantiva_e2.py` (bloque `// ---------- quantiva-e2 v1` … `// ---------- fin quantiva-e2`, misma mecánica que `parche_quantiva_e1.py`: dentro de `if (!GRID) { … }`)
- Test: `narrador-opciones/pruebas/etapa2.test.js`

**Interfaces:**
- Consumes: `/oficina/flujo/api/flujo|eventos` (Task 3), `S.ticks` (`{t, p, v, s}`), `S.bars`, `agg()`, `IND_DEF`, `IND`, `render()`, `S.chart` (`y`, `cx`, `bars`, `x0`, `xa`, `top`, `bot`, `step`), `QE1.MODOS` (etapa 1).
- Produces (puras, en `QE2`):
  - `fuenteFlujo(tk, grabados: string[], academia: bool) -> 'servicio'|'pagina'|'estimado'`.
  - `deltaDesdeTicks(ticks, ms) -> Map<inicioVela, {compra, venta, delta}>`.
  - `perfil(bars, paso) -> {niveles: Map<precio, vol>, poc: number, hvn: number[]}` (HVN = niveles con volumen ≥ 1.5 × la media y máximos locales, hasta 5).
  - `pocsNoVisitados(barsPorDia: Array<{dia, bars}>, hoyBars) -> Array<{dia, poc}>` (POC de cada uno de los 5 días previos que el precio no tocó después).
  - `textoFootprint(compra, venta) -> string` (`'120×80'`, miles como `'1.2k'`).
- Nuevas claves en `IND_DEF` (por defecto apagadas): `delta` ('Delta por vela (panel)'), `grandes` ('Operaciones grandes'), `evflujo` ('Ráfagas, absorción y desequilibrio'), `hvn` ('Zonas de volumen 24 h (HVN)'), `pocv` ('POC sin visitar'), `fprint` ('Footprint (al acercar)'). `QE1.MODOS.flujo` pasa a `{vol, vwap, delta, grandes, evflujo, fprint}` y `QE1.MODOS.niveles` a `{vp, vwap, ob, hvn, pocv}`.
- Dibujo: delta como barras bajo las velas (verde/rojo, tenue si `hueco`); grandes como círculos con radio ∝ √valor; ráfaga ⚡, absorción ◆, desequilibrio ▮ en el borde de la vela; HVN bandas horizontales suaves; POC sin visitar líneas punteadas con su fecha; footprint como texto `compra×venta` por nivel solo cuando `S.chart.step ≥ 60` px. Rótulo de la capa: "Webull", "desde que abriste la página" o "estimado (Tradier)" según `fuenteFlujo`.
- [ ] **Step 1: Pruebas** — `fuenteFlujo` (SPY grabado → servicio; TSLA → pagina; academia → estimado siempre), `deltaDesdeTicks`, `perfilHvnPoc` (velas sintéticas con un nodo claro), `pocsNoVisitados` (un POC tocado hoy queda fuera), `textoFootprint` (`(1200, 80)` → `'1.2k×80'`), `modosE2` (aplicar 'flujo' enciende `delta` y apaga `hvn`).
- [ ] **Step 2: Correr y ver que fallan** — `node --test narrador-opciones/pruebas/etapa2.test.js`.
- [ ] **Step 3: Implementar el parche** (lectura del servicio cada 15 s si `fuenteFlujo` es `servicio`; capas dentro del render del gráfico con un `g.qe2` propio).
- [ ] **Step 4: Aplicar dos veces y probar** → idempotente; `node --test narrador-opciones/pruebas/etapa1.test.js narrador-opciones/pruebas/etapa2.test.js` → PASS.
- [ ] **Step 5: Ver la página** — script Playwright con sesión (como `/tmp/quantiva/t4.py`): modo Flujo y modo Niveles en SPY sin errores de JS; captura para mirar.
- [ ] **Step 6: Commit** — `bash ops/guardar.sh "feat: narrador — capas de flujo, HVN, POC y footprint (quantiva etapa 2)"`.

### Task 5: Comprobar los lados G y L con datos en vivo

**Files:**
- Create: `flujo/estudios/lados_gl.py` (solo lectura: en horario compara el precio de cada operación G/L con el bid/ask del momento, `get_stock_quotes` depth 1, durante 10 min de SPY)
- Modify: `flujo/config.ejemplo.toml` y `flujo/datos/config.toml` (`[lados] G = …`, `L = …` según el resultado)

- [ ] **Step 1: Correr en horario de mercado** — `docker exec flujo python /app/../estudios/lados_gl.py` (o con `docker run --rm --network opciones_default`) → tabla por lado: % en el ask, en el bid y en medio.
- [ ] **Step 2: Decidir** — si G está en el ask ≥ 80 % → `G = 1`; si L en el bid ≥ 80 % → `L = -1`; si no, quedan en 0. Anotar el resultado en el LEEME del estudio.
- [ ] **Step 3: Commit** — `bash ops/guardar.sh "estudio: lados G y L de Webull (quantiva etapa 2)"`.
