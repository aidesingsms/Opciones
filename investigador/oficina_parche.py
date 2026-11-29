# investigador v2 — agrega /oficina/investigador a oficina/servidor.py copiando cómo se
# reenvía /oficina/noticias. Reemplazo exacto: si algo no aparece 1 sola vez, no escribe nada.
import ast, re, sys

MARCA = "# investigador v1"


def main(ruta):
    src = open(ruta, encoding="utf-8").read()
    if MARCA in src:
        print("SIN_CAMBIOS")
        return
    L = src.split("\n")
    ref = [i for i, l in enumerate(L) if re.search(r'^\s*if ruta == "/oficina/noticias" or ruta\.startswith\("/oficina/noticias/"\):', l)]
    if len(ref) != 1 or "return self._noticias()" not in L[ref[0] + 1]:
        print(f"NO_ENCONTRADO enrutado={len(ref)}"); sys.exit(3)
    arbol = ast.parse(src)
    fn = [n for n in ast.walk(arbol) if isinstance(n, ast.FunctionDef) and n.name == "_noticias"]
    if len(fn) != 1:
        print(f"NO_ENCONTRADO _noticias={len(fn)}"); sys.exit(3)
    a, b = fn[0].lineno - 1, fn[0].end_lineno
    copia = "\n".join(L[a:b])
    for x, y in (("_noticias", "_investigador"), ("NOTICIAS_URL", "INVESTIGADOR_URL"), ("noticias:8200", "investigador:8300"),
                 ("/oficina/noticias", "/oficina/investigador"), ("Agente de noticias", "Investigador SEC"),
                 ("agente de noticias (servicio 'noticias'", "investigador SEC (servicio 'investigador'")):
        copia = copia.replace(x, y)
    if "noticias" in copia:
        print("NO_ENCONTRADO quedó 'noticias' en la copia"); sys.exit(3)
    sangria = re.match(r"^\s*", L[a]).group(0)
    copia = f"{sangria}{MARCA}\n" + copia
    sr = re.match(r"^\s*", L[ref[0]]).group(0)
    rama = [f'{sr}if ruta == "/oficina/investigador" or ruta.startswith("/oficina/investigador/"):  {MARCA}',
            f"{sr}    return self._investigador()"]
    nuevo = L[:ref[0]] + rama + L[ref[0]:b] + ["", *copia.split("\n")] + L[b:]
    final = "\n".join(nuevo)
    compile(final, ruta, "exec")
    with open(ruta, "r+", encoding="utf-8") as f:
        f.seek(0); f.write(final); f.truncate()
    print("APLICADO")


if __name__ == "__main__":
    main(sys.argv[1])
