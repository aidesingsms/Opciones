FROM python:3.12-slim
RUN pip install --no-cache-dir --root-user-action=ignore webull-openapi-python-sdk
WORKDIR /srv
COPY bridge.py .
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "bridge.py"]
