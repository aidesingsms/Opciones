# Narrador estilo Quantiva — Etapa 1 (interfaz) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** El Narrador (panel y CallPut Academy) gana pestañas Te cuento / Avisos / Noticias / Agenda, menú Modos, herramienta Medir y el indicador de miedo y codicia (solo panel).

**Architecture:** Dos rutas nuevas de solo lectura en el servicio `narrador-opciones` (noticias y agenda de varios días) y su reenvío filtrado en `comunidad` para Academy. La interfaz entra en `index.html` con un parche idempotente (`parche_quantiva_e1.py`) que agrega un bloque JS marcado; las funciones puras de ese bloque se prueban con `node --test`.

**Tech Stack:** Python 3.12 stdlib (http.server, sqlite3, unittest), JS en `index.html` con D3, Node 22 (`node --test`), `captura` (Playwright) para ver el panel.

**Spec:** `docs/superpowers/specs/2026-12-16-narrador-estilo-quantiva-design.md` (Etapa 1). Etapas 2 y 3 tendrán su propio plan.

## Nota sobre el diseño

La agenda usa los eventos que el servicio `contexto` ya guarda del calendario de Webull (`contexto.db`, tabla `eventos`), en vez de un caché nuevo en `flujo`: mismo dato, sin esperar a la etapa 2.

## Global Constraints

- Sin órdenes a brokers; todo es lectura (regla 2). Bases ajenas en solo lectura con `ro()` (regla 4).
- Academy nunca recibe datos de mercado de Webull. Noticias (titular en español, hora, sesgo) y agenda (nombre, hora, impacto, previo, pronóstico, real) sí, como dice el diseño. Miedo y codicia: solo panel (`S.ctx.sentimiento`, que Academy ya recibe en `null`).
- Antes de cambiar: `bash ops/verificar.sh`. Después: `bash ops/guardar.sh "mensaje"` (regla 8).
- Respaldo con fecha antes de editar (regla 9): los parches crean `*.bak-quantiva1-AAAAMMDD-HHMMSS`.
- Reiniciar `narrador-opciones` y `comunidad` solo con `docker compose up -d --build --no-deps <servicio>` en su carpeta, mostrando el diff y con la confirmación de Orlando. No son app/motor/Vigía, pero se hace fuera de 9:30–16:00 ET.
- `index.html` se sirve fresco: los cambios de página no piden reinicio.
- Textos en español; en trading se dice CALL/PUT.
- Cada capa o pestaña recuerda su estado en `localStorage` con prefijo `no-`.

## Review Focus

1. Academy sin sesión o con `noticias`/`agenda` vacías → la pestaña dice "Sin noticias en las últimas 24 h" / "Sin eventos esta semana", nunca queda en blanco ni rompe la página (Task 3, prueba `vacios`).
2. Medir con un solo clic y luego cambio de ticker o de temporalidad → la medición se borra sin dejar líneas huérfanas (Task 4, prueba `medirReinicio`).
3. Modo elegido y luego un indicador cambiado a mano → el modo pasa a "Personal" y no se pisa lo que eligió el usuario al recargar (Task 4, prueba `modoPersonal`).
4. Muchas narraciones seguidas (en vivo) → el historial no pasa de 60 entradas ni duplica la misma clave (Task 3, prueba `historialTope`).
5. Agenda con eventos de otros días → se agrupan por día ET y el de hoy va primero (Task 1, prueba `test_agenda_orden`).

---

### Task 1: Rutas `/api/noticias` y `/api/agenda` en narrador-opciones

**Files:**
- Modify: `narrador-opciones/app/narrador_opciones.py` (respaldo `.bak-quantiva1-*`)
- Test: `narrador-opciones/pruebas/test_rutas_e1.py` (unittest, sin dependencias)

**Interfaces:**
- Produces: `eventos_rango(desde_ts: int, hasta_ts: int) -> list[dict]` con claves `t` (ms), `nombre`, `impacto`, `previo`, `pronostico`, `real`, ordenada por `t`. `eventos_hoy()` pasa a llamarla.
- Produces: `GET /api/agenda?dias=N` (1 ≤ N ≤ 7, por defecto 5) → `{"ts": ms, "eventos": [...]}` desde las 0:00 ET de hoy.
- Produces: `GET /api/noticias?tk=SPY&n=N` (tk alfanumérico ≤ 8 o `MERCADO`; 1 ≤ n ≤ 30, por defecto 15) → `{"tk", "noticias": noticias(tk, n)}`.

