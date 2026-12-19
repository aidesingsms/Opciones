# Narrador BTC para miembros de CallPut Academy — diseño corto (19-dic-2026)

## Para qué
Orlando quiere que otras personas (miembros de CallPut Academy) puedan usar el Narrador de Bitcoin
como app en el teléfono, sin ninguna conexión con los bots. Aprobado: "sí" al diseño del chat.

## Metas / no metas / anti-metas
- Meta: `callput.aidesing.com/btc/` con la misma página del Narrador BTC (gráfico, señales 5m/15m, tendencia,
  niveles, eventos), marca CallPut Academy, instalable (ícono "CallPut BTC"), para miembros con sesión vigente.
- No meta: cambiar el Narrador (pm-sombra), los bots ni la página de Orlando en la oficina.
- Anti-meta: que un miembro pueda llegar a los paneles de los bots, a sus API, a parar/reanudar o a cualquier
  otra ruta del servidor del Narrador o del VPS.

## Enfoques considerados
1. **Dentro del servicio `comunidad` (elegido):** reutiliza el acceso Discord + fecha de vencimiento que ya existe.
2. Entrada nueva con usuarios propios: duplica el manejo de miembros.
3. Abrir el Narrador al público: sin control de quién entra.

## Cómo
- `comunidad/app/servidor.py` (marcador `# callput-btc v1`):
  - Públicos (sin sesión): `/btc/manifest.webmanifest`, `/btc/sw.js`, `/btc/icono-192.png`, `/btc/icono-512.png`
    (archivos de `comunidad/app/btc/`).
  - Con sesión vigente: `/btc` → 302 `/btc/`; `/btc/` → página; `/btc/api/estado` y `/btc/api/velas` → GET al
    Narrador (`NARRADOR_BTC_URL`, por defecto `http://2.25.89.216:8500/oficina/narrador`) con caché
    (estado 1 s, velas 30 s) para que la carga al Narrador no crezca con los miembros.
  - Sin sesión: `/btc/api/*` → 401 JSON; `/btc/` → `../?entrar=1`.
  - Cualquier otra ruta bajo `/btc/` → 404. Parámetros: `activo` solo `BTC`; `tf` solo letras/números (≤ 8).
- Página: `aidesing.html` pedida al Narrador (caché 60 s) y transformada: se quita el enlace `href="bot/"`,
  título "CallPut Academy · Bitcoin", se agrega el manifest y el registro del service worker.
- Reinicio: `comunidad` (proyecto aparte; a cualquier hora).

## A cargo del constructor
Ícono, textos de la marca, detalles del CSS de marca.
