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
