"""Solo lectura: ¿el precio del lado venía cayendo en los 60 s antes de la entrada? (proxy: libro PM en pm_precios.csv)"""
import csv, bisect
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
ET=ZoneInfo("America/New_York"); UTC=ZoneInfo("UTC")
P="/opt/polymarket/datos/pm_precios.csv"
serie={}  # inicio_utc(str HHMM fecha) -> [(t, bid_up, ask_up, px, obj)]
for r in csv.DictReader(open(P)):
    if r["ventana"]!="15m" or r["activo"]!="BTC": continue
    try: t=datetime.strptime(r["ts_utc"],"%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    except: continue
    b=float(r["bid"]) if r["bid"] else None; a=float(r["ask"]) if r["ask"] else None
    if b is None and a is None: continue
    mid=(b+a)/2 if b is not None and a is not None else (b if b is not None else a)
    serie.setdefault(r["slug"],[]).append((t,mid,float(r["px"]),float(r["objetivo"])))
def slug_de(ts_et):
    t=datetime.strptime(ts_et,"%Y-%m-%d %H:%M:%S").replace(tzinfo=ET).astimezone(UTC)
    m=t.minute//15*15; ini=t.replace(minute=m,second=0)
    return "cpc-btc-updown-15m-"+ini.strftime("%Y-%m-%d-%H%Mz"), t
def lado_px(slug,t,lado,atras):
    s=serie.get(slug); 
    if not s: return None
    ts=[x[0] for x in s]; i=bisect.bisect_right(ts,t-timedelta(seconds=atras))-1
    if i<0 or (t-timedelta(seconds=atras)-ts[i]).total_seconds()>20: return None
    m=s[i][1]; return m if lado=="UP" else 1-m
ops=[]
for f,bot in [("/opt/polymarket/kalshi/datos/kalshi_operaciones.csv","K"),("/opt/polymarket/datos/bot_operaciones.csv","P")]:
    for r in csv.DictReader(open(f)):
        if r.get("modo")!="real" or not r.get("pnl") or not r.get("llenado") or float(r["llenado"] or 0)<=0: continue
        if bot=="P" and r.get("ventana")!="15m": continue
        if r["ts_et"]<"2026-12-14": continue
        slug,t=slug_de(r["ts_et"])
        a0=lado_px(slug,t,r["lado"],0); a60=lado_px(slug,t,r["lado"],60); a120=lado_px(slug,t,r["lado"],120)
        pnl=float(r["pnl"]); n=float(r["llenado"]); costo=float(r.get("costo") or 0)
        ops.append(dict(bot=bot,ts=r["ts_et"],lado=r["lado"],a0=a0,a60=a60,a120=a120,pnl=pnl,gano=pnl>0,pc=pnl/n if n else 0))
print("ops reales con pnl:",len(ops),"con precio 60s antes:",sum(1 for o in ops if o["a60"] is not None and o["a0"] is not None))
def tabla(nombre,cond,campo="a60"):
    g={"si":[],"no":[]}
    for o in ops:
        if o["a0"] is None or o[campo] is None: continue
        g["si" if cond(o[campo]-o["a0"]) else "no"].append(o)
    for k,v in g.items():
        if v: print(f"  {nombre} {k:2}: n={len(v):3} acierto={sum(x['gano'] for x in v)/len(v)*100:5.1f}%  pnl/contrato={sum(x['pc'] for x in v)/len(v):+.3f}  pnl={sum(x['pnl'] for x in v):+.2f}")
for umbral in (0.02,0.03,0.05):
    tabla(f"cayó ≥{umbral:.2f} en 60s ", lambda d,u=umbral: d>=u)
    tabla(f"cayó ≥{umbral:.2f} en 120s", lambda d,u=umbral: d>=u,"a120")
print("\npérdidas:")
for o in ops:
    if not o["gano"]: print(" ",o["bot"],o["ts"],o["lado"],"lado 120s/60s/0:",o["a120"],o["a60"],o["a0"],f"{o['pnl']:+.2f}")
print("\n=== subida fuerte del lado antes de entrar (persecución) ===")
ops_ok=[o for o in ops if o["a0"] is not None and o["a120"] is not None]
ops_ok.sort(key=lambda o:o["ts"]); mitad=len(ops_ok)//2
for u in (0.10,0.15,0.20,0.25):
    for nombre,sub in (("todo",ops_ok),("1ª mitad",ops_ok[:mitad]),("2ª mitad",ops_ok[mitad:])):
        si=[o for o in sub if o["a0"]-o["a120"]>=u]; no=[o for o in sub if o["a0"]-o["a120"]<u]
        f=lambda v: f"n={len(v):3} {sum(x['gano'] for x in v)/len(v)*100:5.1f}% {sum(x['pc'] for x in v)/len(v):+.3f}/c" if v else "n=0"
        print(f" subió ≥{u:.2f} en 120s [{nombre:8}] SÍ {f(si)} | NO {f(no)}")
