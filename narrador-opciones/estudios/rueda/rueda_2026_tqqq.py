"""Rueda en TQQQ 2026 con el capital mínimo para no quedarse nunca sin efectivo (1 contrato). Uso: python3 rueda_2026_tqqq.py"""
import rueda_2026 as q
from rueda2 import caida


def main() -> None:
    for plazo in q.PLAZOS:
        minimo = next(c for c in range(4000, 12001, 100) if q.simular("TQQQ", plazo, 1.0, c, 1)["corto"] == 0
                      and all(q.simular("TQQQ", plazo, 1.0, c + e, 1)["corto"] == 0 for e in (100, 200, 500)))
        print(f"\n== {plazo}: capital mínimo {minimo:,}")
        for cap, n in ((5000, 1), (minimo, 1), (9000, 1), (9000, None)):
            for mult in ((1.0, .9, 1.1) if cap == 9000 and n else (1.0,)):
                x = q.simular("TQQQ", plazo, mult, cap, n)
                v = [y for _, y in x["curva"]]
                bajo = min(x["curva"], key=lambda z: z[1])
                print(f"  {cap:,} {'1 contrato' if n else 'los que quepan'} x{mult}: {v[-1]:,.0f} ({v[-1] - cap:+,.0f}, {v[-1] / cap - 1:+.1%}) mín {bajo[1]:,.0f} {bajo[0]} "
                      f"caída {caida(v):.0%} · mantener {x['mant'] - cap:+,.0f} caída {caida([y for _, y in x['curva_mant']]):.0%} · primas {x['b']['primas']:+,.0f} · "
                      f"ops {len(x['log'])} asignado {sum(z[2] == 'ASIGNADO' for z in x['log'])} · sin opción {x['sin_op']} (sin efectivo {x['corto']})/{x['dias']} · "
                      f"acciones {x['b']['acciones']} costo {x['b']['costo']:.2f}")
                if cap == 9000 and n and mult == 1:
                    fin = {d[5:7]: y for d, y in x["curva"]}
                    print("    fin de mes", {k: round(y) for k, y in fin.items()})
                    for o, f, m, res in x["log"]:
                        if abs(res) > 200 or m in ("ASIGNADO", "ACCIONES ENTREGADAS"):
                            print(f"    {o['abierta']}→{f} {o['tipo']} {o['strike']:g} cobra {o['credito']:.0f} {m} {res:+.0f}")


if __name__ == "__main__":
    main()
