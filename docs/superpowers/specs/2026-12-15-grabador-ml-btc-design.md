# Grabador de datos para el modelo BTC (fase 1) — diseño corto

Aprobado por Orlando el 15-dic-2026.

## Para qué
Juntar desde ya los datos que necesitaría un modelo que aprenda de las velas y del libro de Polymarket para decidir
entradas y stop del bot BTC. En ~2 semanas se entrena y se prueba en sombra (fase 2). Esta fase no toca la operación.

## Objetivos / no objetivos / anti-objetivos
- Objetivo: grabar cada ~3 s el libro real (sin polvo) de los mercados BTC 5m y 15m activos, el precio BTC y el Narrador,
  más la liquidación de cada ventana. Archivo diario comprimido.
- No objetivo: entrenar modelos, cambiar señales, cambiar el bot. Las velas 1m se bajan de Coinbase al entrenar.
- Anti-objetivo: que el grabador frene al bot o al Narrador (429 de Polymarket, CPU, disco), que use llaves o envíe órdenes.

## Restricciones
- Servidor narrador (2.25.89.216), /opt/polymarket, venv existente. Sin llaves: endpoints públicos de api.polymarket.us.
- Gateway público da 429 (Cloudflare 1015): usar api.polymarket.us; si 429/error, esperar y bajar el ritmo.
- Regla 2 de CLAUDE.md: no envía órdenes. Solo lectura.

## Enfoques considerados
1. **Grabador aparte (elegido):** servicio systemd nuevo `pm-grabador`, independiente del bot y del Narrador.
2. Dentro de pm-sombra: menos piezas, pero carga al servicio de señales y comparte el límite de Polymarket.
3. Dentro del bot: solo graba con señal (sesgo) y cada cambio pide passphrase.

## Diseño
- `/opt/polymarket/grabador.py`, servicio `pm-grabador` (Restart=always).
- Cada 3 s: estado del Narrador (`127.0.0.1:8500/oficina/narrador/api/estado?activo=BTC`) da slug, p_up, lock, fin de
  cada ventana (5 y 15). Para cada slug: `GET https://api.polymarket.us/v1/markets/{slug}/book`.
- Fila: ts_utc, ventana, slug, seg_restantes, btc_px (Narrador), objetivo, p_up, lock, 5 niveles bids/offers sin polvo
  (px y qty, niveles < 1 contrato fuera), bid/ask real para 2 y 10 contratos, profundidad total bids/offers en 5 niveles,
  desequilibrio = (qb - qo)/(qb + qo), polvo_bid/polvo_ask (si el mejor nivel era polvo), stats del libro si vienen.
- Al cambiar de slug, anota la ventana vieja como pendiente; cada 60 s pide `/v1/markets/{slug}/settlement` de las
  pendientes y escribe una fila tipo "liquidacion" con el settlement.
- Archivo `datos/ml/AAAA-MM-DD.csv.gz` (fecha UTC), append por fila con gzip (un miembro por bloque de ~20 filas).
- 429 o error: duplica la espera (3 → 6 → 12 → máx. 60 s) y vuelve a 3 s tras 5 lecturas buenas. Log en
  `datos/ml/grabador.log` solo con errores y un resumen por hora.

## Lo que queda al constructor
Formato exacto de columnas, tamaño de bloque gzip, nombres internos. Prueba local con un libro simulado antes de instalar.
