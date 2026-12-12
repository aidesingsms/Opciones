"""0DTE · salida en la parcial · entradas hasta 12:30 · solo los tickers "ganadores" (SPY, QQQ, MSFT, IWM, AAPL).
Ojo: esos tickers se eligieron con estos mismos 20 días → el resultado completo está inflado. Por eso:
  - prueba hacia adelante: se eligen los ganadores con la 1.ª mitad y se miden en la 2.ª (que no se usó para elegir)
  - comparación con la cinta real de opciones de SPY y QQQ (precios verdaderos, desde el 25-nov)
Uso: python3 backtest_0dte_ganadores.py
"""
import contextlib, io, statistics as st
with contextlib.redirect_stdout(io.StringIO()):
    import backtest_0dte_corte as C
    import backtest_opciones as Bo
    c1 = Bo.capa1()

GAN = ["SPY", "QQQ", "MSFT", "IWM", "AAPL"]
L = [o for o in C.R if o["m0"] <= 750]
print("=== Con los 5 ganadores elegidos con TODOS los días (resultado inflado) ===")
g, cap = C.informe("Hasta 12:30 · SPY QQQ MSFT IWM AAPL", [o for o in L if o["tk"] in GAN])
print("\n  día por día: ganancia · capital máximo a la vez · posiciones a la vez")
for d in sorted(g):
    print(f"   {d} {g[d]:>+7,.0f} US$ · {cap[d][0]:>5,.0f} US$ · {cap[d][1]}")

dias = sorted({o["dia"] for o in L}); mitad = dias[len(dias) // 2]
A, B = [o for o in L if o["dia"] < mitad], [o for o in L if o["dia"] >= mitad]
sel = [tk for tk in sorted({o["tk"] for o in A}) if sum(o["r"] for o in A if o["tk"] == tk) > 0 and sum(1 for o in A if o["tk"] == tk) >= 5]
print(f"\n=== Prueba hacia adelante: ganadores de la 1.ª mitad (hasta {mitad}): {', '.join(sel)} ===")
for nom, LL in (("1.ª mitad (donde se eligieron)", [o for o in A if o["tk"] in sel]), ("2.ª mitad (días nuevos)", [o for o in B if o["tk"] in sel]),
                ("2.ª mitad · todos los tickers", B)):
    print(f"  {nom}: {len(LL)} trades · {sum(o['r'] for o in LL):+,.0f} US$ · {st.mean(o['r'] for o in LL):+.1f} por trade")
print("  ¿siguieron ganando en la 2.ª mitad?", " · ".join(f"{tk} {sum(o['r'] for o in B if o['tk'] == tk):+,.0f}" for tk in sel))

R = [x for x in c1 if x["t_ent"].hour * 60 + x["t_ent"].minute <= 750]
print(f"\n=== Cinta REAL (SPY, QQQ, desde el 25-nov) hasta 12:30 ===")
for tk in ("SPY", "QQQ"):
    v = [x["parcial"] for x in R if x["ticker"] == tk]
    print(f"  {tk}: {len(v)} trades · vender en parcial {sum(v):+,.0f} US$ · ganan {sum(a > 0 for a in v)}/{len(v)}")
m = {o["dia"] + o["tk"] + str(o["m0"]): o for o in C.R}
