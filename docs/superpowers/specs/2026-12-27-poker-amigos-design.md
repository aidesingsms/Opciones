# Poker entre amigos (diseño aprobado por Orlando el 27-dic-2026, "Dale")

**Para qué:** que Orlando y su grupo jueguen poker en línea desde el teléfono, con un enlace y sin instalar nada. *(El motivo es lectura de Claude; Orlando no lo detalló.)*

**No hace:** pagos, dinero real, torneos, Omaha, varias mesas a la vez, chat de voz. No toca motor, Vigía, app ni bases de otros servicios.

**Sería un fracaso si:** alguien puede ver cartas ajenas, se pierden o aparecen fichas, o una mala conexión arruina la noche.

## Lo aprobado

- Texas Hold'em sin límite, una mesa de 2 a 9 jugadores, solo fichas.
- El anfitrión crea la mesa y manda el enlace. Cada amigo entra con nombre y PIN; el anfitrión aprueba quién se sienta.
- Cada uno ve sus cartas, el bote, las apuestas y el turno. Botones: Pasar, Igualar, Subir, Retirarse.
- 30 segundos por turno. Al agotarse: pasa si puede; si no, se retira.
- Quien pierde la conexión vuelve a su asiento con sus fichas.
- El anfitrión fija fichas iniciales, ciegas y recompras, y puede pausar.
- El servidor baraja y reparte. Nadie recibe cartas ajenas hasta que se muestran.
- Al cerrar: tabla de fichas ganadas o perdidas e historial de noches.
- Reacciones rápidas; la voz va por WhatsApp.
- Vive en el VPS como proyecto aparte.

## Enfoques

| Enfoque | Ventaja / costo |
|---|---|
| **Servicio propio en el VPS (elegido)** | Control total y privado; hay que escribir las reglas y probarlas bien |
| Instalar un poker de código abierto | Más rápido, pero en inglés, difícil de adaptar y código ajeno en el VPS del trading |
| Usar una web ya hecha | Cero trabajo, pero no es su app |

## Decisiones de Claude (se pueden corregir)

1. **Dirección:** `poker.aidesing.com`, separada del panel para no compartir sesiones. Orlando debe crear el registro DNS A hacia la IP del VPS.
2. **Tecnología:** Node 22 sin librerías externas; avisos en vivo por SSE, acciones por POST, historial en SQLite. Límites: 0.5 CPU y 128 MB.
3. **Valores iniciales:** 1,000 fichas, ciegas 5/10. La siguiente mano empieza a los 5 segundos.
4. **Recompra:** entre manos, rellena hasta las fichas iniciales; el anfitrión la activa o desactiva.
5. **Ausencias:** dos turnos seguidos agotados = queda "ausente" y no recibe cartas hasta volver.
6. **Pausa:** congela el reloj del turno; al reanudar, siguen los segundos que quedaban.
7. **Reinicio del servicio:** la mano en curso se anula y todos vuelven a las fichas del inicio de esa mano.
8. **Cartas al final:** se muestran las de quienes llegan al final; si todos se retiran, el ganador no muestra.
9. **Cuentas:** PIN de 6 dígitos guardado con scrypt; 5 fallos bloquean ese nombre 15 minutos. Solo el anfitrión crea mesas; su cuenta se crea por comando en el VPS.
