# Webull data bridge: a tiny internal HTTP service (not exposed to the internet) that runs Webull SDK calls.
# POST /tool {"tool": "<webull tool name>", "args": {...}} -> {"ok": true, "data": <webull json>} | {"ok": false, "code", "message"}
# Tool names match the ones the panel already uses (same as the Webull connector), so the panel code stays unchanged.
import inspect, json, logging, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from webull.core.client import ApiClient
from webull.data.data_client import DataClient

KEY, SECRET = os.environ.get('WEBULL_APP_KEY', ''), os.environ.get('WEBULL_APP_SECRET', '')
if not KEY or not SECRET:
    sys.exit('Faltan WEBULL_APP_KEY / WEBULL_APP_SECRET')

api = ApiClient(KEY, SECRET, 'us')
os.makedirs('/data/webull-token', exist_ok=True)
api.set_token_dir('/data/webull-token')
api.set_stream_logger(stream=sys.stderr, log_level=logging.CRITICAL)  # SDK error logs include request headers: keep them off
log = logging.getLogger('puente'); logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')

log.info('Conectando con Webull (si pide aprobación: app de Webull → Menú → Mensajes → OpenAPI Notifications)')
data = DataClient(api)
log.info('Webull listo')

# ---- real-time stream (MQTT): one connection for the whole household, latest snapshot per symbol in memory ----
import threading, uuid
from decimal import Decimal
STREAM = {'connected': False, 'since': None, 'msgs': 0, 'last': None, 'error': None, 'snap': {}}
ETFS = {'SPY', 'QQQ', 'IWM'}
SYMS = [s for s in os.environ.get('STREAM_SYMBOLS', 'SPY,QQQ,IWM,TSLA,NVDA,SPCX,AAPL,AMZN,GOOGL,MSFT,META,AMD,MRVL,MSTR,PLTR,MU').split(',') if s]

def _f(v):
    return float(v) if isinstance(v, Decimal) else v

def start_stream():
    from webull.data.data_streaming_client import DataStreamingClient
    from webull.data.quotes.subscribe.snapshot_result import SnapshotResult
    c = DataStreamingClient(KEY, SECRET, 'us', uuid.uuid4().hex)
    c.set_token_dir('/data/webull-token')

    def on_connect(client, api_client, session_id):
        STREAM.update(connected=True, since=int(time.time() * 1000), error=None)
        etf = [s for s in SYMS if s in ETFS]; stk = [s for s in SYMS if s not in ETFS]
        if etf: client.subscribe(etf, 'US_ETF', ['SNAPSHOT'])
        if stk: client.subscribe(stk, 'US_STOCK', ['SNAPSHOT'])
        log.info('Streaming conectado: %d símbolos', len(SYMS))

    def on_message(client, topic, d):
        if not isinstance(d, SnapshotResult): return
        sym = d.basic.symbol
        q = STREAM['snap'].get(sym, {'symbol': sym})
        if d.price is not None:
            q['price'] = str(_f(d.price)); q['close'] = q['price']
        if d.last_trade_time: q['last_trade_time'] = d.last_trade_time
        if d.change_ratio is not None: q['change_ratio'] = str(_f(d.change_ratio))
        if d.volume is not None: q['volume'] = str(_f(d.volume))
        if d.high is not None: q['high'] = str(_f(d.high))
        if d.low is not None: q['low'] = str(_f(d.low))
        if d.pre_close is not None: q['pre_close'] = str(_f(d.pre_close))
        if d.ext_price is not None: q['extend_hour_last_price'] = str(_f(d.ext_price))
        if d.ext_trade_time: q['extend_hour_last_trade_time'] = d.ext_trade_time
        q['trade_status'] = d.basic.trading_session or q.get('trade_status')
        q['stream_at'] = int(time.time() * 1000)
        STREAM['snap'][sym] = q; STREAM['msgs'] += 1; STREAM['last'] = q['stream_at']

    c.on_connect_success = on_connect
    c.on_quotes_message = on_message

    def run():
        while True:
            try:
                c.connect_and_loop_forever()
            except Exception as e:
                STREAM.update(connected=False, error=type(e).__name__ + ': ' + str(e)[:150])
                log.info('Streaming desconectado (%s); reintento en 30 s', STREAM['error'])
            STREAM['connected'] = False
            time.sleep(30)
    threading.Thread(target=run, name='stream', daemon=True).start()

if os.environ.get('WEBULL_STREAM', '1') == '1':
    try: start_stream()
    except Exception as e: STREAM['error'] = type(e).__name__ + ': ' + str(e)[:150]; log.info('Streaming no disponible: %s', STREAM['error'])

