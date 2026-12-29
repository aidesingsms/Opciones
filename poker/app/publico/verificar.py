#!/usr/bin/env python3
"""Verificador independiente de la baraja del poker. No usa nada de la app: solo Python 3.
Uso: python3 verificar.py registro.json   (el archivo que se descarga al terminar la noche)
Rehace cada mano revisada con la fórmula de formula.txt y dice si cuadra."""
import hashlib
import json
import sys


def h(texto):
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def baraja(mesa, mano, secreto, aportes):
    lista = ",".join(f"{a['id']}:{a['aporte']}" for a in sorted(aportes, key=lambda a: a["id"]) if a["aporte"])
    semilla = h(f"semilla|{mesa}|{mano}|{secreto}|{lista}")
    mazo = [r + p for p in "shdc" for r in "23456789TJQKA"]
    contador = 0
    for i in range(51, 0, -1):
        n = i + 1
        while True:
            x = int(h(f"azar|{semilla}|{contador}")[:8], 16)
            contador += 1
            if x < (2 ** 32 // n) * n:
                break
        k = x % n
        mazo[i], mazo[k] = mazo[k], mazo[i]
    return mazo


def revisar(mesa, m):
    mano, secreto, aportes = m["mano"], m["secreto"], m["aportes"]
    mazo = baraja(mesa, mano, secreto, aportes)
    malos = []
    sello = h(f"secreto|{mesa}|{mano}|{secreto}")
    if sello != m["selloSecreto"]:
        malos.append("el secreto no coincide con su sello")
    for a in aportes:
        if a["aporte"] and h(f"aporte|{mesa}|{mano}|{a['id']}|{a['aporte']}") != a["sello"]:
            malos.append(f"el azar de {a['id']} no coincide con su sello")
    cartas = [h(f"carta|{p}|{c}|" + h(f"sal|{secreto}|{p}")) for p, c in enumerate(mazo)]
    lista = ",".join(f"{a['id']}:{a['sello']}:{a['aporte'] or ''}" for a in sorted(aportes, key=lambda a: a["id"]))
    if h(f"mano|{mesa}|{mano}|{sello}|{lista}|" + ",".join(cartas) + "|" + ",".join(o["id"] for o in m["orden"])) != m["codigo"]:
        malos.append("el código de la mano no coincide")
    return mazo, malos


def main():
    registro = json.load(open(sys.argv[1], encoding="utf-8"))
    fallas = 0
    for m in registro["manos"]:
        corto = m["codigo"][:8].upper()
        if not m.get("secreto"):
            print(f"Mano {m['mano']}  código {corto}  (nadie pidió revisarla)")
            continue
        mazo, malos = revisar(registro["mesa"], m)
        fallas += bool(malos)
        n = len(m["orden"])
        print(f"Mano {m['mano']}  código {corto}  {'NO CUADRA: ' + '; '.join(malos) if malos else 'CORRECTA'}")
        for j, quien in enumerate(m["orden"]):
            print(f"   {quien['nombre']}: {mazo[j]} {mazo[j + n]}")
        print("   Mesa:", *(mazo[2 * n + i] for i in (1, 2, 3, 5, 7)))
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
