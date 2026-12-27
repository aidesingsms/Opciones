# Apostar con fichas de dólares (aprobado por Orlando el 27-dic-2026)

**Para qué:** que el juego en línea se sienta como el de su grupo, con fichas y no con números.

**Lo que pidió:** entrada de $30 en fichas de $0.50, $1, $2 y $5; se ven y se apuesta con ellas. Cada jugador pone $0.50 para recibir cartas; luego "el que tiene la mano" dice si va más, antes del flop.

**Lo mostrado y aceptado:** tocar fichas para ponerlas o quitarlas, nada cuenta hasta confirmar; atajos Igualar y Todo; fichas a la vista en apuestas y bote; reparto 8×$0.50, 8×$1, 4×$2, 2×$5; cambio automático; recompra hasta $30; tabla final en dólares y noches viejas en fichas. La app no cobra ni paga.

**Enfoques:** (a) el servidor lleva montos en unidades de $0.50 y la página los muestra como fichas — elegido: las reglas ya probadas no cambian y siempre hay cambio; (b) contar cada ficha física en el servidor — obliga a dar cambio a mano y frena el juego.

**Decisiones de Claude:**
1. "La mano" = primero a la izquierda del botón; el botón rota en cada mano.
2. Sin ciegas, la apuesta mínima es $0.50 y la subida mínima iguala a la anterior.
3. Las ciegas quedan opcionales en el menú, en $0.
4. Los $0.50 iniciales van al bote y no cuentan como apuesta de la ronda.
5. Las fichas quedan fuera de la protección de doble toque: tocar rápido varias es lo normal.

**Plan:** (1) motor: `ante` en `mano.js` y `mesa.js`; (2) `publico/fichas.js`: montón, cambio y desglose, con pruebas; (3) página y animación; (4) pruebas de navegador, copia al servidor `narrador` sin mesa abierta y verificación.

## Recompra autorizada por el anfitrión (pedido de Orlando, 27-dic-2026)

- Si alguien termina una mano sin fichas, el juego espera: no se reparte otra hasta que el anfitrión autorice o niegue, o hasta que el jugador diga que ya no sigue o se levante. Después continúa solo a los 5 segundos.
- Quien aún tiene fichas puede pedir recompra; también la autoriza el anfitrión, pero no frena el juego. Si está en una mano, se aplica al terminarla.
- El anfitrión autoriza la suya propia. A quien se le negó puede volver a pedir, sin frenar el juego.
- Con las recompras desactivadas no hay espera: quien se queda sin fichas mira.