M, O, I, F, S, N = data.market_data, data.option_market_data, data.instrument, data.fundamentals, data.screener, data.news
TOOLS = {
    'get_stock_snapshot': M.get_snapshot,
    'get_stock_bars': M.get_batch_history_bar,
    'get_stock_tick': M.get_tick,
    'get_stock_quotes': M.get_quotes,
    'get_stock_footprint': M.get_footprint,
    'get_option_contracts': I.get_option_contracts,
    'get_option_snapshot': O.get_option_snapshot,
    'get_option_tick': O.get_option_tick,
    'get_option_bars': O.get_option_history_bars,
    'get_stock_capital_flow': F.get_capital_flow,
    'get_stock_earnings_calendar': F.get_earnings_calendar,
    'get_insider_transactions': F.get_insider_transactions,
    'get_macroeconomic_calendar': F.get_economic_calendars,
    'get_stock_unusual_activities': S.get_stock_unusual_activities,
    'get_market_sectors': S.get_market_sectors,
    'get_market_sectors_detail': S.get_market_sectors_detail,
    'get_fear_and_greed': S.get_fear_and_greed_index,
    'get_stock_news': N.get_stock_news,
    'search_news': N.get_news_search,  # search-news v1: noticias por tema (keyword, start_date, end_date)
    'get_analyst_rating': I.get_analyst_rating,
    'get_analyst_target_price': I.get_analyst_target_price,
}


# extras-webull v1 — futuros y NOII; busca cada método en las partes del cliente del SDK
def _metodo_sdk(nombre):
    for _a in dir(data):
        if _a.startswith('_'):
            continue
        try:
            _f = getattr(getattr(data, _a), nombre, None)
        except Exception:
            continue
        if callable(_f):
            return _f
    return None

for _tool, _met in {
    'get_futures_snapshot': 'get_futures_snapshot',
    'get_futures_bars': 'get_futures_history_bars',
    'get_futures_tick': 'get_futures_tick',
    'get_futures_depth': 'get_futures_depth',
    'get_futures_instruments': 'get_futures_instrument',
    'get_futures_instrument_by_code': 'get_futures_instrument_by_code',
    'get_stock_noii_snapshot': 'get_noii_snapshot',
    'get_stock_noii_bars': 'get_noii_bars',
}.items():
    _fn = _metodo_sdk(_met)
    if _fn is not None and _tool not in TOOLS:
        TOOLS[_tool] = _fn


def call(tool, args):
    fn = TOOLS.get(tool)
    if not fn:
        return {'ok': False, 'code': 'tool_desconocida', 'message': 'Herramienta no disponible: ' + tool}
    params = inspect.signature(fn).parameters
    kw = {k: v for k, v in (args or {}).items() if k in params and v is not None}
    if tool == 'get_stock_bars' and isinstance(kw.get('symbols'), str):
        kw['symbols'] = [s for s in kw['symbols'].split(',') if s]
    if 'count' in kw: kw['count'] = str(kw['count'])
    if 'page_size' in kw: kw['page_size'] = int(kw['page_size'])
    try:
        r = fn(**kw)
        body = r.json() if hasattr(r, 'json') else r
        return {'ok': True, 'data': body}
    except Exception as e:
        msg = str(e)
        code = 'sin_suscripcion' if 'NOT_SUBSCRIBED' in msg else 'limite' if ('TOO_MANY' in msg or '429' in msg) else 'error_webull'
        # Keep only the server message, never request headers.
        short = msg.split('Msg:')[-1].split(', RequestID')[0].strip()[:200] if 'Msg:' in msg else type(e).__name__
        return {'ok': False, 'code': code, 'message': short}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == '/salud': return self._send(200, {'ok': True})
        if self.path == '/stream':  # latest streamed snapshots (HTTP snapshot field names)
            return self._send(200, {'ok': True, 'connected': STREAM['connected'], 'since': STREAM['since'], 'msgs': STREAM['msgs'],
                                    'last': STREAM['last'], 'error': STREAM['error'], 'data': list(STREAM['snap'].values())})
        self._send(404, {'ok': False})
    def do_POST(self):
        if self.path != '/tool': return self._send(404, {'ok': False})
        try:
            req = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)) or b'{}')
        except Exception:
            return self._send(400, {'ok': False, 'code': 'json', 'message': 'JSON inválido'})
        t0 = time.time(); res = call(req.get('tool'), req.get('args') or {})
        if not res['ok']: log.info('%s -> %s (%s) %.0f ms', req.get('tool'), res['code'], res['message'], (time.time() - t0) * 1000)
        self._send(200, res)

if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', 8000), H).serve_forever()
