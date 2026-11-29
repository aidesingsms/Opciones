FROM python:3.12-slim
RUN pip install --no-cache-dir tzdata
WORKDIR /app
COPY app/noticias.py app/panel.html /app/
ENV PYTHONUNBUFFERED=1 TZ=America/New_York
CMD ["python", "/app/noticias.py", "/config/config.toml"]
