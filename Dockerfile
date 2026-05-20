FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt || \
    pip install --no-cache-dir opensimplex numpy scipy psycopg2-binary pytest fastapi uvicorn

COPY superkino_simulator ./superkino_simulator
COPY web ./web
COPY tests ./tests
COPY pytest.ini .

ENV PYTHONPATH=/app
EXPOSE 8000
CMD ["python", "-m", "superkino_simulator.api.server"]
