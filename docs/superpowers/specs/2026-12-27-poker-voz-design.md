# Voz en la mesa de poker (diseño aprobado por Orlando el 27-dic-2026, "Opcion 1 dale")

**Para qué:** que el grupo hable mientras juega, sin otra app, con una llamada que se abre al empezar.

**No hace:** video, grabación, chat escrito, llamadas fuera de la mesa. No toca motor, Vigía ni app.

**Sería un fracaso si:** la voz afecta al trading, un extraño puede oír la mesa, o una falla de voz frena el juego.

## Cambio aprobado el mismo día (Orlando: opción "1")

El poker completo, con la voz, se muda al servidor del Narrador BTC (`ssh narrador`, 2.25.89.216) para no afectar el trading de opciones. Se conservan cuentas y noches. Ahí corren los bots de Polymarket y Kalshi: no se tocan ni se reinician, y se mide que la voz no los afecte.

## Lo aprobado

- El permiso del micrófono se pide al tocar "Pedir asiento"; la llamada se conecta sola al tocar "Empezar".
- Entran solo quienes tienen asiento aprobado. No se graba. Entran con el micrófono abierto.
- Botón 🎙️ para silenciarse; el asiento de quien habla se ilumina.
- Sin micrófono se juega y se escucha igual. Si falla la voz, el juego sigue.
- En pausa la llamada sigue; se cierra al terminar la noche o al levantarse.
- Tope de memoria y procesador; se mide antes de publicar.
- Confirmación de Orlando antes de abrir puertos o tocar el servidor web (nginx).

## Enfoques

| Enfoque | Ventaja / costo |
|---|---|
| **LiveKit propio en el VPS (elegido)** | Gratis y privado, aguanta 9 y datos móviles; un servicio más y dos puertos |
| Directo entre teléfonos | Poco uso del VPS; cada teléfono manda su voz a 8 y falla más con datos móviles |
| Servicio externo | Nada que mantener; cuenta y posible costo |

## Decisiones de Claude (se pueden corregir)

1. **Sin nombre nuevo** (solo cambia la IP de `poker`): la señal usa `poker.aidesing.com/rtc`. El audio entra directo por los puertos 7882/udp y 7881/tcp (respaldo). Docker los publica sin pasar por `ufw`.
2. **Sin TURN:** el respaldo por TCP cubre casi todo; una red de empresa muy cerrada podría quedarse sin voz.
3. **Permisos:** el servidor del poker firma pases de 2 minutos para entrar a la sala de esa mesa, solo con micrófono.
4. **Clave:** se genera sola en `poker/.env` (fuera de git, nunca se muestra). Sin clave, el poker funciona sin voz.
5. **Anfitrión:** se le pide el micrófono al tocar "Crear mesa", porque él no pide asiento.
6. **Dos pestañas:** la voz queda en la última que entró; la otra ofrece volver.
7. **Topes:** 0.5 CPU y 256 MB; sin administrador y con disco de solo lectura.
