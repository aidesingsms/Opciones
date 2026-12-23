# Rueda en papel (aprobada por Orlando el 22-dic-2026, "dale", US$5,000)

**Para qué:** probar la rueda (PUT vendido con efectivo → acciones → CALL cubierto) con primas reales antes de usar dinero real en Webull. Plan aparte del de CALL/PUT.

**No hace:** órdenes a brokers, avisos de Telegram, cambios al motor o Vigía, leer claves.

**Enfoques:** (a) servicio propio con precios de `datos` (Webull) y página en la oficina — elegido, no toca nada en marcha; (b) ampliar `simulador` — mezcla dos planes y usa otro token; (c) panel manual de registro — no prueba la estrategia.

**Cuatro carteras alternativas (no se suman):** SOFI 2,500 + F 2,500, y TQQQ 9,000 con máximo 1 contrato (Orlando, 23-dic; antes 5,000); cada una a 8 y a 30 días (Orlando, 22-dic).

**Reglas**
1. 10:00–15:45 ET, lunes a viernes, solo con cotización de menos de 20 min.
2. Sin acciones: PUT con delta más cercano a 0.25, nunca mayor de 0.35, vencimiento más cercano a 8 días (5–12) o a 30 días (21–45). Contratos = efectivo ÷ (strike × 100). Si no alcanza, espera.
3. Se cobra el bid y se recompra al ask; US$0.05 por contrato y lado. No opera si el spread supera 30 % del precio medio.
4. Cierra cuando el ask baja al 50 % de lo cobrado.
5. Al vencer (16:05 ET): PUT bajo el strike = asignado; CALL sobre el strike = entrega acciones.
6. Con acciones: CALL de delta 0.25, nunca con strike por debajo del costo neto. Si no hay ninguno que pague al menos US$0.05, espera.
7. Earnings (Orlando, 22-dic): el PUT debe vencer antes del reporte. Sin fecha oficial en Webull: último reporte + 84 días. Si no hay datos, no abre. TQQQ no aplica. Los CALL no se bloquean.
8. Tras cerrar al 50 % abre el siguiente ciclo en cuanto haya un contrato que cumpla.

**Página:** /oficina/rueda/. Total de cada cartera contra mantener la acción, posición por ticker, PUT a 1 semana y 1 mes con prima real, resultado normal/malo/peor según los movimientos históricos de la acción, y las últimas operaciones. El total siempre incluye la pérdida o ganancia de las acciones.

**Simplificaciones:** sin dividendos, sin asignación anticipada, sin interés del efectivo.

**Criterio para dinero real:** 30 opciones cerradas o vencidas por plazo y total neto positivo; decide Orlando.
