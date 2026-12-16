# Narrador estilo Quantiva (Academy + panel) — diseño

Fecha: 2026-12-16 · Pedido de Orlando · Estado: borrador para aprobar

## Intención

Orlando quiere que el Narrador de CallPut Academy se sienta como quantiva.live: un narrador
en directo que lee el mercado en voz alta, con capas de flujo, eventos y liquidez, avisos,
noticias, agenda y un juego "¿sube o baja?". El objetivo es que la comunidad
tenga algo vivo que enseña y engancha. Además, en su panel personal, el flujo debe salir de
Webull (dato real), no estimado.

## Metas

- Etapa 1: pestañas Te cuento / Avisos / Noticias / Agenda; menú Modos (Fácil, Flujo,
  Niveles); herramienta Medir distancia; "lo último que he dicho" con hora.
- Etapa 2: capas de flujo para acciones: delta por vela, operaciones grandes en círculos,
  ráfagas a mercado, absorción, zonas de volumen (HVN/POC de 24 h y POC no visitados),
  desequilibrio y footprint propio.
- Etapa 3: "Bitcoin en vivo" con flujo y libro reales de Coinbase (delta, ráfagas, muros,
  muros retirados), y juego "¿sube o baja?" con ranking y "el mono" como referencia.

## Fuera de alcance

- Chat "pregúntame" con IA (Orlando lo dejó para después).
- Oro / US100 / otros mercados de Quantiva.
- Cualquier orden a brokers (regla 2): todo es lectura y aviso.

## Anti-metas (sería un fracaso aunque funcione)

- Mostrar como "real" un dato estimado: en Academy (Tradier) toda capa de flujo dice
  "estimado". El dato real de Webull solo se ve en el panel de Orlando.
- Mostrar datos de Webull a suscriptores (licencia de uso personal).
- Llenar la pantalla: cada capa está apagada por defecto salvo las del modo elegido.
- Reiniciar app/motor/Vigía en horario de mercado (regla 7).
- Copiar el aspecto, textos o marca de Quantiva: tomamos las ideas, no el diseño.

## Lo que hay hoy (encontrado)

- El Narrador es un solo `narrador-opciones/app/index.html` (1,908 líneas, D3), servido
  fresco. El panel lo usa con Webull; `comunidad/app/servidor.py` lo sirve en Academy con un
  conector Tradier (`tshim.js`) y reemplazos de texto; `window.ACADEMIA` activa lo propio de
  Academy. Los cambios se hacen con scripts `parche_*.py` (respaldo + marca de versión).
- Ya tiene: S/R 5/15m, VWAP, zero gamma y muros call/put de la cadena, barra
  compra/venta de la cinta Webull ("muestra"), entradas grandes, narración con voz
  (speechSynthesis), avisos de 15m, simulador, radar, Kronos.
- Webull (`datos:8000/tool`): `get_stock_tick` da hasta 1,000 operaciones por llamada con
  lado (B, S, N, G, L) — ~1 min de SPY al cierre. `get_stock_quotes` solo profundidad 1
  (sin libro de acciones). `get_stock_footprint` pide suscripción paga (no la usamos:
  el footprint se calcula con los ticks). `get_fear_and_greed`, `get_macroeconomic_calendar`
  y noticias existen. El stream de `datos` se puede colgar (visto el 15-dic).
- Tradier: precio, velas y time & sales sin lado → lado estimado (regla del tick).
- Servicio `noticias` (puerto 8200) ya resume noticias en español.

## Enfoques considerados

1. **Calcular todo en el navegador** con ticks pedidos al abrir la página. Simple, pero
   1,000 ticks ≈ 1 min de SPY: sin historia para delta por vela, POC ni footprint, y cada
   pestaña abierta multiplica las llamadas a Webull/Tradier.
2. **Servicio nuevo `flujo` que graba y agrega (elegido).** Un contenedor aparte lee ticks
   de Webull para una lista corta de tickers cada pocos segundos en horario, guarda
   agregados por vela de 1 min (compra/venta/neutro por precio, operaciones grandes,
   ráfagas) en SQLite y los sirve por API. El panel lee el dato real; Academy recibe solo
   capas derivadas de Tradier marcadas "estimado". Un solo lector por ticker, historia
   completa del día, y Bitcoin (Coinbase WebSocket público) en el mismo servicio.
3. **Pagar footprint/L2 a Webull o a un proveedor.** Dato mejor y libro de acciones, pero
   costo mensual y, para Academy, licencia comercial. Se deja como mejora futura.

