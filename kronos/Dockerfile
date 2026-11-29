# Servicio kronos: simulación Kronos para /oficina/kronos/ (solo lectura, sin órdenes)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2 HF_HUB_DISABLE_TELEMETRY=1
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir numpy pandas einops huggingface_hub safetensors tqdm yfinance
WORKDIR /app
CMD ["python", "servidor.py"]
