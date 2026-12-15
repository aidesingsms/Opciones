# Lado barato (longshot) en ventanas BTC de Polymarket — 15-dic-2026

Pregunta: ¿comprar el lado barato (≤ 0.03–0.20) gana más seguido que su precio?
Correr: `ssh narrador python3 - < longshot.py` (solo lectura).

- A) pm_precios 12–15 dic (mejor precio de la API, puede ser polvo).
- B) grabador 15 dic (precio real para 2 contratos, sin polvo).

Resultado:
- 15m: negativo en casi todo (el lado barato gana menos que su precio). Descartado.
- 5m ≤ 0.10 con ≥ 60 s restantes: A da 26/268 (9.7 %) a 0.057 → +0.040/contrato,
  pero B (precio real) da 5/93 (5.4 %) a 0.058 → −0.005. La ventaja de A parece venir
  de precios de polvo que no se pueden comprar. Sin comisiones.
- Repetir con 1–2 semanas del grabador (~29-dic) antes de decidir.
