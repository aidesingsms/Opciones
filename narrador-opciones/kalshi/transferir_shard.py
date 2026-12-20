"""kalshi shards v1 — mueve TU dinero entre shards de TU cuenta (no es una orden, no compra ni vende).

Uso (pide la passphrase):  /opt/polymarket/kalshi/correr.sh transferir_shard.py
Pregunta el monto, muestra el resumen y pide escribir SI antes de enviar.
API: POST /portfolio/intra_exchange_instance_transfer (amount en centicents: 10000 = $1.00).
"""
import sys
import time
import uuid

ORIGEN, DESTINO = 0, 2   # shard 0 (donde está el dinero) → shard 2 (mercados BTC 15m)


def centicents(usd: float) -> int:
    return int(round(usd * 10000))


def cuerpo(usd: float, origen: int = ORIGEN, destino: int = DESTINO) -> dict:
    return {"source": "event_contract", "destination": "event_contract", "amount": centicents(usd),
            "source_exchange_shard": origen, "destination_exchange_shard": destino,
            "client_transfer_id": str(uuid.uuid4())}


def main() -> int:
    from kalshi_api import Kalshi
    from bot_kalshi import saldos_por_shard
    k = Kalshi()
    st, d = k.pedir("GET", "/portfolio/subaccounts/balances")
    if st != 200:
        print(f"No pude leer los saldos: error {st} {d}")
        return 1
    por = saldos_por_shard(d)
    print(f"Saldos ahora: {por}")
    disp = por.get(ORIGEN, 0.0)
    txt = input(f"¿Cuántos USD paso del shard {ORIGEN} al shard {DESTINO}? (máx {disp:.2f}): ").strip().replace("$", "")
    try:
        usd = float(txt)
    except ValueError:
        print("Monto no válido. No se hizo nada.")
        return 1
    if not 0 < usd <= disp:
        print(f"El monto debe estar entre 0 y {disp:.2f}. No se hizo nada.")
        return 1
    if input(f"Pasar ${usd:.2f} del shard {ORIGEN} al shard {DESTINO}. Escribe SI para confirmar: ").strip().upper() != "SI":
        print("Cancelado. No se hizo nada.")
        return 0
    st, r = k.pedir("POST", "/portfolio/intra_exchange_instance_transfer", cuerpo(usd))
    if st not in (200, 201):
        print(f"Kalshi rechazó la transferencia: {st} {r}")
        return 1
    tid = r.get("transfer_id", "")
    print(f"Enviada (id {tid}). Esperando que se complete…")
    for _ in range(10):
        time.sleep(2)
        st, e = k.pedir("GET", f"/portfolio/intra_exchange_instance_transfers/{tid}")
        estado = (e.get("transfer") or {}).get("status") if st == 200 else f"error {st}"
        print("  estado:", estado)
        if estado in ("complete", "failed"):
            break
    st, d = k.pedir("GET", "/portfolio/subaccounts/balances")
    print("Saldos después:", saldos_por_shard(d) if st == 200 else f"error {st}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
