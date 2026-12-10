FROM python:3.12-slim
RUN pip install --no-cache-dir tzdata
WORKDIR /app
COPY lab.py banco.py /app/
CMD ["python", "-u", "lab.py"]
