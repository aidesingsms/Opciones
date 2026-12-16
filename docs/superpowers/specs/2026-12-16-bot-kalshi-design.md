# Bot de Kalshi (BTC 15 min) — diseño

Fecha: 2026-12-16 · Pedido y aprobado por Orlando (dinero real, "mismas condiciones que el de Polymarket",
p con datos de Kalshi) · Estado: aprobado

## Intención

Operar en Kalshi los mercados "BTC price up in next 15 mins?" (serie `KXBTC15M`) con la misma lógica y las mismas
reglas que el bot de Polymarket, pero con la p calculada para cómo liquida Kalshi. Kalshi tiene mucha más liquidez
(miles de contratos por nivel), así que las entradas y el stop deberían llenarse a los precios que se ven.

## Metas

- p propia de Kalshi: modelo v2 del Narrador (σ EWMA λ 0.94 de 60 velas de 1 min, cierre = promedio del último
  minuto, T efectivo = min − 2/3) con el objetivo `floor_strike` que publica Kalshi y el precio en vivo del Narrador
  (Coinbase). Bloqueo: p ≥ 0.80 después del 35 % de la ventana, sin impulso (|mom5| < 0.5 y |mom15| < 0.6 σ).
- Mismas reglas que `bot.toml` de Polymarket: $2 por operación, precio 0.85–0.93 en el libro real (niveles ≥ 1
  contrato), ventaja ≥ 0 sobre la calibración por precio (Wilson z 1.28, banda ±0.025, mínimo 40 llamadas, con la
  sombra del Narrador), deslizamiento +0.02, ≥ 30 s para el cierre, horas bloqueadas 6/15/23 ET, reintento cada 5 s,
  hasta 3 IOC por ventana, pérdida máx. del día $10, freno (20 llenadas < 90 % o −$20 → PARAR).
- Stop real igual al de Polymarket: vende si la pérdida ≥ 30 % (salvo los últimos 180 s) o si la p de Kalshi del lado
  baja de 0.50; IOC `reduce_only` a bid − 0.03; no intenta con < 15 s.
- Registro: cada operación y cada ventana sin orden (motivo) en CSV; por ventana, las compras/ventas a mercado de
  Kalshi (taker SÍ/NO, contratos y $) y el precio de Polymarket del mismo momento.
- Modo `papel` (llenado simulado contra el libro real, comisión estimada) hasta que Orlando pase a `real`.
- Avisos: el seguimiento por Telegram que ya existe suma una sección Kalshi (solo sendMessage).

## Fuera de alcance

- Otros activos o ventanas de 5 min. Cambiar las reglas del bot de Polymarket.

## Anti-metas

- Que la clave privada quede sin cifrar en disco o pase por el chat.
- Que el bot opere con la clave de transferencias: la clave solo lee y opera.
- Dos procesos del bot a la vez.

## Restricciones

- Corre en el servidor del narrador (`/opt/polymarket/kalshi/`), en tmux `kalshi`, con `correr.sh` (gpg + passphrase).
- La API pública de Kalshi da mercado, libro, operaciones y resultado sin clave; las órdenes usan
  `POST /portfolio/events/orders` (V2: `side` bid = SÍ, ask = NO; `price` siempre en términos de SÍ;
  `immediate_or_cancel`; `self_trade_prevention_type` `taker_at_cross`; `reduce_only` para el stop).
- Regla 2 de CLAUDE.md: este código envía órdenes con aprobación explícita de Orlando (16-dic).

## Enfoques

1. Copiar el bloqueo del Narrador de Polymarket y comprar ese lado en Kalshi — simple, pero el objetivo es otro.
2. **p propia de Kalshi (elegido por Orlando):** mismo modelo con el objetivo y la regla de Kalshi.
3. Las dos condiciones a la vez — más filtros, menos entradas; descartado por pedir "datos de Kalshi".

## Decisiones del constructor

- Precio en vivo: el del Narrador (Coinbase, ~1 s) como aproximación del BRTI; se vigila la diferencia entre el
  objetivo que publica Kalshi y el promedio de Coinbase del minuto previo.
- Calibración: la de la sombra del Narrador por banda de precio (misma lógica que Polymarket); a la vez se graba la
  propia de Kalshi para reemplazarla cuando tenga 40+ llamadas por banda.
- Copia del código en el repo `opciones`: `narrador-opciones/kalshi/`.
