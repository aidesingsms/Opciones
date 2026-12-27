# Aidesing Momentum Scalper (propuesta de Orlando, 27-dic-2026) — NO PASA
Tendencia 15m (EMA 20/50 + estructura) → ruptura 5m de 20 velas con volumen > 1.5x → retesteo 1m en 5 min → agresor y libro → 2:1 NETO.
Reglas fijadas antes de ver resultados. Datos: BTCUSDT futuros Binance 1m, ene-2023 a 25-dic-2026 (velas + volumen comprador agresivo),
profundidad del libro (foto cada ~30 s, banda ±0.2 % desde 2026 / ±1 % antes). Datos en /root/analisis_scalper.
- `scalper.py` → `resultado_scalper.txt`; `libro_y_controles.py` → `resultado_libro.txt`.
- Regla: 2,045 operaciones, bruto +0.3 ± 0.8 pb (espejo, dirección contraria: −0.2). Neto −24.7 pb con Kalshi nivel 0 (R −0.68), −11.7 pb con
  el costo de ejemplo de 12.5 pb. Negativa los 4 años, LONG y SHORT.
- Volumen, medias, estructura, 28 d, agresor, espacio, stop mínimo 0.25 %: ninguno sube el bruto de forma apreciable.
- Libro persistente + agresor a favor: −6.1 ± 1.7 pb brutos (n 86), peor que sin filtro.
- Control con trampa (mira el futuro): +37 pb brutos → el banco sí detecta ventajas.
Límites: precio de Binance, no de Kalshi; el libro es por bandas, no los 5 niveles por segundo; no se probó desequilibrio en segundos.