Se elige 2: es como `radar` y `simulador` (servicio aparte, lectura, sin tocar motor/Vigía).

## Diseño

### Etapa 1 — interfaz (solo `index.html`, sin reinicios)
- Bajo la gráfica, pestañas: **Te cuento** (historial de narraciones con hora, la última
  arriba; la voz sigue igual), **Avisos** (avisos ya existentes + movimientos grandes),
  **Noticias** (servicio `noticias` en el panel; en Academy, ruta nueva de `comunidad` que
  reenvía solo los titulares resumidos), **Agenda** (calendario macro de Webull del día y
  la semana, guardado en caché por el servicio `flujo` para no exponer Webull).
- Menú **Modos**: Fácil (velas + niveles + muros GEX), Flujo (delta + grandes + ráfagas),
  Niveles (HVN/POC/VWAP). Recordado en `localStorage`.
- **Medir distancia**: clic en dos precios → diferencia en $, %, ATR de 5m.
- Indicador **miedo y codicia** (Webull) en la cabecera.

### Etapa 2 — servicio `flujo` + capas de acciones
- Proyecto docker aparte `-p flujo`, red `opciones_default`, Python sin dependencias
  pesadas. Tickers por config (`flujo/datos/config.toml`, por defecto SPY, QQQ, IWM y el
  ticker que esté mirando el panel). Horario 9:30–16:00 ET (pre/post opcional).
- Cada 3–5 s por ticker: `get_stock_tick` (hasta 1,000), descarta ya vistos por
  `time+price+volume`, agrega por minuto y por nivel de precio (redondeo según precio).
  Lados: B = compra, S = venta, N = neutro; G/L se investigan en la implementación y
  se documentan (si no se aclaran, cuentan como neutro).
- Detecta y guarda: **grandes** (≥ umbral en $ por ticker), **ráfagas** (volumen agresor
  de 10 s ≥ k × media), **absorción** (mucho volumen agresor de un lado y el precio
  no avanza ≥ x ticks), **desequilibrio** (3+ niveles seguidos con un lado ≥ 3× el otro).
- API: `/api/flujo?tk=&desde=` (velas con delta y niveles), `/api/eventos?tk=`,
  `/api/perfil?tk=` (HVN 24 h, POC por día, POC no visitados), `/api/agenda`,
  `/api/miedo`. Solo el panel/oficina pueden leerla con datos Webull.
- Academy: las mismas capas, calculadas en el navegador con time & sales de Tradier del
  usuario (lado por regla del tick), rotuladas "estimado". Sin datos de Webull.
- Capas en la gráfica: delta por vela (barras bajo el precio), círculos de grandes,
  marcas de ráfaga/absorción, bandas HVN, líneas POC no visitados, footprint al hacer zoom
  (texto compra×venta por nivel cuando las velas son anchas).

### Etapa 3 — Bitcoin en vivo y juego
- El servicio `flujo` se suscribe al WebSocket público de Coinbase (`matches` y
  `level2_batch` de BTC-USD) sin claves: delta, grandes, ráfagas, muros del libro y
  **muros retirados** (nivel grande que desaparece sin operarse). Estos datos son
  públicos: se pueden mostrar en Academy.
- Ticker "BTC" en el Narrador (panel y Academy) con esas capas.
- **Juego ¿sube o baja?**: rondas fijas (p. ej. 9:30 y 13:00 ET, cierre 1 h después) para
  SPY y BTC. El usuario elige; se compara con el Narrador, con "el mono" (moneda al aire
  con las mismas reglas) y, si se quiere, con 1–3 IAs consultadas por API con tope
  diario de costo. Ranking por usuario de Discord en Academy. Base en `flujo/datos`.

## Restricciones

- Reglas del proyecto: 2 (sin órdenes), 3 (Telegram solo sendMessage; esta función no
  usa Telegram), 4 (bases ajenas en solo lectura), 5 (sin leer .env), 6, 7, 8, 9.
- Cambios a `comunidad` y `oficina` (rutas nuevas) piden reinicio: fuera de horario y
  con aprobación. `index.html` se lee fresco.
- Webull: no saturar `datos` (una sola fuente de lectura de ticks; respetar el ritmo de
  `radar`, que ya pide velas cada minuto).

## Lo que queda al constructor

- Umbrales exactos (grandes, ráfaga, absorción, redondeo de niveles) con un día de ticks.
- Significado de los lados G y L de Webull.
- Dibujo exacto de cada capa dentro del estilo actual del Narrador.
- Pruebas: agregación, detección de eventos y deduplicación con ticks grabados (pytest).
