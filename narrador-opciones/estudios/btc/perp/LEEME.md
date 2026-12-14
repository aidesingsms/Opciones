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

5. `confluencia.py` (14-dic, código que pasó Orlando; solo se cambió el User-Agent que se hacía pasar por Google):
   4 h, EMA 200 D, régimen ADX/ER/Hurst, ruptura en TENDENCIA y reversión en RANGO, SL 1.5 ATR, 50 % en 3 ATR,
   trailing 1 ATR, riesgo 1.5 % por operación con nocional ≤2×. **Primera que pasa**: +32 % en su ventana
   (ago-2025 a dic-2026, BTC −61 %), +79 % en nov-2021 a ago-2025 que no vio, positiva cada año 2022-2026,
   estable con parámetros vecinos. Completo 5 años: +133 % maker, ≈+92 % con taker y funding; caída máx ≈ −18 %.
   Ojo: con dirección al azar y las mismas salidas da +58 % (mediana): buena parte de la ventaja está en la salida.
   Lo que aporta es la TENDENCIA (el RANGO ≈ 0). Siguiente paso: sombra en papel. Necesita venv con pandas
   (`python3 -m venv venv && venv/bin/pip install numpy pandas requests`). Resultado: `resultado_confluencia.txt`.

6. Auditoría (14-dic, `confluencia_v2.py`, `auditoria.py`, `candidatos.py`): salidas resueltas con velas de 1 h (no cambia
   nada: el original no tenía sesgo de orden), costos realistas (stops taker + deslizamiento 0.03 %, funding):
   BTC +13.4 %/año, caída −20 %; ETH (otro activo, sin tocar nada) +12.0 %/año, caída −23 %. Le gana al azar 93 % (BTC)
   y 83 % (ETH). Sensible al inicio de la vela de 4 h: 9–13 %/año según desfase. El RANGO no aporta; el filtro
   macro sí (sin él cae a la mitad); SHORT aporta poco en BTC. Monte Carlo (riesgo 1.5 %): caída mediana −21 %,
   peor 5 % −35 %; 23 % de probabilidad de año perdedor; hubo 586 días bajo el máximo. Candidato C (solo tendencia,
   régimen solo ER) mejora en BTC y ETH pero salió de mirar los datos: correrlo en papel junto a la original.
   Resultado: `resultado_auditoria.txt`.

7. Otras estrategias (14-dic): `funding_estrategias.py` (funding horario de Deribit 2020-2026, `bajar_funding.py`):
   carry long spot + short perpetuo +6 %/año con caída < 1 % (con filtro), pero se apaga: ~+4 % 2025, ~+1 % 2026.
   Contrarian a funding extremo: sin ventaja. `squeeze.py` (ruptura tras compresión, mismas salidas): +5–6 %/año,
   inestable, peor que la confluencia. `cartera.py`: confluencia en SOL pierde (−4 %/año, caída −48 %): no sirve en
   todas las monedas. BTC+ETH en partes iguales: mismo retorno que BTC solo y menos caída (original −13 %, C −10 %),
   Sharpe ~1.0–1.3, todos los años completos positivos. Resultado: `resultado_otras.txt`.
