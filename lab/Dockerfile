FROM python:3.12-slim
RUN pip install --no-cache-dir tzdata "anthropic>=1.1,<2"
WORKDIR /app
COPY lab.py banco.py agente.py probar_motor.py /app/
CMD ["python", "-u", "lab.py"]
