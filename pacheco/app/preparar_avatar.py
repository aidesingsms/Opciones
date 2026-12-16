"""Recorta la foto de frente para el avatar (cara.jpg, 600x720) y el icono de la app (icono.png, 512)."""
import sys

from PIL import Image, ImageOps

ORIGEN, DESTINO = sys.argv[1], sys.argv[2]
# Recorte como fracción de la foto: cara y hombros, proporción 5:6.
X0, X1, Y0, Y1 = 0.13, 0.80, 0.095, 0.695

img = ImageOps.exif_transpose(Image.open(ORIGEN)).convert("RGB")
w, h = img.size
cara = img.crop((int(w * X0), int(h * Y0), int(w * X1), int(h * Y1))).resize((600, 720), Image.LANCZOS)
cara.save(f"{DESTINO}/cara.jpg", quality=88)
lado = 512
icono = cara.crop((0, 60, 600, 660)).resize((lado, lado), Image.LANCZOS)
icono.save(f"{DESTINO}/icono.png")
print("avatar listo")
