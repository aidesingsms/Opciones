---
name: probar-estrategias
description: Protocolo para probar, revisar o buscar estrategias de trading (CALL/PUT) con los datos del VPS opciones — velas guardadas, gatillos del motor, GEX, Kronos — usando el banco de pruebas del Laboratorio (lab/banco.py). Úsala cuando Orlando pida probar una estrategia, revisar si una regla sigue funcionando, comparar variantes, o buscar estrategias nuevas para el Lab.
---

# Probar estrategias (Laboratorio de Orlando)

Responde siempre en español y usa CALL/PUT (nunca comprar/vender). Todo es **solo lectura**: probar una estrategia nunca
cambia el motor, Vigía ni la página de Gatillos. Si algo pasa el examen, se **propone**; aplicarlo necesita la aprobación
explícita de Orlando en la sesión, después del cierre (16:00 ET), con respaldo y `ops/guardar.sh`.

## 1. Datos disponibles (y qué NO hay)
| Fuente | Dónde | Qué tiene |
|---|---|---|
| Semilla Tradier | `lab/datos/velas/<TK>.json` (1 min regular), `<TK>_all.json` (1 min con premercado, pocos días), `<TK>_15.json` (15 min, ~40 días), `<TK>_5all.json` (5 min con premercado, ~28 días) | nov–dic 2026, 16 tickers |
| Bodega diaria | `narrador-opciones/datos/narrador_opciones.db`, tabla `barras_v` | 1 min con premercado y volumen, cada día a las 16:10 ET desde el 9-dic (Webull vía `datos`) |
| Gatillos reales del motor | `registro/datos/registro.db`, tabla `gatillos` (r_final, mfe_r, modo, snapshot JSON con `at`/`brk`) | desde el 13-nov |
| GEX | `cadena/datos/cadena.db` (`gex_historia`), y `narrador_opciones.db` tabla `gex` | snapshots intradía |
| Kronos | `/root/Kronos/diario/<fecha>_<TK>.json` | trayectoria diaria SPY/QQQ desde la apertura (9:36 ET) |
| **No hay** | nivel 2, flujo histórico completo de opciones, años de historia, primas históricas de opciones | no prometer pruebas que los necesiten |

Para más historia: el token de Tradier de Orlando solo si él lo dejó en `/opt/herramientas/navegador/tradier-real`
(nunca mostrarlo). Límites de Tradier: 1 min ≈ 20 días, 5/15 min ≈ 40 días, 8000 filas por consulta, premercado 1 min ≈ 6 días.
Las bases de otros servicios se abren con `sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)` (si está en WAL y montada
en solo lectura: agregar `&immutable=1`).

## 2. Cómo se prueba (siempre igual)
1. **Escribir la regla sin ambigüedad**: ventana de entrada, condición exacta (cierre, no mecha), entrada, stop, objetivo, salida por tiempo.
2. **Usar el banco** (`lab/banco.py`): agregar la receta a `RECETAS` (y, si es un tipo nuevo, una función `senales_*` en `TIPOS`).
   Correr: `docker exec opciones-lab-1 python banco.py --probar <receta>` (o en el host con `LAB_VELAS=` y `NARRADOR_DB=`).
3. **Medir en R** (R = distancia entrada–stop): stop por toque; si una vela toca stop y objetivo, cuenta stop; costo `LAB_COSTO_R` (0.10 R) restado a cada operación.
4. **El examen** (lo aplica `examen()`): n ≥ 30 · R medio > 0 con costo · positivo en la 1ª y 2ª mitad del período ·
   positivo en los días nuevos (último 30 %) · mejor que el azar (misma entrada y stop, dirección al azar) ·
   R medio > 0 al quitar los 3 mejores días (`sin_mejores`).
5. **Por ticker**: mostrarlo siempre, pero avisar que elegir tickers con los mismos datos infla el resultado.
6. **Comparar con lo que ya existe**: el motor (registro), la ruptura de premercado (`premercado_motor`), order blocks del motor.

## 3. Trampas que hay que decir en voz alta
- Pocos días (hoy ~28) y tickers correlacionados: menos casos independientes de lo que parece.
- Probar muchas variantes encuentra "ganadoras" por azar: lo que pasa el examen queda **en observación (papel)** varias semanas antes de proponerse.
- Bloques/zonas de distinto tamaño no se comparan con un % fijo: usar R.
- Velas de 5 min esconden el orden stop/objetivo dentro de la vela (por eso se cuenta stop).
- No incluye deslizamiento real de la opción salvo el costo fijo en R.

## 4. Cómo informar
Tabla en español con: casos, % que llega a 1R/2R, R medio con costo, las dos mitades, días nuevos, azar y veredicto
(PASA / NO PASA / POCOS DATOS) con el motivo. Después: qué significa en palabras simples, riesgos, y una propuesta
concreta (aplicar, dejar en observación o descartar). Guardar el script y el resultado en `narrador-opciones/estudios/`
o en el banco, y `bash ops/guardar.sh "estudio: ..."`.

## 5. Búsqueda semanal de estrategias (agente del Lab, sábado 10:00 ET)
`lab/agente.py` corre dentro del servicio `lab` (una vez por semana ISO). Pasos: salud (re-examina `premercado_motor` y el R
neto semanal de los gatillos del Registro) → observación en papel de las recetas que pasaron → búsqueda con Claude
(`claude-sonnet-5-5` + `web_search_20260209`, máx. 6 búsquedas por llamada) → validar → examen → `/app/datos/semanal.json`
(oficina → Lab → "Revisión semanal") → resumen corto por Telegram (solo sendMessage).
- La IA solo escribe **recetas "generica"** (ver `banco.RECETA_GENERICA_DOC`); `banco.validar()` rechaza todo lo que no sea
  bloques permitidos. Probar una a mano: `docker exec opciones-lab-1 python banco.py --json '<receta>'`.
- Tope de IA: **US$2 por semana** (`LAB_IA_TOPE_USD`), calculado con el `usage` de cada respuesta (tokens + US$10/1000 búsquedas);
  no hace otra llamada si quedan menos de US$0.60. Gasto en `lab.db` tabla `ia_gasto`.
- PASA el examen → OBSERVACION (papel con días nuevos de la bodega) → tras 15 días y 10+ operaciones con R > 0 → PROPUESTA
  en la oficina (Aprobar/Rechazar con PIN, mismo circuito de `decisiones`). Aprobar NO cambia el motor: se aplica con parche revisado.
- Comandos: `python agente.py --estado` · `--sin-ia --sin-telegram` (no gasta, no marca la semana) · `--ahora` (con IA).
Lo que no se puede adaptar a los datos disponibles la IA lo deja en "descartadas" con el motivo.
