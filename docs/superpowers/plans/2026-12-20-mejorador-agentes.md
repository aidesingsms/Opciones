# Mejorador de agentes v1 — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Servicio `mejorador` que mide el acierto del juez de Noticias contra el precio real y cada sábado propone, prueba y compone instrucciones mejores, sin tocar el servicio vivo.

**Architecture:** Contenedor Python propio en el compose de opciones (patrón del `lab`: bucle con horario interno). Lee `noticias.db` en solo lectura, pide velas M5 a `datos`, guarda en `mejorador/datos/mejorador.db`, llama a Haiku con tope semanal y manda un informe por Telegram (solo `sendMessage`).

**Tech Stack:** Python 3.12-slim, `anthropic>=1.1,<2`, `tzdata`, sqlite3, urllib. Pruebas con pytest vía `uv run --no-project --with pytest`.

**Spec:** `docs/superpowers/specs/2026-12-20-mejorador-agentes-design.md`

## Global Constraints

- Solo propone: nunca escribe en `noticias/` ni reinicia Noticias.
- `noticias.db` se abre con `sqlite3.connect("file:/fuentes/noticias/noticias.db?mode=ro", uri=True)`.
- Telegram solo `sendMessage`. Claves por `${VAR:-}` en el compose. Nada de órdenes a brokers.
- Tope US$2/semana de IA, cortado por código antes de cada llamada. Modelo `claude-haiku-5-5`.
- Acierto: umbral 0.15 % a 60 min (configurable en `config.toml`); también se anota 30 min.
- Solo titulares con `ts_pub` en horario regular 09:30–15:00 ET (para que existan 60 min de precio); `afecta` vacío → SPY.
- Antes de cambiar: `bash ops/verificar.sh`; después: `bash ops/guardar.sh "mensaje"`. Respaldo con fecha del compose override antes de editarlo. Instalar fuera de 9:30–16:00 ET.

## Review Focus

- `afecta` con texto JSON inválido o tickers que Webull no conoce → se cuentan como "sin precio", no rompen el anotador.
- Titular publicado a las 15:30 (sin 60 min de sesión) o en fin de semana → se descarta, no se mide contra la sesión siguiente.
- Haiku devuelve JSON roto o incompleto para una variante → esa variante queda "sin resultado" y no gana por omisión.
- Gasto de la semana ya cerca del tope → el mejorador se detiene antes de llamar y lo dice en el informe.
- Pocos casos (n < 40 en validación) → el informe dice "muestra chica, no recomendar" en vez de proponer.

---

### Task 1: Acierto y anotador diario

**Files:**
- Create: `mejorador/app/acierto.py`, `mejorador/app/anotador.py`, `mejorador/config.toml`
- Test: `mejorador/tests/test_acierto.py`, `mejorador/tests/test_anotador.py`

**Interfaces:**
- Produces: `cambio_pct(velas: list[tuple], ts: int, minutos: int) -> float | None` (velas `(t, o, h, l, c, v)` en segundos UTC; precio base = cierre de la última vela con `t <= ts`; final = cierre de la última vela con `t <= ts + minutos*60`; `None` si falta alguna).
- Produces: `acierta(sesgo: str, cambio: float, umbral: float) -> bool`.
- Produces: `en_horario(ts_pub_iso: str) -> bool` (lun–vie, 09:30 ≤ hora ET < 15:00).
- Produces: `tickers_de(afecta: str | None) -> list[str]` (JSON inválido o vacío → `["SPY"]`).
- Produces: `anotar_dia(con_noticias, con_mej, leer_velas, fecha: str) -> int` (filas nuevas); `leer_velas(tks: list[str]) -> dict[str, list[tuple]]` se inyecta (en producción: `get_stock_bars` M5, count 400, como `radar.leer_velas_1m`).
- Tabla `casos(id_noticia TEXT, ticker TEXT, ts_pub TEXT, titulo TEXT, resumen TEXT, fuente TEXT, relacionados TEXT, sesgo TEXT, impacto INT, cambio30 REAL, cambio60 REAL, PRIMARY KEY(id_noticia, ticker))`.

