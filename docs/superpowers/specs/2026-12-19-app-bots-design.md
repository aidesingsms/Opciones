# App "Bots BTC" para el teléfono — diseño corto (19-dic-2026)

## Para qué
Orlando quiere ver en segundos, desde el teléfono, cómo va el día de los dos bots BTC
(Kalshi y Polymarket) sin abrir dos paneles. Aprobado: "sí" al diseño propuesto en el chat.

## Metas / no metas
- Meta: una pantalla con los dos bots (estado, ganancia del día, operaciones y acierto de hoy,
  última operación), total del día y últimas 10 operaciones (marcando las vendidas por stop).
  Se actualiza sola cada 15 s. Instalable desde Chrome con ícono propio.
- No meta: parar/reanudar ni ningún cambio a los bots (solo mirar; hay enlace a cada panel completo).
- No meta: notificaciones propias (siguen por Telegram).
- Anti-meta: abrir datos al público o crear claves nuevas.

## Enfoques considerados
1. **App web instalable servida por la oficina (elegido).** Usa las API que ya existen
   (`/oficina/narrador/bot/api`, `/oficina/narrador/kalshi/api`) y el mismo login de la oficina (Caddy forward_auth).
2. Widget nativo de Android: este entorno no puede publicarlo y necesitaría una URL pública.
3. App nativa (APK): más trabajo, firma e instalación manual, sin ventaja para solo mirar.

## Cómo
- Carpeta `oficina/bots/` con `index.html` (HTML+JS sin dependencias), `manifest.webmanifest`,
  `sw.js` (service worker mínimo: requisito de instalación; no guarda datos en caché) e `icono.svg`/PNG.
- `oficina/servidor.py`: ruta `/oficina/bots/` que sirve esos archivos leyéndolos en cada petición
  (cambios futuros sin reinicio). Un reinicio de la oficina para activar la ruta (permitido a cualquier hora).
- Manifest con `crossorigin="use-credentials"` (va detrás del login).
- Datos:
  - Kalshi: `estado.hoy` (operaciones, ganadas, acierto, pnl), `estado.ts` (vivo si < 2 min), `parado`,
    `en_juego`, `ultimo`; operaciones con `pnl` en `ops` (stop = `venta_q` no vacío).
  - Polymarket: hoy calculado de `curva` (corte 12 de la noche ET, como su panel), `vivo`, `parado`,
    `latido.limite_alcanzado`, `latido.en_juego`, `latido.ultimo`; última operación de `operaciones` con `llenado` > 0.
- Estados por bot: Parado · Sin latido · Con posición abierta · Operando.

## A cargo del constructor
Colores y tipografía (oscuro, legible al sol), texto exacto, orden de la lista.
