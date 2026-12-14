# BTC en perpetuos (long/short): estudio del 14-dic-2026

Pregunta de Orlando: ¿la señal sube/baja del Narrador o los gatillos del motor sirven para operar BTC long/short apalancado?

1. `movimiento.py` (datos de la sombra, pm_precios 12-14 dic): después del bloqueo del Narrador, BTC se mueve a favor
   ~50 % de las veces y en promedio ≈0 pb. La señal predice "se queda del lado del objetivo", no "sigue moviéndose".
   No sirve para perpetuos. Resultado: `resultado_movimiento.txt`.
2. `estrategias.py` (velas 1 h de Coinbase, oct-2021 a dic-2026, bajadas con `bajar_1h.py 1900 velas_1h.csv`;
   costo 0.06 %/lado + funding 0.01 %/8 h): gatillo swing 4 h (adaptación simplificada del BTC SWING del panel),
   momentum 20/30/60 d, ruptura Donchian 20/10 y mantener long. Ninguna pasa: el gatillo swing da R medio ≈0
   (31 % ganan); el mejor es momentum 30 d solo long (+8 %/año, caída máx −49 %, 2022 −42 %). Resultado: `resultado_estrategias.txt`.

Conclusión: no hay base para un bot de perpetuos. La ventaja medida está en los mercados binarios sube/baja (Polymarket/Kalshi).

3. `motor_btc.py` (14-dic): réplica del motor de gatillos de opciones (niveles clave, plan entrada/parcial/final/stop,
   VWAP, vela fuerte, volumen, media 15 min, ruptura/retesteo, FALLIDA, 30 velas) sobre BTC, sin GEX ni delta.
   180 días en 3 y 15 min y validación en 15 min dic-2023 a jun-2026: R bruto −0.03 a +0.02 (igual que dirección al azar);
   ~60 % sale FALLIDA; el costo pesa 0.06–0.43 R. Ningún filtro (sesión, lado, A+B) pasa.
   `fade_btc.py` (entrar al revés en la ruptura fallida): +0.11 R bruto en 15 min en los 180 días, pero +0.01 en la
   validación de 2.5 años → era azar. Resultado completo: `resultado_motor_btc.txt`.

4. `formula.py` (14-dic): la "fórmula" EMA 200 D + ADX/Hurst + maker + parcial con trailing ATR, con dos entradas
   (ruptura de 20 velas, retroceso a la EMA 20). 1 h (5 años), 15 min (2.5 años), 5 min (1.5 años): R bruto −0.10 a +0.10,
   sin superar a la dirección al azar; ADX no mejora y Hurst reduce casos sin mejorar. Nada pasa ni con costo maker.
   Resultado: `resultado_formula.txt`.
