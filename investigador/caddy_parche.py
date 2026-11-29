# investigador v1 — agrega (o quita) la ruta /oficina/investigador en el Caddyfile
# copiando el bloque que ya sirve /oficina/noticias (mismo login). Escribe en el mismo
# archivo (no lo reemplaza) para no romper el montaje del contenedor de Caddy.
import re, sys

INI, FIN = "# investigador v1 inicio", "# investigador v1 fin"


def bloque(lineas, i):
    """Devuelve el índice de la línea que cierra el bloque que abre la línea i."""
    nivel = 0
    for j in range(i, len(lineas)):
        sin_com = re.sub(r"#.*", "", lineas[j])
        nivel += sin_com.count("{") - sin_com.count("}")
        if nivel == 0 and j >= i:
            return j
    return None


def aplicar(ruta):
    txt = open(ruta, encoding="utf-8").read()
    if INI in txt:
        print("SIN_CAMBIOS")
        return
    L = txt.split("\n")
    abre = [i for i, l in enumerate(L) if "{" in l and re.search(r"^\s*(handle_path|handle|route|reverse_proxy)\b.*/oficina/noticias", l)]
    matcher = None
    if not abre:  # caso: matcher con nombre, p. ej. @noticias path /oficina/noticias*
        defs = [i for i, l in enumerate(L) if re.match(r"^\s*@(\S+)\s+.*?/oficina/noticias", l)]
        if len(defs) == 1:
            matcher = re.match(r"^\s*@(\S+)", L[defs[0]]).group(1)
            abre = [i for i, l in enumerate(L) if "{" in l and re.search(rf"^\s*(handle|route|reverse_proxy)\s+@{re.escape(matcher)}\b", l)]
    if len(abre) != 1:
        print(f"NO_ENCONTRADO bloques={len(abre)}")
        sys.exit(3)
    i = abre[0]
    j = bloque(L, i)
    if j is None:
        print("NO_ENCONTRADO llaves")
        sys.exit(3)
    cuerpo = "\n".join(L[i:j + 1])
    if "8200" not in cuerpo and "noticias" not in cuerpo:
        print("NO_ENCONTRADO destino")
        sys.exit(3)
    extra = [l for k, l in enumerate(L) if (k < i or k > j) and "/oficina/noticias" in l and "{" not in l and "}" not in l]
    nuevo = [l.replace("noticias", "investigador").replace(":8200", ":8300") for l in extra + L[i:j + 1]]
    sangria = re.match(r"^\s*", L[i]).group(0)
    insertar = [sangria + INI] + nuevo + [sangria + FIN]
    L[j + 1:j + 1] = insertar
    final = "\n".join(L)
    with open(ruta, "r+", encoding="utf-8") as f:  # mismo inodo
        f.seek(0); f.write(final); f.truncate()
    print("APLICADO")
    print("\n".join(insertar))


def quitar(ruta):
    txt = open(ruta, encoding="utf-8").read()
    nuevo = re.sub(rf"\n[ \t]*{re.escape(INI)}.*?{re.escape(FIN)}[ \t]*", "", txt, flags=re.S)
    if nuevo == txt:
        print("SIN_CAMBIOS")
        return
    with open(ruta, "r+", encoding="utf-8") as f:
        f.seek(0); f.write(nuevo); f.truncate()
    print("QUITADO")


if __name__ == "__main__":
    {"aplicar": aplicar, "quitar": quitar}[sys.argv[1]](sys.argv[2])
