# Escalera de límites y desequilibrio del libro — Polymarket US, BTC 5m/15m (26-dic-2026)

Datos: pm-grabador, 15–26 dic, libro cada ~3 s (con huecos). Muestra 1: ventanas casi sin huecos (576 de 5m, 19 de 15m).
Muestra 2, independiente: ventanas con huecos (817 y 900). Correr: `escalera_y_desequilibrio.py`, `validar.py` y
`retraso.py` desde una carpeta que tenga los datos en `ml/`.

- **Escalera 1¢–99¢ en ambos lados, mantener hasta el final: NO pasa.** 5m: −4.5 a −6.6 US$ por ventana con 1 contrato por
  centavo, según el supuesto de llenado y la muestra; 15m: −3.7 a −5.6. Ningún día positivo.
  Control con mercado justo simulado: leer cada 3 s cuesta por sí solo −1.6 a −3.4¢/contrato; lo real da −4.3 a −13¢.
  Límites: no se ven los llenados entre lecturas ni los reembolsos a makers.
- **Desequilibrio |d| ≥ 0.3 como entrada: NO pasa.** Positivo a 180–195 s del final (+5 a +6¢, t≈2), pero ≈0 a 210 s y
  negativo a 165 y 150 s: es lo esperable por azar al mirar varios momentos. En 15m, nada (muestra 2).
- **Desequilibrio como filtro de la señal 0.85–0.93: sin diferencia** (a favor +0.3¢ n=36; en contra +0.4¢ n=110).

Repetir solo el momento 180–195 s con datos posteriores al 26-dic, sin cambiar la regla.
