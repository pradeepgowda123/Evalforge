FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY engine ./engine
COPY backend ./backend
COPY datasets ./datasets

RUN pip install --no-cache-dir -e ./engine \
    && pip install --no-cache-dir -r ./backend/requirements.txt

EXPOSE 8000

CMD ["sh", "-c", "alembic -c backend/alembic.ini upgrade head && uvicorn backend.app.main:app --host 0.0.0.0 --port 8000"]
