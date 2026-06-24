FROM python:3.11-slim

WORKDIR /code
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY main.py .

# App Service injeta a porta em $PORT (default 8000 local).
ENV PORT=8000 WEB_CONCURRENCY=2 GUNICORN_TIMEOUT=240
EXPOSE 8000
CMD ["sh", "-c", "gunicorn main:app -k uvicorn.workers.UvicornWorker -w ${WEB_CONCURRENCY} -b 0.0.0.0:${PORT} --timeout ${GUNICORN_TIMEOUT}"]
