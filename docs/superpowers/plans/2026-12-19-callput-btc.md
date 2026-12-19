# Narrador BTC en CallPut Academy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `callput.aidesing.com/btc/`: Narrador BTC instalable para miembros, sin nada de los bots.

**Architecture:** Módulo nuevo `comunidad/app/btc.py` con funciones puras (transformar página, validar ruta y parámetros, caché) probadas con unittest; `servidor.py` solo enruta. Archivos estáticos de la app en `comunidad/app/btc/`.

**Tech Stack:** Python 3.12 stdlib (servicio comunidad), unittest, Playwright de Python para la captura.

**Spec:** `docs/superpowers/specs/2026-12-19-callput-btc-design.md`

## Global Constraints
- Solo GET al Narrador; solo `api/estado` y `api/velas`; `activo` solo `BTC`; `tf` `^[A-Za-z0-9]{1,8}$`.
- Caché: estado 1 s, velas 30 s, página 60 s.
- Sin sesión: API 401, página → `../?entrar=1`. Manifest, sw e íconos públicos.
- La página servida no contiene `href="bot/"`.

## Review Focus
- Narrador caído o lento: la API responde 502 JSON en ≤ 8 s y la página no se rompe (el JS ya reintenta).
- Ruta rara bajo `/btc/` (`/btc/bot/api`, `/btc/../admin/lista`, `/btc/api/estado/../x`) → 404, nunca reenviada.
- Cambio futuro de `aidesing.html` que mueva el enlace: si `href="bot/"` sigue tras transformar, se quita igual por regex del `<a>` completo; prueba lo fija.
- Muchos miembros a la vez: el Narrador recibe como máximo 1 petición de estado por segundo.

---

### Task 1: Módulo `btc.py`
**Files:** Create `comunidad/app/btc.py`, Test `comunidad/pruebas/test_btc.py`
**Interfaces (Produces):**
- `transformar_pagina(html: str) -> str`
- `ruta_api(p: str, query: dict) -> str | None` → ruta relativa al Narrador (`"/api/estado?activo=BTC"`) o None.
- `class Cache: get(clave, ttl, cargar: callable) -> bytes` (un solo `cargar` concurrente por clave).
- `ESTATICOS: dict[str, str]` nombre → tipo.
- [ ] Tests: `test_quita_enlace_bot` (html con `<a href="bot/" style="...">🤖 Panel del bot →</a>` → sin `bot/`), `test_marca_y_manifest` (título "CallPut Academy · Bitcoin", `rel="manifest"`, `serviceWorker.register`), `test_ruta_estado`, `test_ruta_velas` (`tf=60` ok, `tf=../x` None, `activo=ETH` None), `test_ruta_desconocida` (`/btc/bot/api`, `/btc/api/estado/x` → None), `test_cache_ttl` (2 llamadas seguidas = 1 carga; tras ttl = 2).
- [ ] RED → implementar → GREEN → commit `feat: callput btc — módulo y pruebas`.

### Task 2: Rutas en `servidor.py` + archivos de la app
**Files:** Modify `comunidad/app/servidor.py` (respaldo), Create `comunidad/app/btc/{manifest.webmanifest,sw.js,icono-192.png,icono-512.png}`
**Consumes:** Task 1.
- [ ] Prueba que falla: servidor local con `NARRADOR_BTC_URL` apuntando a un Narrador falso; sin cookie `/btc/api/estado` → 401, `/btc/sw.js` → 200; con sesión firmada (`firmar` con `COMUNIDAD_SECRETO` de prueba) `/btc/` 200 sin `bot/`, `/btc/api/estado?activo=BTC` 200, `/btc/bot/` 404 (`comunidad/pruebas/test_btc_rutas.py`).
- [ ] Implementar, GREEN, `py_compile`, commit `feat: callput btc — rutas y app instalable`.

### Task 3: Puesta en marcha
- [ ] `bash ops/verificar.sh`; mostrar diff; reiniciar `comunidad` con `env -u COMPOSE_FILE docker compose -f comunidad/docker-compose.yml -p comunidad --env-file /opt/opciones/.env up -d --force-recreate` (memoria: comunidad necesita --env-file y --force-recreate).
- [ ] Verificar: `https://callput.aidesing.com/btc/api/estado` sin sesión 401; `/btc/sw.js` 200; logs sin errores; `https://callput.aidesing.com/` sigue 200.
- [ ] `bash ops/guardar.sh "feat: Narrador BTC para miembros en callput.aidesing.com/btc/"`.
