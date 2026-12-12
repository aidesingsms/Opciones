# Contexto de mercado para la señal BTC del Narrador: fase 1 (12-dic-2026)

Pregunta: ¿estructura, BOS/CHoCH, order blocks, barridas, flujo o momentum suben el acierto de la señal 5m/15m?

## Cómo se probó
- 180 días de velas de 1 min de BTC-USD en Coinbase (`bajar_velas.py`), del 15-jun al 12-dic-2026.
- `simular.py` reconstruye 68.350 ventanas. Simula el bloqueo de sombra.py: p ≥ 0.80 después del 35 %, con cruce
  dentro del minuto. Guarda el contexto al bloquear y al inicio de la ventana, usando solo velas ya cerradas
  (`test_contexto.py` lo verifica).
- Acierto simulado frente al real (5–12 dic): 5m 86,9 % frente a 89,5 %; 15m 84,7 % frente a 85,1 %.
- `analizar.py` mide cada concepto a favor o en contra de la llamada en 3 tramos de 60 días. Además entrena un modelo
  combinado con los primeros 120 días y lo prueba en los últimos 60. Salida completa en `resultado_fase1.txt`.

## Resultados
1. **Estructura, BOS, CHoCH y OB (1m/5m/15m) no suben el acierto.** A favor o en contra cambia ≤ 1,5 puntos y
   no se repite entre tramos. Al combinar todo, la prueba fuera de muestra no mejora (log-loss 0,4071 frente a
   0,4068 en 5m; en 15m empeora).
2. **Al inicio de la ventana, la estructura no adivina la dirección**: 47–49 %, un leve retroceso a la media.
   Solo las **barridas de liquidez** dan algo: 53 % en 5m y 15m (más de 13 mil casos). Es real pero pequeño.
3. **Lo que sí sirve: si la señal llega tras un impulso.** Cuando el 0.80 se alcanza tras un movimiento fuerte, se
   acierta menos, en los 3 tramos:
   - 5m: |mom_15| < 0,3 da 88,8 %; |mom_15| > 1,5 da 82,6 %.
   - Filtro "sin impulso" (|mom_5| < 0,5 y |mom_15| < 0,6): 5m 88,9 % frente a 85,4 % (pasa el 43 %);
     15m 88,4 % frente a 85,6 %.
4. **Minuto del bloqueo**: en 5m el minuto 1 da 84,5 % y los minutos 3–4 ~90 %. En 15m, desde el minuto 12 da 90–92 %.

## Límites
- No hay precios históricos de Polymarket: esto mide acierto, no ganancia. El mercado puede cobrar ya ese acierto extra.
- Los big walls (libro de órdenes) no tienen historia: hay que grabarlos en vivo (fase 2).

## Aplicado: impulso v1 (12-dic-2026, aprobado por Orlando)
`probar_filtro.py`: con impulso, esperar a que se calme gana a saltar la ventana. 5m: 88,8 % con el 59 % de las señales
(saltando, 88,9 % con el 43 %). 15m: 88,9 % con el 73 % (saltando, 88,4 % con el 39 %). Se instaló "esperar" con
`../parche_impulso.py` en el servidor narrador: sombra.py y aidesing.html, respaldos `*.bak-impulso-20261212-120504`.
Columnas nuevas en sombra.csv: `mom_5`, `mom_15`, `espera_impulso` (lado que esperó; en filas P permite ver qué habría pasado).
