FROM python:3.13-slim
RUN pip install --no-cache-dir tzdata
WORKDIR /app
COPY registro.py estadisticas.py esquema.sql ./
ENV TZ=America/New_York
CMD ["python", "-u", "registro.py", "/config/config.toml"]