- [ ] **Step 1: Pruebas que fallan**
  - `acierta("CALL", 0.20, 0.15)` True; `acierta("CALL", 0.10, 0.15)` False; `acierta("PUT", -0.16, 0.15)` True; `acierta("NEUTRAL", 0.14, 0.15)` True; `acierta("NEUTRAL", -0.30, 0.15)` False.
  - `cambio_pct` con velas a 100 y 100.5 sesenta minutos después → 0.5; sin vela posterior → None.
  - `en_horario("2026-12-18T15:30:00-05:00")` False; `"2026-12-19T10:00:00-05:00"` (sábado) False; `"2026-12-18T10:00:00-05:00"` True.
  - `tickers_de("no-json")` == `["SPY"]`; `tickers_de('["TSLA","XYZ"]')` == `["TSLA","XYZ"]`.
  - `anotar_dia` con una noticias.db temporal de 3 titulares (uno fuera de horario, uno con ticker sin velas) → 1 fila con cambio, 1 con `cambio60 IS NULL`, 0 por el de fuera de horario; correrla dos veces no duplica.
- [ ] **Step 2:** `cd /opt/opciones && uv run --no-project --with pytest python -m pytest mejorador/tests -q` → FAIL (módulo no existe).
- [ ] **Step 3:** Implementar las funciones. `config.toml`: `umbral_pct = 0.15`, `minutos = 60`, `tope_semana_usd = 2.0`, `modelo = "claude-haiku-5-5"`, `hora_anotar = "16:30"`, `dia_mejorar = "sabado"`, `hora_mejorar = "11:00"`, `min_validacion = 40`.
- [ ] **Step 4:** Mismo comando → PASS.
- [ ] **Step 5:** `git add mejorador && git commit -m "feat: mejorador v1 — acierto del juez de noticias y anotador diario"`

### Task 2: Mejorador semanal (proponer, probar, componer, cuaderno)

**Files:**
- Create: `mejorador/app/mejorar.py`, `mejorador/app/ia.py`
- Test: `mejorador/tests/test_mejorar.py`

**Interfaces:**
- Consumes: tabla `casos`, `acierta`.
- Produces: `instrucciones_actuales(ruta_noticias_py: str) -> str` (extrae el texto de `SIS_JUEZ = """..."""` con regex; no importa el módulo).
- Produces: `class IA` con `llamar(system: str, user: str) -> tuple[str, float]` (texto, costo USD) y `gasto_semana() -> float`; lanza `TopeAlcanzado` si `gasto_semana() + 0.05 > tope`. Costo Haiku: 1 US$/Mtok entrada, 5 US$/Mtok salida (mismo cálculo que Noticias). Gasto guardado en tabla `gasto(ts TEXT, usd REAL)`.
- Produces: `juzgar(ia, instrucciones: str, casos: list[dict]) -> dict[str, str]` (id_noticia → sesgo; lotes de 25; respuesta inválida → ids ausentes).
- Produces: `puntaje(casos, veredictos, umbral) -> tuple[float, int]` (acierto, n medidos; ausentes cuentan como fallo).
- Produces: `semanal(ia, con_mej, ruta_noticias_py, cfg) -> dict` informe con `actual`, `propuesta`, `n_val`, `diff`, `lecciones`, `recomendar: bool`.
- Tabla `cuaderno(ts TEXT, leccion TEXT, evidencia TEXT)` y `propuestas(ts TEXT, texto TEXT, acierto_actual REAL, acierto_prop REAL, n INT)`.

Algoritmo de `semanal` (lo que la firma no decide):
1. Casos de los últimos 7 días con `cambio60` no nulo; partir por fecha: días pares → prueba, impares → validación (evita sobreajuste).
2. Puntaje actual = veredicto guardado (`sesgo` de la tabla), no se vuelve a llamar.
3. Proponente (Haiku) recibe: instrucciones actuales, cuaderno, y hasta 30 fallos de prueba (titular, veredicto, cambio real). Pide 2 variantes completas: `general` y `especifica`, en JSON `{"general": "...", "especifica": "...", "lecciones": ["..."]}`.
4. Correr ambas sobre prueba; componer: el proponente recibe las dos variantes con sus aciertos y fallos distintos y devuelve una `compuesta`.
5. Medir la compuesta en validación contra el actual en validación. `recomendar = n_val >= min_validacion and propuesta > actual + 0.02`.
6. Guardar en cuaderno solo las lecciones si `recomendar`, con evidencia `"val {actual:.0%}→{prop:.0%} n={n}"`.

