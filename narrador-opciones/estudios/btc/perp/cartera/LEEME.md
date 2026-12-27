# Buscar otra estrategia para los perpetuos de Kalshi (27-dic-2026) — NINGUNA PASA
Universo: Kalshi tiene 151 perpetuos (108 acciones, 19 cripto, 8 divisas, 6 metales, 6 energía, 3 índices). Spread mediano en días hábiles
0.7–15 pb. Comisión supuesta: nivel 0, 12 pb por lado (medida en BTC; no confirmada para las otras clases).
Historia: ETF equivalentes (Yahoo, 2004–2026), porque los perpetuos existen desde 2026. Datos en /root/analisis_carteras.

1. `cartera_tendencia.py`: regla M 20/60/120 d, sin cambios, en 18 mercados + BTC y ETH. Sin costo +8.2 %/año (Sharpe 0.77, gana al placebo),
   con costo Kalshi −0.6 %/año (solo macro −4.0 %). Los costos se llevan ~9 %/año. NO PASA.
2. `costos_posterior.py` (POSTERIOR, no es prueba): con 12 meses y costo de ETF, +6.9 %/año, Sharpe 0.69.
3. `validar_12m.py`: esa pista congelada en 31 mercados sin tocar: +2.4 %/año, t 1.3, le gana al placebo solo 65 %, peor que siempre LONG
   (+3.3 %), −0.6 % desde 2022; con financiamiento adverso −2.9 %. NO SE CONFIRMA.
   "JUNTOS" incluye los mercados donde se encontró la pista: no es evidencia independiente.
4. `posicionamiento_y_criptos.py`: interés abierto, largos/cortos y agresor contra el retorno a 1/3/7 días (2021-12 a 2026-12), 24 pruebas.
   Lo mayor: muchas cuentas LONG → peor retorno a 3 días (t −2.2), se debilita en la segunda mitad (−201 → −53 pb). Con 24 pruebas eso sale por azar.
   Criptos fuertes contra débiles: Sharpe −0.04 a +0.22, aun con sesgo de supervivencia a favor. NO PASA.
