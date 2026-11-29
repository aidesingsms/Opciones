# Fase 1 · Registro de gatillos y resultados

Guarda cada gatillo del motor con su contexto (GEX, VWAP, EMAs, score) y lo sigue
hasta que toca **objetivo**, **stop** o se acaba el tiempo (60 min o 16:00 ET).
Solo lee datos: **nunca coloca órdenes**. Sin dependencias externas (solo Python).

| Archivo | Qué es |
|---|---|
| `registro.py` | Servicio 24/7: lee el motor cada 15 s, registra y sigue gatillos |
| `estadisticas.py` | Acierto, R medio, MFE/MAE por ticker, modo, GEX, score y franja horaria |
| `esquema.sql` | Tablas `gatillos`, `horizontes` (5/15/30/60 min) y `precios` |
| `config.toml` | Fuente del motor y nombres de los campos de tu JSON |
| `prueba_simulada.py` | Simula un día y verifica todo (`python3 prueba_simulada.py`) |

## Instalación en el VPS

```bash
# 1. Copiar la carpeta desde tu PC (PowerShell)
scp -r registro root@2.25.176.106:/opt/opciones/

# 2. En el VPS: probar la lógica
cd /opt/opciones/registro && python3 prueba_simulada.py
```

**3. Ajustar `config.toml`** → `[motor].fuente` con la URL interna del motor
(por ejemplo `http://app:PUERTO/api/estado.json`) y la sección `[mapa]` con los
nombres de tus campos. Verifícalo sin escribir nada:

```bash
docker compose run --rm registro python registro.py /config/config.toml --probar
```

Tiene que listar tus tickers con precio y los gatillos activos.

**4. Agregar el servicio** a `/opt/opciones/docker-compose.yml`, dentro de `services:`

```yaml
  registro:
    build: ./registro
    restart: unless-stopped
    volumes:
      - ./registro/config.toml:/config/config.toml:ro
      - ./registro/datos:/app/datos
    environment:
      - REGISTRO_TOKEN_MOTOR=${REGISTRO_TOKEN_MOTOR:-}
    depends_on: [app]
```

```bash
docker compose up -d --build registro
docker compose logs -f registro          # debe decir "Registro iniciado"
```

## Uso diario

```bash
docker compose exec registro python estadisticas.py /config/config.toml
docker compose exec registro python estadisticas.py /config/config.toml --desde 2026-11-17
```

## Notas

- **Login:** el registrador llama al motor por la red interna de Docker, sin pasar por Nginx.
  Si tu app exige sesión también en `/api/estado.json`, habilita un token y ponlo en
  `REGISTRO_TOKEN_MOTOR` (archivo `.env`), nunca en el código.
- **Versiona tus reglas:** cada vez que cambies la lógica del motor, sube
  `[reglas].version` (MIXTO-v1 → v2) para comparar resultados entre versiones.
- **Precisión:** el seguimiento usa el precio cada 15 s; un pico de pocos segundos
  entre lecturas puede no registrarse.
- **Muestra mínima:** las estadísticas marcan `(muestra < 30)`; no ajustes reglas antes de eso.
- **Respaldo:** la base está en `registro/datos/registro.db`. Cópiala con el snapshot semanal.
