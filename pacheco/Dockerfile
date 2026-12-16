FROM python:3.12-slim
RUN pip install --no-cache-dir tzdata pillow "anthropic>=1.1,<2"
WORKDIR /app
CMD ["python", "-u", "/app/servidor.py"]
