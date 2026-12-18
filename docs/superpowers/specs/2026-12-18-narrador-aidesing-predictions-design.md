# Página del Narrador: "Aidesing Bitcoin Predictions" · rayo de giro · entradas grandes · niveles

Fecha: 18-dic-2026 · Pedido de Orlando · Aprobado por Orlando ("tu decisión de diseño es perfecta")

## Para qué
Que con un vistazo a la página del Narrador (servidor narrador, `/opt/polymarket/aidesing.html`, servida en
`/oficina/narrador/`) Orlando vea al instante cuándo el mercado cambia de lado, si entra dinero grande y dónde están
los niveles importantes, para juzgar las señales de los bots de Polymarket y Kalshi.

## Qué se construye
1. **Nombre**: título de pestaña y cabecera "AIDESING BITCOIN PREDICTIONS"; subtítulo "POLYMARKET · KALSHI · BTC 5M · 15M".
2. **Rayo de giro (opción B)**: cuando la probabilidad del Narrador de la ventana de 15 min pasa de un lado fuerte
   (≥ 70 %) al contrario (≤ 30 %, o al revés), aparece un rayo animado de 1–2 s sobre el gráfico: verde si gira al alza,
   rojo si gira a la baja. Se anota en "Eventos de hoy" como "GIRO ↑ / GIRO ↓".
3. **Entradas grandes**: si en Crypto.com entra una compra o venta grande (≥ 2 BTC del mismo lado en pocos segundos),
   aviso "🐋 COMPRA GRANDE x BTC · $y · empuje alcista" (o venta / bajista), marca en la vela y línea en eventos.
4. **Niveles**: además de soporte/resistencia de 1 min, líneas de soporte y resistencia de 15 min y 1 h (más gruesas,
   con etiqueta) y un punto en cada rebote (el precio toca un nivel y se aleja).

## Objetivos / no objetivos
- Solo muestra información. **No cambia reglas ni órdenes de ningún bot** (regla 2 del proyecto).
- No es una alerta por Telegram (solo la página). No agrega voz nueva.
- Anti-objetivo: que el rayo o los avisos salten tanto que se vuelvan ruido.

## Restricciones
- La página se lee fresca en cada visita: cambiar `aidesing.html` no requiere reiniciar pm-sombra.
- Datos disponibles hoy en `/oficina/narrador/api/estado`: `px`, `velas` (1 min, 300), `trades` (precio, volumen BTC,
  lado), `ventanas` (p_up, objetivo, lock), `eventos`, `tendencia`; `/api/velas` para 1h/4h/día.
- Respaldo con fecha antes de editar; copia en el repo.

## Enfoques
- **A (rayo al cruzar el objetivo)**: demasiado frecuente cuando el precio zigzaguea. Descartado.
- **B (giro fuerte de la probabilidad)**: pocas veces, solo giros importantes. **Elegido.**
- **C (cambio de tendencia de 1 h)**: muy pocas veces al día; no avisa a tiempo para ventanas de 15 min. Descartado.
- Todo se calcula en el navegador con los datos que ya entrega la API (sin tocar el servicio pm-sombra).

## Decisiones del constructor (ajustables)
- Umbral de "entrada grande": ≥ 2 BTC del mismo lado sumados en 5 s (configurable en una constante).
- Niveles de 15 min / 1 h: máximos y mínimos de giro (pivotes) de las velas de 15 min y 1 h; se muestran los 2 más cercanos
  arriba y abajo del precio.
- Rebote: el mínimo (o máximo) de una vela de 1 min toca el nivel (±0.03 %) y la vela cierra alejándose.
- El rayo no se repite más de una vez por ventana por lado.