- [ ] **Step 1: Pruebas que fallan** (IA falsa que devuelve textos fijos y cuenta llamadas):
  - `instrucciones_actuales` sobre `noticias/app/noticias.py` empieza con `"Eres el agente de NOTICIAS"`.
  - `puntaje` con 4 casos, 3 aciertos y 1 ausente → `(0.75, 4)`.
  - `juzgar` con IA que devuelve `"basura"` → `{}`.
  - `IA.llamar` con gasto previo 1.97 y tope 2.0 → `TopeAlcanzado` sin llamar a la API.
  - `semanal` con 20 casos de validación → `recomendar` False y el cuaderno no cambia.
  - `semanal` con IA falsa cuya compuesta acierta todo y 60 casos de validación → `recomendar` True, 1 fila en `propuestas`, lecciones guardadas.
- [ ] **Step 2:** `uv run --no-project --with pytest python -m pytest mejorador/tests -q` → FAIL.
- [ ] **Step 3:** Implementar con el SDK `anthropic` (system con `cache_control` ephemeral como Noticias).
- [ ] **Step 4:** Mismo comando → PASS.
- [ ] **Step 5:** `git add mejorador && git commit -m "feat: mejorador v1 — ciclo semanal proponer/probar/componer con cuaderno"`

### Task 3: Servicio, informe y puesta en marcha

**Files:**
- Create: `mejorador/app/main.py`, `mejorador/Dockerfile`
- Modify: `docker-compose.override.yml` (respaldo `docker-compose.override.yml.bak-mejorador-AAAAMMDD-HHMMSS` antes)
- Test: `mejorador/tests/test_main.py`

**Interfaces:**
- Consumes: `anotar_dia`, `semanal`.
- Produces: `informe_texto(inf: dict) -> str`; `toca(ahora_et, cfg, hecho: dict) -> list[str]` (devuelve `["anotar"]` lun–vie después de `hora_anotar` si no se hizo hoy, `["mejorar"]` el sábado después de `hora_mejorar` si no se hizo esa semana); `main()` bucle cada 60 s; también `python main.py anotar|mejorar` para correr a mano.
- Servicio compose `mejorador`: `build: ./mejorador`, `restart: unless-stopped`, volúmenes `./noticias/datos:/fuentes/noticias:ro`, `./noticias/app:/fuentes/noticias_app:ro`, `./mejorador/datos:/app/datos`; env `ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY:-}`, `TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN:-}`, `TELEGRAM_CHAT_ID=${TELEGRAM_CHAT_ID:-}`, `DATOS_URL=http://datos:8000/tool`.

- [ ] **Step 1: Pruebas que fallan**
  - `toca` el viernes 16:31 ET sin hecho → `["anotar"]`; el sábado 11:05 → `["mejorar"]`; el sábado 11:05 con mejora hecha esa semana → `[]`.
  - `informe_texto` con `recomendar` False contiene `"muestra chica"` cuando `n_val < 40`; con True contiene `"actual"`, `"propuesto"` y la palabra `"aprobar"`; nunca contiene "comprar" ni "vender".
- [ ] **Step 2:** Correr pruebas → FAIL.
- [ ] **Step 3:** Implementar `main.py` y `Dockerfile` (`python:3.12-slim`, `pip install tzdata "anthropic>=1.1,<2"`, `CMD ["python","-u","app/main.py"]`).
- [ ] **Step 4:** Correr pruebas → PASS.
- [ ] **Step 5:** Fuera de 9:30–16:00 ET: `bash ops/verificar.sh`; respaldo del override; agregar servicio; mostrar diff a Orlando y pedir confirmación; `docker compose up -d --build --no-deps mejorador`.
- [ ] **Step 6:** Rellenar historia: `docker compose exec mejorador python app/main.py anotar` para los días hábiles que Webull aún cubra (M5 count 400 ≈ 5 sesiones); comprobar `select count(*) from casos where cambio60 is not null` > 0.
- [ ] **Step 7:** Corrida en seco del semanal: `docker compose exec mejorador python app/main.py mejorar`; verificar informe en Telegram y gasto < US$0.50.
- [ ] **Step 8:** `bash ops/guardar.sh "feat: mejorador v1 en marcha (juez de noticias, sábado 11:00 ET)"`
