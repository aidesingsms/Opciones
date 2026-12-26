# Perpetuo BTC de Kalshi, fase 2 (26-dic-2026)
Costos nivel 0: maker 2 pb, taker 12 pb por lado (+3 pb de deslizamiento en los estudios diarios), funding 1 pb/8 h.
1. `segundos.py` (508 mil segundos, 20–26 dic): Coinbase y BRTI NO adelantan al perpetuo de forma aprovechable (< 1 pb a 1–60 s;
   lo mayor, 10 pb de rebote tras un salto de 80 pb, no paga 24 pb y son pocos casos). Orden límite: bruto −1 pb (−2 a −4 con la señal
   de Coinbase), antes de 4 pb de comisión. DESCARTADO.
2. `kalshi_confluencia_26dic.py`: confluencia 4 h +10.1 %/año BTC, +8.7 % ETH; todo taker +4.8/+4.9 %.
3. `tendencia_diaria.py`: conjunto Donchian (D) y conjunto de momentum 20/60/120 d (M), fijados antes de ver resultados.
   M LONG y SHORT: BTC +11.9 %/año, Sharpe 0.63, caída −25 %; ETH +8.2 %/año, Sharpe 0.48, caída −32 %. Gana al placebo 99 % / 94 %.
4. `robustez_m.py`: positiva en todos los plazos vecinos de tres (+3 a +15 %), en todas las horas de corte (+8 a +18 %) y con doble costo;
   con un día de retraso baja a +6 % en BTC. Sin los 10 mejores días de ~1,750: −1 % / −4 %. t = 1.3–1.4 (NO significativo).
   Un año cualquiera: 29 % de años perdedores. BTC estuvo 995 días bajo su máximo.
Veredicto: M queda como CANDIDATA para papel, no para dinero real. Sin aprobar ni construir nada todavía.
Datos: /root/analisis_perp_btc (velas_1h_26dic.csv, velas_1h_eth_26dic.csv, seg/).
5. `gatillos_lento.py` (26-dic, pedido de Orlando): lógica de los gatillos del motor en velas de 1 h y 4 h, 5 años, costos Kalshi,
   niveles de día/semana/mes. NO PASA en ninguna de las 8 versiones de BTC (R bruto −0.01 a +0.05; neto −0.12 a −0.25) ni en las 8 de ETH
   (neto −0.03 a −0.18). Bruto ≈ 0 = igual que dirección al azar: el problema es la señal, no solo la comisión. A+B tampoco ayuda.
   Límite: sin GEX, delta de agresores ni ORB; la salida se mide con las velas de la propia versión (stop primero).
6. `ideas_red.py` (26-dic): ideas publicadas, una sola versión de cada una. NINGUNA pasa en BTC y ETH con costo de tomar precio:
   21–23 UTC (bruto 4 pb/op), máximo de 10 días (+6.7 % con límite, −2.4 % tomando), mínimo de 10 días, bolsa cerrada, fin de semana (2),
   caída ≥ 3 % en 1 h (+3 % BTC, −10 % ETH; los umbrales vecinos dan negativo), primera media hora → última (bruto < 0).
7. `funding_kalshi.py`: SHORT en el perpetuo + BTC al contado (sin dirección). Funding de BTC +8.5 %/año desde el 3-jun pero +2.2 % en los
   últimos 30 días y +0.6 % en 7; neto ≈ +5.7 %/año sobre el dinero total en 205 días, hoy ≈ +1.5 %. No compensa ahora; vigilar.
