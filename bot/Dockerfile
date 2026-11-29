FROM python:3.12-slim
ENV TZ=America/New_York PYTHONDONTWRITEBYTECODE=1
RUN pip install --no-cache-dir tzdata
WORKDIR /app
COPY bot.py timemachine.py probabilidad.py revision.py analista.py prueba_simulada.py prueba_analista.py config.toml ./
CMD ["python", "-u", "bot.py", "/config/config.toml"]
