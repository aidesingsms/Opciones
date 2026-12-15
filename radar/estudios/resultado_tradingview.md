# Salidas del radar — TradingView 3 min, 24-ago a 15-dic-2026 (script Pine con las mismas reglas del radar)
Entrada al cierre de la 2.ª vela (confirmación). R en ATR de la vela de ruptura, con 0.05 ATR de costo por operación.
Una operación a la vez por ticker; salidas con velas de 3 min (si tocan stop y objetivo en la misma vela, cuenta stop).

| Salida | SPY (9) | QQQ (8) | TSLA (17) | NVDA (15) | Total (49) | R/op | Ganan |
|---|---|---|---|---|---|---|---|
| Actual: obj +1.5 / stop −1 ATR desde la ruptura / 30 min | −5.80 | −0.76 | −2.88 | −1.49 | −10.93 | −0.22 | 53 % |
| Vela contraria (stop −1 ATR de protección) | −6.82 | −3.29 | +4.38 | +1.75 | −3.98 | −0.08 | 33 % |
| Stop en extremo de la vela de confirmación + vela contraria | −6.45 | −2.95 | +3.05 | +2.46 | −3.89 | −0.08 | 31 % |
| Igual + objetivo +0.75 ATR | −6.45 | −2.76 | −2.31 | +1.47 | −10.05 | −0.21 | 35 % |
| Stop móvil en la vela anterior | −7.20 | −2.74 | +0.46 | −0.38 | −9.86 | −0.20 | 31 % |
| Obj +1.5, stop a la entrada al ir +0.75 | −5.80 | −1.12 | −2.88 | −1.49 | −11.29 | −0.23 | 51 % |

Por partes (antes / después del 20-oct): actual −0.14 / −0.32 por op; vela contraria −0.09 / −0.07; stop vela conf + contraria −0.13 / −0.02.
Tradier (16 tickers, 25-nov a 15-dic, 26 señales, salidas minuto a minuto): actual −0.05, vela contraria +0.13, stop vela conf + contraria +0.14.
