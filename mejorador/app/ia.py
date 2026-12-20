"""Mejorador v1 — llamadas a Haiku con tope semanal cortado por código."""
import os
from datetime import datetime, timedelta, timezone

USD_MTOK_ENTRADA = 1.0   # Haiku, igual que Noticias
USD_MTOK_SALIDA = 5.0
MARGEN_LLAMADA_USD = 0.05
MAX_TOKENS = 8000


class TopeAlcanzado(Exception):
    pass


class IA:
    def __init__(self, con, cfg, cliente=None):
        self.con, self.cfg, self._cliente = con, cfg, cliente

    def gasto_semana(self) -> float:
        desde = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        return self.con.execute("select coalesce(sum(usd),0) from gasto where ts >= ?", (desde,)).fetchone()[0]

    def _cliente_api(self):
        if self._cliente is None:
            import anthropic
            self._cliente = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
        return self._cliente

    def llamar(self, system: str, user: str) -> tuple:
        if self.gasto_semana() + MARGEN_LLAMADA_USD > self.cfg["tope_semana_usd"]:
            raise TopeAlcanzado(f"gasto semana {self.gasto_semana():.2f} USD")
        r = self._cliente_api().messages.create(
            model=self.cfg["modelo"], max_tokens=MAX_TOKENS,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}])
        u = r.usage
        tin = u.input_tokens + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0)
        costo = tin / 1e6 * USD_MTOK_ENTRADA + u.output_tokens / 1e6 * USD_MTOK_SALIDA
        self.con.execute("insert into gasto values (?, ?)", (datetime.now(timezone.utc).isoformat(), costo))
        self.con.commit()
        return "".join(b.text for b in r.content if getattr(b, "type", "") == "text"), costo
