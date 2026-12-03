FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencias primero, para reutilizar la capa mientras no cambien.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN DJANGO_DEBUG=False python manage.py collectstatic --noinput

# Usuario sin privilegios.
RUN useradd --create-home finmicro && mkdir -p /app/data && chown -R finmicro /app
USER finmicro

EXPOSE 8000

CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn finmicroaw.wsgi:application --bind 0.0.0.0:8000 --workers 3"]
