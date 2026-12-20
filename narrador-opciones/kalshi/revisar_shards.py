"""kalshi shards v1 — saldo por shard (exchange_index) y subcuenta. SOLO LEE, no envía órdenes ni mueve dinero.

Uso (pide la passphrase):  /opt/polymarket/kalshi/correr.sh revisar_shards.py
Motivo: las órdenes por API solo gastan el saldo del shard del mercado; GET /portfolio/balance da el total.
"""
import json
import sys

SERIE = "KXBTC15M"
NECESARIO = 20.5   # ~usd_por_op (20) + comisión


def dinero(x: dict, campo: str):
    """Lee un monto en dólares: <campo>_dollars; si no, <campo> (texto = dólares, entero = centavos)."""
    if x.get(campo + "_dollars") not in (None, ""):
        return float(x[campo + "_dollars"])
    v = x.get(campo)
    if v in (None, ""):
        return None
    return float(v) if isinstance(v, str) else float(v) / 100   # texto "58.8000" = dólares; entero = centavos


def filas_shards(d: dict) -> list:
    """Normaliza la respuesta de /portfolio/subaccounts/balances a [(exchange_index, subcuenta, saldo)]."""
    lista = d.get("subaccount_balances") or d.get("balances") or []
    out = []
    for x in lista:
        out.append((x.get("exchange_index"), x.get("subaccount", x.get("subaccount_number", 0)), dinero(x, "balance")))
    return sorted(out, key=lambda f: (str(f[0]), str(f[1])))


def veredicto(filas: list, shard_mercado) -> str:
    del_mercado = [s for (e, _, s) in filas if e == shard_mercado and s is not None]
    if not del_mercado:
        return f"⚠️ No hay saldo en el shard {shard_mercado}: el bot no puede comprar. Transfiere dinero a ese shard."
    saldo = max(del_mercado)
    if saldo < NECESARIO:
        return f"⚠️ Shard {shard_mercado} tiene ${saldo:,.2f} (< ${NECESARIO:.2f} por operación): el bot será rechazado. Transfiere dinero a ese shard."
    return f"✅ Shard {shard_mercado} tiene ${saldo:,.2f}: alcanza para ~{int(saldo // NECESARIO)} operación(es)."


def shard_del_mercado():
    import mercado   # pública, sin clave
    import time
    m = mercado.mercado_actual(time.time() * 1000)
    if not m:
        return None, None
    d = mercado._get(f"/markets/{m['ticker']}", {})
    return m["ticker"], (d.get("market") or {}).get("exchange_index")


def main():
    from kalshi_api import Kalshi
    k = Kalshi()
    st, b = k.pedir("GET", "/portfolio/balance")
    if st == 200:
        print(f"Saldo TOTAL (todos los shards): ${dinero(b, 'balance') or 0:,.2f}")
    else:
        print(f"saldo total: error {st} {b}")
    ticker, shard = shard_del_mercado()
    print(f"Mercado actual {ticker} → shard {shard}")
    st, d = k.pedir("GET", "/portfolio/subaccounts/balances")
    if st != 200:
        print(f"saldo por shard: error {st} {d}")
        return 1
    filas = filas_shards(d)
    print("\nShard · subcuenta · saldo")
    for e, sub, s in filas:
        marca = "  ← mercado BTC 15m" if e == shard else ""
        print(f"  {e} · {sub} · " + (f"${s:,.2f}" if s is not None else "?") + marca)
    if not filas:
        print("  (respuesta sin filas; cruda abajo)")
    print("\n" + veredicto(filas, shard))
    print("\nRespuesta cruda (para revisar campos):", json.dumps(d)[:800])
    return 0


if __name__ == "__main__":
    sys.exit(main())
