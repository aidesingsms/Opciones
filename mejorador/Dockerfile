FROM python:3.12-slim
RUN pip install --no-cache-dir tzdata "anthropic>=1.1,<2"
WORKDIR /app
COPY app /app/app
COPY config.toml /app/config.toml
CMD ["python", "-u", "app/main.py"]
