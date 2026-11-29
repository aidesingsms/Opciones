# Shows the SHAPE of the Webull answers the panel still needs (calendars, sectors, IV inputs), compactly.
# Runs inside the "datos" container (same keys and saved token). Prints market data only: no keys, no token.
import json, logging, os, sys
from datetime import datetime, timedelta, timezone
from webull.core.client import ApiClient
from webull.data.data_client import DataClient

api = ApiClient(os.environ['WEBULL_APP_KEY'], os.environ['WEBULL_APP_SECRET'], 'us')
api.set_token_dir('/data/webull-token')
api.set_stream_logger(stream=sys.stderr, log_level=logging.CRITICAL)
d = DataClient(api)

def short(x, depth=0):
    if isinstance(x, list):
        return [short(v, depth + 1) for v in x[:2]] + ([f'... ({len(x)} en total)'] if len(x) > 2 else [])
    if isinstance(x, dict):
        return {k: short(v, depth + 1) for k, v in list(x.items())[:25]}
    if isinstance(x, str) and len(x) > 60: return x[:60] + '…'
    return x

def show(title, fn):
    print(f'\n##### {title}')
    try:
        r = fn(); body = r.json() if hasattr(r, 'json') else r
        print(json.dumps(short(body), ensure_ascii=False))
        return body
    except Exception as e:
        m = str(e); print('ERROR:', (m.split('Msg:')[-1].split(', RequestID')[0] if 'Msg:' in m else type(e).__name__)[:200])

today = datetime.now(timezone.utc).date()
show('1 calendario economico', lambda: d.fundamentals.get_economic_calendars(region='US', start_date=str(today), end_date=str(today + timedelta(days=7))))
show('2 resultados AAPL', lambda: d.fundamentals.get_earnings_calendar('AAPL'))
sec = show('3 sectores', lambda: d.screener.get_market_sectors('US_STOCK'))
try:
    rows = sec if isinstance(sec, list) else (sec.get('data') or sec.get('result') or sec.get('list') or [])
    sid = rows[0].get('sector_id') or rows[0].get('id')
    show('4 detalle de un sector', lambda: d.screener.get_market_sectors_detail(sid, 'US_STOCK', page_size=5))
except Exception as e:
    print('\n##### 4 detalle de un sector\n(sin id de sector:', type(e).__name__, ')')
show('5 velas diarias SPY', lambda: d.market_data.get_batch_history_bar(['SPY'], 'US_STOCK', 'D', count='3'))
start = str(today + timedelta(days=5)); end = str(today + timedelta(days=12))
ch = show('6 contratos SPY 5-12 dias', lambda: d.instrument.get_option_contracts(underlying_symbols='SPY', end_date=start, page_size=6))
try:
    rows = ch if isinstance(ch, list) else (ch.get('data') or ch.get('result') or [])
    syms = ','.join(r['symbol'] for r in rows[:3])
    show('7 snapshot opciones (IV?)', lambda: d.option_market_data.get_option_snapshot(syms, 'US_OPTION'))
except Exception as e:
    print('\n##### 7 snapshot opciones\n(sin contratos:', type(e).__name__, ')')
show('8 fear & greed', lambda: d.screener.get_fear_and_greed_index())
print('\n=== FIN EXPLORACION ===')
