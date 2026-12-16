# Bot de Kalshi (BTC 15 min) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un bot que opera KXBTC15M en Kalshi con la p del modelo del Narrador calculada sobre el objetivo de Kalshi y las mismas reglas, límites y stop que el bot de Polymarket; arranca en papel.

**Architecture:** En el servidor del narrador, `/opt/polymarket/kalshi/`: `modelo.py` (p y bloqueo, puro), `mercado.py` (lectura pública de Kalshi y armado de órdenes, puro + HTTP), `kalshi_api.py` (firma, ya existe), `bot_kalshi.py` (lazo, riesgo, CSV, stop, liquidación), `kalshi.toml` (se relee en cada vuelta). Copia en el repo `opciones` en `narrador-opciones/kalshi/`.

**Tech Stack:** Python 3 (venv propio con `cryptography`), stdlib (urllib, csv, json, tomllib, unittest), gpg para la clave.

**Spec:** `docs/superpowers/specs/2026-12-16-bot-kalshi-design.md`

## Global Constraints

- Mismos valores que `/opt/polymarket/bot/bot.toml` hoy: usd_por_op 2.0, perdida_max_dia 10.0, precio_min 0.85, precio_max 0.93, ventaja_min 0.0, deslizamiento 0.02, seg_min_restantes 30, calib (z 1.28, banda 0.025, mínimo 40, modo precio), comision_pct 0.015, horas_bloqueadas [6, 15, 23], freno 20 / 0.90 / 20.0, reintento 5 s, máx. 3 IOC por ventana, stop real 0.30 / p 0.50 / desliz 0.03 / 15 s / sin pérdida% en los últimos 180 s.
- Bloqueo: p ≥ 0.80 tras el 35 % de la ventana y sin impulso (0.5 / 0.6 σ); una vez bloqueada, el lado no cambia.
- Libro sin polvo: solo niveles ≥ 1 contrato. Orden V2: `side` bid = SÍ, ask = NO; `price` en términos de SÍ.
- Solo `modo = "real"` envía órdenes; `papel` simula contra el libro real. Archivo `PARAR` en `/opt/polymarket/kalshi/` detiene entradas.
- La clave se descifra solo en memoria con `correr.sh`; nada imprime la clave.

## Review Focus

1. Kalshi no tiene mercado abierto o el siguiente aún no existe → el bot espera sin errores (Task 3, `test_sin_mercado`).
2. Estado del Narrador viejo (> 10 s) → no bloquea ni opera (Task 1, `test_estado_viejo`).
3. Lado NO: comprar NO a 0.88 debe mandar `side ask` con `price 0.12 − 0.02` en SÍ y costar ≈ 0.88 por contrato (Task 2, `test_orden_no`).
4. Stop de una posición NO: vender = `side bid` `reduce_only` a `1 − (no_bid − 0.03)` (Task 2, `test_stop_no`).
5. Reinicio del bot con una operación abierta → la retoma del CSV para el stop y la liquidación (Task 3, `test_retoma_abiertas`).

---

### Task 1: `modelo.py` — p de Kalshi y bloqueo
- Produces: `prob_up(px, objetivo, velas, ms_restantes) -> float`, `impulso(velas) -> (m5, m15, fuerte)`, `class Bloqueo` con `actualizar(ticker, inicio_ms, fin_ms, p_up, impulso_fuerte, ahora_ms) -> dict | None` (devuelve `{"lado","p","t"}` al bloquear y lo mantiene).
- Tests: `test_p_simetrica` (px = objetivo → 0.5; px > objetivo → > 0.5), `test_minutos_efectivos` (90 s → 0.8333; 30 s → 0.0417), `test_bloquea_tarde` (p 0.85 al 30 % → None; al 40 % → UP), `test_impulso_espera`, `test_estado_viejo`.

### Task 2: `mercado.py` — Kalshi público y órdenes
- Produces: `mercado_actual(ahora) -> dict | None` (`ticker, objetivo, inicio_ms, fin_ms, estado`), `libro(ticker) -> dict` (`yes_bid, yes_ask, no_bid, no_ask` sin polvo y profundidad), `flujo(ticker, desde_ms) -> dict` (`si_n, no_n, si_usd, no_usd, n`), `resultado(ticker) -> 'yes'|'no'|None`; puras: `libro_desde_json`, `flujo_desde_json`, `orden_compra(lado, libro, desliz) -> (side, price, px_lado)`, `orden_venta(lado, libro, desliz) -> (side, price, px_lado)`, `cantidad(usd, px_lado) -> float` (2 decimales, mínimo 1).
- Tests: `test_libro_sin_polvo`, `test_flujo_taker`, `test_orden_si`, `test_orden_no`, `test_stop_si`, `test_stop_no`, `test_cantidad`.

### Task 3: `bot_kalshi.py` — lazo, riesgo, CSV, stop, liquidación
- Reusa la calibración por precio de la sombra (`/opt/polymarket/datos/sombra.csv`) con las mismas funciones que `bot_pm.py`.
- CSV `datos/kalshi_operaciones.csv` (columnas de `bot_operaciones.csv` + `p_kalshi, objetivo_kalshi, objetivo_pm, precio_pm, flujo_si_usd, flujo_no_usd`), `datos/kalshi_stop.json`, `datos/kalshi_estado.json`, log `datos/kalshi.log`.
- Tests: `test_sin_mercado`, `test_retoma_abiertas`, `test_pnl_dia`, `test_freno`, `test_decidir_stop`.

### Task 4: Arranque en papel
- tmux `kalshi`: `/opt/polymarket/kalshi/correr.sh bot_kalshi.py` (en papel no hace falta la clave: `correr_papel.sh` sin gpg). Verificar en `kalshi.log` una ventana revisada y el latido.

### Task 5: Seguimiento por Telegram
- `ops/seguimiento/recolectar_narrador.py` y `seguimiento_btc.py`: sección Kalshi (llenadas, acierto, PnL, modo) en alerta y diario; prueba con `seguimiento_btc.py prueba`.
