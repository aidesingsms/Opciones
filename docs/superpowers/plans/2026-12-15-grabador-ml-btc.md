# Grabador ML BTC (pm-grabador) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Servicio que cada ~3 s graba el libro real de los mercados BTC 5m/15m activos, BTC y el Narrador, más la liquidación de cada ventana.

**Architecture:** Un script `grabador.py` con funciones puras (limpiar libro, armar fila) probadas con pytest y un bucle que las usa; servicio systemd `pm-grabador`. Solo lectura, endpoints públicos.

**Tech Stack:** Python 3.14 del venv `/opt/polymarket/venv` (stdlib: urllib, gzip, csv, json); pytest para pruebas (instalar en el venv si falta).

**Spec:** `/opt/opciones/docs/superpowers/specs/2026-12-15-grabador-ml-btc-design.md`

## Global Constraints
- Servidor narrador, `/opt/polymarket`. Sin llaves, sin órdenes (regla 2).
- Libro: `GET https://api.polymarket.us/v1/markets/{slug}/book` → `marketData.bids/offers` = lista de `{px:{value}, qty}`.
- Liquidación: `GET https://api.polymarket.us/v1/markets/{slug}/settlement` → campo `settlement`.
- Narrador: `http://127.0.0.1:8500/oficina/narrador/api/estado?activo=BTC` → `ventanas["5"|"15"]` con `slug, p_up, lock, fin`; `ts`.
- Polvo: niveles con qty < 1 contrato se ignoran. Ritmo base 3 s; ante 429/error 3→6→12→…→60 s; vuelve a 3 s tras 5 lecturas buenas.
- Archivo `datos/ml/AAAA-MM-DD.csv.gz` (fecha UTC); log `datos/ml/grabador.log` (errores + resumen por hora).

## Review Focus
1. Libro con un lado vacío (al final de la ventana nadie vende a <1.00) → fila con campos vacíos, no excepción.
2. Narrador caído o viejo (>10 s) → se sigue grabando el libro con p_up/lock vacíos.
3. Cambio de día UTC a mitad de ejecución → nuevo archivo, sin perder filas.
4. Reinicio del servicio con ventanas pendientes de liquidar → las pendientes se pierden sin romper nada (aceptado: la liquidación también está en sombra.csv).
5. Respuesta 429 HTML de Cloudflare → cuenta como error y sube la espera.

---

### Task 1: Funciones puras + pruebas

**Files:**
- Create: `/opt/polymarket/grabador.py`
- Test: `/opt/polymarket/tests/test_grabador.py`

**Interfaces:**
- Produces: `limpiar(filas: list[dict]) -> list[tuple[float, float]]` (px, qty) sin polvo, en el orden del libro;
  `precio_para(niveles, n: float) -> float | None` primer px donde la qty acumulada ≥ n;
  `fila_libro(ts_utc: str, ventana: str, V: dict, narr: dict, libro: dict, ahora: float) -> dict` con columnas
  `COLUMNAS` (lista en el módulo): tipo="libro", ts_utc, ventana, slug, seg_restantes, btc_px, objetivo, p_up, lock,
  b1_px..b5_px, b1_q..b5_q, o1_px..o5_px, o1_q..o5_q, bid2, ask2, bid10, ask10, prof_b, prof_o, deseq, polvo_bid, polvo_ask, settlement.
  `fila_liquidacion(ts_utc, ventana, slug, settlement) -> dict` (tipo="liquidacion").

- [ ] **Step 1: Escribir pruebas** — `test_limpiar_quita_polvo` (bids [0.65 x0.01, 0.60 x1, 0.55 x500] → [(0.60,1),(0.55,500)]); `test_precio_para` (2 → 0.55; 600 → None); `test_lado_vacio` (offers [] → ask2 vacío, o1_px vacío, deseq = 1.0 si hay bids); `test_polvo_flag` (polvo_bid = 1 cuando el primer bid crudo era < 1 contrato); `test_narrador_vacio` (narr={} → p_up y lock vacíos, la fila igual sale); `test_seg_restantes` (fin=1000_000 ms, ahora=990 s → 10).
- [ ] **Step 2:** `cd /opt/polymarket && venv/bin/python -m pytest tests/test_grabador.py -q` → FAIL (módulo sin funciones).
- [ ] **Step 3:** Implementar las funciones (deseq = (prof_b − prof_o)/(prof_b + prof_o) sobre 5 niveles limpios; vacío si ambos 0).
- [ ] **Step 4:** Mismo comando → PASS.

### Task 2: Bucle, escritura y servicio

**Files:**
- Modify: `/opt/polymarket/grabador.py` (agregar `main()`)
- Create: `/etc/systemd/system/pm-grabador.service` (copia en `/opt/polymarket/pm-grabador.service`)
- Test: `/opt/polymarket/tests/test_grabador.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `escribir(filas: list[dict], dia_utc: str, carpeta: str) -> None` (append gzip, encabezado si el archivo es nuevo); `espera_siguiente(actual: float, ok: bool, buenas: int) -> tuple[float, int]`.

- [ ] **Step 1: Pruebas** — `test_escribir_dos_bloques` (dos llamadas al mismo día → `gzip.open` lee encabezado una vez + 2 filas); `test_escribir_cambio_dia` (otro día → otro archivo); `test_espera` (error: 3→6, 48→60 tope; 5 buenas seguidas → 3).
- [ ] **Step 2:** pytest → FAIL. **Step 3:** implementar `escribir`, `espera_siguiente` y `main()` (bucle: estado Narrador con timeout 3 s, libro por slug con timeout 5 s y User-Agent genérico, filas en memoria y escritura cada 20 filas o 60 s, pendientes de liquidar cada 60 s, resumen por hora en el log). **Step 4:** pytest → PASS.
- [ ] **Step 5: Prueba en vivo 60 s:** `timeout 60 venv/bin/python grabador.py` → el archivo del día existe, `zcat | wc -l` ≥ 20, sin trazas en el log; comprobar en `datos/bot.log` que el bot no muestra errores nuevos en ese minuto.
- [ ] **Step 6: Servicio:** unidad `Type=simple`, `WorkingDirectory=/opt/polymarket`, `ExecStart=/opt/polymarket/venv/bin/python grabador.py`, `Restart=always`, `RestartSec=10`, `Nice=10`; `systemctl daemon-reload && systemctl enable --now pm-grabador`; `systemctl is-active` → active.
- [ ] **Step 7: Guardar copia** del script, pruebas y unidad en el repo opciones (`narrador-opciones/grabador/`) y commit `feat: grabador de datos ML BTC (fase 1)`.
