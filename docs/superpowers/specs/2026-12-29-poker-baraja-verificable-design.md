# Baraja verificable (aprobado por Orlando el 29-dic-2026, "Dale")

**Para qué:** que cualquiera pueda comprobar que la baraja no se arregló ni se cambió a mitad de la mano.

1. **Sorteo:** la app publica el sello de su número secreto; cada teléfono sella el suyo; cerrada la lista, los teléfonos revelan; la baraja sale de todos juntos. Quien selló y no revela en 2 s queda anotado y se reparte sin él. Quien no selló no frena nada.
2. **Comprobación automática:** cada carta de la baraja tiene su sello. El teléfono comprueba las suyas, las de la mesa y las que se muestran: 🔒 o ⚠️. Código corto por mano para comparar por WhatsApp.
3. **Revisión:** cualquiera que jugó una mano pide revisarla mientras la noche siga abierta; todos ven quién la pidió. Al terminar, solo esas manos se revelan completas. De las demás se borra el secreto.
4. **Comprobación externa:** registro de la noche descargable, fórmula publicada en `/formula.txt` y verificador en `/verificar.py`.

**No detecta:** un administrador que mira las cartas, cómplices por fuera, ni una página alterada (para eso es el punto 4).

**Enfoque:** `publico/sello.js` tiene la fórmula, compartida por servidor y página; `publico/verificador.js` decide qué comprobar en el teléfono; `mesa.js` lleva el sorteo. El secreto de cada mano se guarda en la tabla `manos`, aparte del estado de la mesa.

**Decisión de Claude:** si el sorteo de una mano se repite después de haber revelado (por ejemplo, por un reinicio), el teléfono avisa: es la única forma de volver a tirar los dados.
