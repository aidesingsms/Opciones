# Webull OpenAPI connection test: snapshot, 1-min bars, option chain and option snapshot for SPY.
# Prints only market values and status: never the keys or the token.
import json, os, sys, time, logging
from datetime import datetime, timezone

from webull.core.client import ApiClient
from webull.data.data_client import DataClient

key, secret = os.environ.get('WEBULL_APP_KEY', ''), os.environ.get('WEBULL_APP_SECRET', '')
if not key or not secret:
    sys.exit('Faltan WEBULL_APP_KEY / WEBULL_APP_SECRET en .env')

api = ApiClient(key, secret, 'us')
os.makedirs('/data/webull-token', exist_ok=True)
api.set_token_dir('/data/webull-token')  # token persists between runs
api.set_stream_logger(stream=sys.stderr, log_level=logging.CRITICAL)  # SDK error logs dump request headers (app key, token): keep them off

print('Conectando con Webull… si te llega un aviso en la app de Webull del celular, APRUÉBALO (tienes ~5 min).', flush=True)
data = DataClient(api)

def show(title, fn):
    t0 = time.time()
    try:
        r = fn()
        body = r.json() if hasattr(r, 'json') else r
        print(f'\n✅ {title} ({(time.time()-t0)*1000:.0f} ms)')
        return body
    except Exception as e:
        print(f'\n❌ {title}: {type(e).__name__}: {str(e)[:300]}')
        return None

def rows(x):
    if isinstance(x, list): return x
    if isinstance(x, dict):
        for k in ('result', 'data', 'list'):
            if isinstance(x.get(k), list): return x[k]
    return []

snap = show('Precio SPY (snapshot)', lambda: data.market_data.get_snapshot('SPY', 'US_ETF', extend_hour_required=True))
for q in rows(snap)[:1]:
    lt = q.get('last_trade_time') or q.get('quote_time')
    age = ''
    try: age = f" · hace {(time.time()*1000 - float(lt))/1000:.0f} s"
    except Exception: pass
    print(f"   SPY {q.get('price')} · cambio {q.get('change_ratio')} · vol {q.get('volume')}{age}")
    if not rows(snap): print('   respuesta:', json.dumps(snap)[:400])

bars = show('Velas de 1 min (SPY, AAPL)', lambda: data.market_data.get_batch_history_bar(['SPY', 'AAPL'], 'US_STOCK', 'M1', count='3', real_time_required=True))
for s in rows(bars):
    last = (s.get('result') or [{}])[-1]
    print(f"   {s.get('symbol')}: última vela {last.get('time')} · cierre {last.get('close')} · vol {last.get('volume')}")
if bars is not None and not rows(bars): print('   respuesta:', json.dumps(bars)[:400])

px = None
try: px = float(rows(snap)[0]['price'])
except Exception: pass
today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
chain = show('Cadena de opciones SPY (±1%)', lambda: data.instrument.get_option_contracts(
    underlying_symbols='SPY', end_date=today, strike_price_gte=str(int(px * 0.99)) if px else None,
    strike_price_lte=str(int(px * 1.01) + 1) if px else None, page_size=50))
contracts = rows(chain)
print(f'   {len(contracts)} contratos' + (f" · ejemplo {contracts[0].get('symbol')} vence {contracts[0].get('expiration_date')}" if contracts else ''))
if chain is not None and not contracts: print('   respuesta:', json.dumps(chain)[:400])

if contracts:
    syms = ','.join(c['symbol'] for c in contracts[:5] if c.get('symbol'))
    osnap = show('Snapshot de opciones (gamma, IV, OI)', lambda: data.option_market_data.get_option_snapshot(syms, 'US_OPTION'))
    for q in rows(osnap)[:3]:
        print(f"   {q.get('symbol')}: precio {q.get('price')} · IV {q.get('implied_volatility')} · gamma {q.get('gamma')} · OI {q.get('open_interest')}")
    if osnap is not None and not rows(osnap): print('   respuesta:', json.dumps(osnap)[:400])

print('\n=== FIN PRUEBA WEBULL ===')