- [ ] **Step 1: Escribir las pruebas** — `test_agenda_orden` (base temporal con 3 eventos de hoy y mañana en desorden → orden por `t`, solo dentro del rango), `test_agenda_limites` (`dias=0` y `dias=99` → 1 y 7), `test_noticias_tk_invalido` (`tk="SPY;--"` → 400). Importar el módulo con `CONTEXTO_DB`/`NOTICIAS_DB` apuntando a SQLite temporales creadas en `setUp` con las mismas columnas que leen `eventos_hoy()` y `noticias()`.
- [ ] **Step 2: Correr y ver que fallan** — `cd narrador-opciones && python3 -m unittest pruebas/test_rutas_e1.py -v` → FAIL (no existe `eventos_rango`).
- [ ] **Step 3: Implementar** `eventos_rango` y las dos rutas junto a `/api/contexto` (mismo estilo `_json`, validación en el borde).
- [ ] **Step 4: Correr las pruebas** → PASS.
- [ ] **Step 5: Mostrar el diff a Orlando, pedir confirmación y reiniciar** `cd narrador-opciones && docker compose up -d --build --no-deps narrador-opciones`. Verificar: `docker compose exec -T narrador-opciones python -c "import urllib.request as u;print(u.urlopen('http://localhost:8650/api/agenda?dias=5').read()[:300])"` → JSON con `eventos`.
- [ ] **Step 6: Commit** — `bash ops/guardar.sh "feat: narrador-opciones — rutas noticias y agenda (quantiva etapa 1)"`.

### Task 2: Reenvío filtrado en comunidad (Academy)

**Files:**
- Modify: `comunidad/app/servidor.py` (respaldo `.bak-quantiva1-*`)
- Test: `comunidad/pruebas/test_filtros_e1.py`

**Interfaces:**
- Consumes: `/api/noticias`, `/api/agenda` de Task 1 vía `nopc()`.
- Produces: `filtrar_noticias(lista: list[dict]) -> list[dict]` (solo `ts`, `titulo`, `sesgo`) y `filtrar_agenda(lista) -> list[dict]` (solo `t`, `nombre`, `impacto`, `previo`, `pronostico`, `real`).
- Produces: `GET /narrador/api/noticias?tk=` y `GET /narrador/api/agenda?dias=` (con sesión; sin sesión → 401 como las demás).

- [ ] **Step 1: Pruebas** — `test_filtra_claves` (entrada con `fuente`, `razon`, `url`, `impacto` → salen solo las claves permitidas), `test_listas_vacias` (`None` y `[]` → `[]`).
- [ ] **Step 2: Correr y ver que fallan** — `cd comunidad && python3 -m unittest pruebas/test_filtros_e1.py -v`.
- [ ] **Step 3: Implementar** los dos filtros y las dos rutas debajo de `/narrador/api/kronos`, con la misma validación de `tk`.
- [ ] **Step 4: Pruebas** → PASS.
- [ ] **Step 5: Diff a Orlando, confirmación, reinicio** `cd comunidad && docker compose up -d --build --no-deps comunidad`. Verificar: `curl -s -o /dev/null -w '%{http_code}' https://opciones.aidesing.com/comunidad/narrador/api/agenda` → `401` (sin sesión).
- [ ] **Step 6: Commit** — `bash ops/guardar.sh "feat: comunidad — noticias y agenda filtradas para Academy (quantiva etapa 1)"`.

### Task 3: Pestañas Te cuento / Avisos / Noticias / Agenda

**Files:**
- Create: `narrador-opciones/parche_quantiva_e1.py` (idempotente, marca `quantiva-e1 v1`, reemplazos exactos, respaldo de `index.html`)
- Modify (vía parche): `narrador-opciones/app/index.html`
- Test: `narrador-opciones/pruebas/etapa1.test.js` — lee `index.html`, extrae el texto entre `// ---------- quantiva-e1 v1` y `// ---------- fin quantiva-e1`, lo evalúa con `node:vm` y prueba solo funciones puras.

**Interfaces:**
- Consumes: `say(title, text, key, prio)` (línea ~635), `S.ctx.noticias`, `S.ctx.noticias_mercado`, `#evc`/`#feed`, `API`, `ENPANEL`, `window.ACADEMIA`.
- Produces: `historialAgregar(H: Array<{at,title,text,key}>, item, max=60) -> Array` (nuevo arreglo, el más reciente primero, sin repetir `key`).
- Produces: `agruparAgenda(eventos, hoyET: 'AAAA-MM-DD') -> Array<{dia, eventos}>` (hoy primero, luego por fecha).
- Produces: `textoVacio(pestaña: 'noticias'|'agenda'|'avisos'|'tecuento') -> string`.

