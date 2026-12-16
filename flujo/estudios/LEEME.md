# Lados G y L de Webull (get_stock_tick) — 16-dic-2026, 9:40–9:50 ET, SPY

Script: `lados_gl.py SPY 10` (solo lectura). Cada operación de los últimos 5 s contra el bid/ask del momento (depth 1, cada ~2 s).

| Lado | n | en el ask o más | en el bid o menos | en medio |
|---|---|---|---|---|
| B | 1,339 | 48 % | 34 % | 19 % |
| G | 647 | **84 %** | 10 % | 7 % |
| L | 602 | 19 % | **62 %** | 19 % |
| N | 7,820 | 39 % | 34 % | 27 % |
| S | 3,203 | 31 % | 52 % | 18 % |

- La medición tiene ruido (cotización cada 2 s): ni B (48 % en el ask) ni S (52 % en el bid) llegan al 80 %.
- G se comporta como compra, incluso más que B. L se comporta como venta, más que S.
- Regla del plan (≥ 80 %): G = 1; L queda en 0 (62 %). Comparado con B/S, L = −1 sería lo coherente.
- N (la mayoría del volumen) sale repartido: sigue como neutro.
