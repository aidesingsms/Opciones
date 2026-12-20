# Mejorador de agentes v1 (idea de Harness², sin depender de él) — diseño corto

Fecha: 20-dic-2026 · Aprobado por Orlando en la sesión del 20-dic.

## Para qué
Que los agentes con IA acierten más, con un ciclo propio que copia la lógica de
Harness² (Google Research): proponer cambios a las instrucciones, probarlos sobre
los mismos casos, componer la mejor versión y guardar lecciones para la próxima vez.
Ventaja sobre Harness²: nosotros sí sabemos la respuesta correcta (lo que hizo el precio).

## Alcance v1
- Solo el **juez de Noticias** (`SIS_JUEZ` en `noticias/app/noticias.py`: impacto, CALL/PUT/NEUTRAL, tickers).
- Después, uno por uno: Interpreta, narración del Radar, Pacheco, Investigador, agente del Lab.

## Reglas (no negociables)
- Solo propone. Nunca edita el servicio vivo; Orlando aprueba y Claude aplica (regla 1).
- Lee `noticias.db` en solo lectura (`mode=ro`). Su base es propia.
- Telegram solo `sendMessage`. Claves por `${VAR:-}`. Ninguna orden a brokers.
- Tope de gasto: US$2/semana (Haiku), cortado por código.

## Cómo funciona
1. **Anotador diario (16:30 ET):** a cada titular juzgado en horario regular le anota el
   cambio del ticker afectado (SPY si `afecta` está vacío) a 30 y 60 min, con velas de
   Webull (`get_stock_bars` del servicio `datos`, como el Radar).
2. **Acierto:** CALL acierta si sube ≥ umbral; PUT si baja ≥ umbral; NEUTRAL si se mueve
   menos que el umbral. Umbral inicial 0.15 % a 60 min (configurable).
3. **Mejorador semanal (sábado):** mide el acierto actual sobre la semana; Haiku propone
   2 variantes de las instrucciones (una general, una específica de lo que falló);
   las corre sobre los mismos titulares; compone la mejor; compara contra la actual.
4. **Cuaderno de lecciones:** guarda solo lecciones con evidencia (n y mejora medida);
   la semana siguiente el proponente parte de ellas.
5. **Informe por Telegram:** acierto actual vs propuesto, n titulares, y el cambio exacto.

## Enfoques considerados
- **A (elegido):** ciclo propio en Python, pequeño, con verdad del mercado. Barato y sin dependencias.
- B: usar Harness² tal cual — requiere Vertex AI/gcloud, OpenCode/Codex y sus benchmarks; no encaja.
- C: Harness² sin verdad (comparar ejecuciones entre sí) — más caro y menos confiable que medir contra el precio.

## Le toca decidir al constructor
Ubicación (proponer `mejorador/` como servicio o cron en `ops/`), esquema de la base,
formato exacto del informe, protección contra sobreajuste (separar casos de prueba y validación).