- [ ] **Step 1: Pruebas** — `historialTope` (65 inserciones → 60, el último insertado primero), `historialSinDuplicar` (misma `key` dos veces → 1), `agendaOrden` (eventos de ayer, hoy y mañana → hoy, mañana; ayer fuera), `vacios` (cada pestaña devuelve su texto fijo: "Todavía no he dicho nada hoy.", "Sin avisos hoy todavía.", "Sin noticias en las últimas 24 h.", "Sin eventos esta semana.").
- [ ] **Step 2: Correr y ver que fallan** — `node --test narrador-opciones/pruebas/etapa1.test.js` → FAIL (no existe el bloque).
- [ ] **Step 3: Implementar en el parche**:
  - Tarjeta nueva `#qtabs` debajo de `#chartc` con botones `Te cuento | Avisos | Noticias | Agenda` (`aria-pressed`, pestaña recordada en `localStorage['no-qtab']`).
  - `say()` envuelto: además de lo actual, `HIST = historialAgregar(HIST, {at, title, text, key})`; Te cuento lista hora ET (`etFmt`) + título + texto.
  - Avisos: la sección `#evc` existente se mueve dentro del panel de la pestaña (sin duplicar `#feed`).
  - Noticias: panel → `S.ctx.noticias` + `/api/noticias?tk=MERCADO&n=15`; Academy → `API + 'noticias?tk='`. Agenda: `API + 'agenda?dias=5'` en ambos (en el panel `API` ya apunta a narrador-opciones). Refresco cada 5 min y al cambiar de ticker.
- [ ] **Step 4: Aplicar y probar** — `python3 narrador-opciones/parche_quantiva_e1.py && node --test narrador-opciones/pruebas/etapa1.test.js` → PASS; correr el parche dos veces no cambia nada (idempotente).
- [ ] **Step 5: Ver la página** — `captura https://opciones.aidesing.com/oficina/narrador/ /tmp/e1.png 12` → sin errores de JS y las 4 pestañas visibles (mirar la imagen).
- [ ] **Step 6: Commit** — `bash ops/guardar.sh "feat: narrador — pestañas Te cuento, Avisos, Noticias y Agenda (quantiva etapa 1)"`.

### Task 4: Modos, Medir distancia y miedo y codicia

**Files:**
- Modify: `narrador-opciones/parche_quantiva_e1.py` (mismo bloque marcado)
- Test: `narrador-opciones/pruebas/etapa1.test.js`

**Interfaces:**
- Consumes: `IND`, `IND_DEF`, `guardarInd()`, `render()`, `C.y.invert(py)` (escala del gráfico, línea ~840), `#svg`, `S.tk`, `S.tf`, `atrArr()`.
- Produces: `MODOS = { facil: {bb:1,vwap:1,vol:1}, flujo: {vol:1,vp:1,vwap:1}, niveles: {vp:1,vwap:1,ob:1} }` (claves de `IND` no listadas → 0); `aplicarModo(nombre, ind) -> nuevo objeto IND`; `modoActual(ind) -> 'facil'|'flujo'|'niveles'|'personal'`.
- Produces: `medir(p1: number, p2: number, atr5: number|null) -> {dif, pct, atr}` (`dif = p2 − p1`, `pct = dif / p1 × 100`, `atr = dif / atr5` o `null`); `MED = {p1, p2}` y `medirReset() -> void` (deja `MED` en `{p1: null, p2: null}` y borra la capa).

- [ ] **Step 1: Pruebas** — `modos` (aplicarModo('niveles') → vp, vwap, ob en true y el resto false), `modoPersonal` (niveles + `ema9` true → 'personal'), `medirValores` (`medir(600, 603, 1.5)` → `{dif: 3, pct: 0.5, atr: 2}`), `medirReinicio` (estado `{p1: 600}` tras `medirReset()` → `{p1: null, p2: null}`).
- [ ] **Step 2: Correr y ver que fallan.**
- [ ] **Step 3: Implementar**:
  - Botón `Modos ▾` en la barra de `#tfs` con Fácil / Flujo / Niveles y una línea de qué hace cada uno; marca el actual o "Personal". Guarda con `guardarInd()`.
  - Botón `📏 Medir`: activo → primer clic fija p1, segundo fija p2, dibuja línea y etiqueta `+$3.00 · +0.50 % · 2.0 ATR 5m`; `Esc`, cambio de ticker o de temporalidad → `medirReset()`.
  - Chip en `#hdr` "Miedo y codicia 23 · miedo" desde `S.ctx.sentimiento` (`indice`, `grado`); oculto si `window.ACADEMIA` o sin dato.
- [ ] **Step 4: Aplicar y probar** — parche + `node --test` → PASS.
- [ ] **Step 5: Ver la página** — `captura` del panel: menú Modos abierto, una medición y el chip (mirar la imagen); sin errores de JS.
- [ ] **Step 6: Commit** — `bash ops/guardar.sh "feat: narrador — Modos, Medir y miedo y codicia (quantiva etapa 1)"`.
