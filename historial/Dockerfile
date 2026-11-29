FROM python:3.12-slim
RUN pip install --no-cache-dir tzdata
WORKDIR /app
COPY historial.py /app/
CMD ["python", "-u", "historial.py"]
