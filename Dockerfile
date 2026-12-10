FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Station data is static reference data: bake the migrated, loaded SQLite DB into the image
# so the container needs no database service and no startup steps.
RUN export DJANGO_SECRET_KEY=build-only DJANGO_DEBUG=0 \
 && python manage.py collectstatic --noinput \
 && python manage.py migrate --noinput \
 && python manage.py load_stations

RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "-c", "gunicorn.conf.py"]
