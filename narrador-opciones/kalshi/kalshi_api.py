"""kalshi v1 — cliente mínimo de la API de Kalshi con firma de la clave (Ed25519 o RSA-PSS). No imprime claves."""
import base64, json, os, time, urllib.error, urllib.request
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

BASE = "https://api.elections.kalshi.com"
PREFIJO = "/trade-api/v2"


class Kalshi:
    def __init__(self):
        self.kid = os.environ.get("KALSHI_KEY_ID", "")
        pem = base64.b64decode(os.environ.get("KALSHI_PRIVATE_KEY_B64", ""))
        if not self.kid or not pem:
            raise SystemExit("Falta la clave de Kalshi (corre con correr.sh)")
        self.key = serialization.load_pem_private_key(pem, password=None)

    def _firma(self, ts, metodo, ruta):
        msg = (ts + metodo + ruta.split("?")[0]).encode()
        if isinstance(self.key, ed25519.Ed25519PrivateKey):
            sig = self.key.sign(msg)
        elif isinstance(self.key, rsa.RSAPrivateKey):
            sig = self.key.sign(msg, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH), hashes.SHA256())
        else:
            raise SystemExit("Tipo de clave no soportado")
        return base64.b64encode(sig).decode()

    def pedir(self, metodo, ruta, cuerpo=None):
        ruta = PREFIJO + ruta
        ts = str(int(time.time() * 1000))
        h = {"KALSHI-ACCESS-KEY": self.kid, "KALSHI-ACCESS-TIMESTAMP": ts, "KALSHI-ACCESS-SIGNATURE": self._firma(ts, metodo, ruta),
             "Content-Type": "application/json", "User-Agent": "kalshi-bot/1"}
        req = urllib.request.Request(BASE + ruta, method=metodo, headers=h, data=json.dumps(cuerpo).encode() if cuerpo is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, {"error": e.read().decode("utf-8", "replace")[:300]}
