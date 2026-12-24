
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home nicat

COPY backend /app/backend
COPY data /app/data

WORKDIR /app/backend

# Build static assets without injecting production secrets.
RUN DJANGO_SETTINGS_MODULE=config.settings.base \
    python manage.py collectstatic --noinput

USER nicat

EXPOSE 8000

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--access-logfile", "-"]

FROM runtime AS local
USER root
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0700 -o nicat -g nicat /var/lib/nicat/uploads
USER nicat

# Keep the default production image independent of local tooling.
FROM runtime AS production
