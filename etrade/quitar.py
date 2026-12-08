#!/usr/bin/env python3
"""etrade v1 — quita lo que agregó el instalador en bot.py o en el Caddyfile (por marcador).
Uso: python3 quitar.py vigia RUTA/bot.py  |  python3 quitar.py caddy RUTA/Caddyfile
Salida: 'QUITADO', 'SIN CAMBIOS' o 'ERROR: ...' (código 1, no escribe nada)."""
import re
import sys


def fallo(msg):
    print("ERROR:", msg)
    sys.exit(1)


def vigia(src):
    n = src
    n, a = re.subn(r"^# etrade v1 — /etrade en Vigía.*?\n\n\n(?=^class Vigia\b)", "", n, flags=re.M | re.S)
    n, b = re.subn(r'^[ \t]+if c == "/etrade":  # etrade v1\n[ \t]+return etrade_cmd\(partes\)\n', "", n, flags=re.M)
    n = n.replace('/reanudar · /etrade\\n"', '/reanudar\\n"')
    if a == 0 and b == 0:
        return None
    if a != 1 or b != 1:
        fallo(f"bloques encontrados: función={a}, rama={b} (se esperaba 1 y 1)")
    compile(n, "bot.py", "exec")
    return n


def caddy(src):
    n, a = re.subn(r"^\t# etrade v1 — conector MCP.*\n\thandle /etrade-mcp/\* \{\n\t\treverse_proxy etrade:8080\n\t\}\n\n?", "", src, flags=re.M)
    if a == 0:
        return None
    if a != 1:
        fallo(f"bloque encontrado {a} veces")
    return n


def main(tipo, ruta):
    src = open(ruta, encoding="utf-8").read()
    nuevo = {"vigia": vigia, "caddy": caddy}[tipo](src)
    if nuevo is None:
        print("SIN CAMBIOS")
        return
    with open(ruta, "r+", encoding="utf-8") as f:  # en sitio (Caddyfile montado como archivo)
        f.seek(0)
        f.write(nuevo)
        f.truncate()
    print("QUITADO")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("vigia", "caddy"):
        fallo("uso: quitar.py vigia|caddy RUTA")
    main(sys.argv[1], sys.argv[2])
