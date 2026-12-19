"""bot-pm v14 (18-dic-2026, aprobado por Orlando): el precio sale del bbo (al momento); el libro, que Polymarket
actualiza cada ~30 s, solo se combina si tiene ≤ 10 s. Reemplazos exactos; correrlo dos veces no duplica nada."""
import sys

p = sys.argv[1] if len(sys.argv) > 1 else "/opt/polymarket/bot/bot_pm.py"
s = open(p).read()
if "bot-pm v14" in s:
    print("sin cambios (ya tiene v14)")
    sys.exit(0)


def rep(a, b):
    global s
    if s.count(a) != 1:
        sys.exit(f"ABORTO: el texto de referencia aparece {s.count(a)} veces: {a[:70]!r}")
    s = s.replace(a, b)


rep("bot-pm v12 · bot-pm v13\n", "bot-pm v12 · bot-pm v13 · bot-pm v14\n")
rep("v13 (15-dic-2026): cada revisión de una ventana bloqueada queda en datos/revisiones.csv.\n",
    "v13 (15-dic-2026): cada revisión de una ventana bloqueada queda en datos/revisiones.csv.\n"
    "v14 (18-dic-2026): el precio sale del bbo (al momento); el libro, que Polymarket actualiza cada ~30 s, solo cuenta si tiene ≤ 10 s.\n")
rep("POLVO = 1.0 ", "LIBRO_MAX_EDAD = 10.0                                       # v14: segundos; un libro más viejo se ignora\nPOLVO = 1.0 ")
rep('''    def precios(self, slug, necesito):
        """v10: (bid, ask) reales para `necesito` contratos: recorre el libro sin las órdenes de polvo y devuelve el
        primer precio donde se junta esa cantidad. Si el libro falla, cae al BBO (que puede traer polvo)."""
        try:
            d = (self.c.markets._client.get(f"/v1/markets/{slug}/book", authenticated=True) or {}).get("marketData") or {}
        except Exception:
            m = self.bbo(slug)
            return num(m.get("bestBid")), num(m.get("bestAsk"))
''', '''    def precios(self, slug, necesito):
        """v14: (bid, ask) para `necesito` contratos. El precio sale del bbo (al momento). El libro sin polvo (v10) solo se
        combina si tiene ≤ LIBRO_MAX_EDAD s: para comprar el más alto, para vender el más bajo. Si el bbo falla, el libro."""
        try:
            m = self.bbo(slug)
            bb, ba = num(m.get("bestBid")), num(m.get("bestAsk"))
        except Exception:
            bb = ba = None
        try:
            d = (self.c.markets._client.get(f"/v1/markets/{slug}/book", authenticated=True) or {}).get("marketData") or {}
        except Exception:
            d = {}
''')
rep('''                if junto >= necesito:
                    return px
            return None
        return nivel(d.get("bids")), nivel(d.get("offers"))
''', '''                if junto >= necesito:
                    return px
            return None
        return combinar_precios(bb, ba, nivel(d.get("bids")), nivel(d.get("offers")), edad_libro(d))
''')
i = s.index("\nclass ")
s = s[:i] + '''

def edad_libro(md, ahora=None):
    """v14: segundos desde la última actualización del libro (marketData.transactTime); None si no la trae."""
    t = (md or {}).get("transactTime")
    if not t:
        return None
    try:
        ts = datetime.fromisoformat(t.rstrip("Z")[:26] + "+00:00").timestamp()
    except ValueError:
        return None
    return (time.time() if ahora is None else ahora) - ts


def combinar_precios(bbo_bid, bbo_ask, libro_bid, libro_ask, edad_libro):
    """v14: (bid, ask). Sin bbo, el libro. Con bbo: el libro solo si es reciente, y de forma prudente
    (para comprar el precio más alto de los dos, para vender el más bajo)."""
    if bbo_bid is None and bbo_ask is None:
        return libro_bid, libro_ask
    if edad_libro is None or edad_libro > LIBRO_MAX_EDAD:
        return bbo_bid, bbo_ask
    bids = [x for x in (bbo_bid, libro_bid) if x is not None]
    asks = [x for x in (bbo_ask, libro_ask) if x is not None]
    return (min(bids) if bids else None), (max(asks) if asks else None)
''' + s[i:]
compile(s, p, "exec")
open(p, "w").write(s)
print("parche v14 aplicado")
