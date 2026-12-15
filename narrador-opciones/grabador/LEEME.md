# pm-grabador (fase 1 del modelo BTC)

Copia del servicio que corre en el servidor narrador (`/opt/polymarket/grabador.py`, unidad `pm-grabador`).
Solo lectura: cada ~3 s graba el libro de Polymarket (sin polvo) de los mercados BTC 5m y 15m activos, el precio de
BTC y la señal del Narrador, más la liquidación de cada ventana, en `/opt/polymarket/datos/ml/AAAA-MM-DD.csv.gz`.

- Diseño: `docs/superpowers/specs/2026-12-15-grabador-ml-btc-design.md`
- Pruebas: `/root/venv-pruebas/bin/python -m pytest tests/test_grabador.py -q` (en el servidor narrador)
- Apagar: `systemctl stop pm-grabador`
