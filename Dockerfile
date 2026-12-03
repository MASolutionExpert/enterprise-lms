FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements.txt && useradd --uid 10001 --create-home app && mkdir -p /app/staticfiles && chown app:app /app/staticfiles
COPY --chown=app:app . .
USER app
RUN DJANGO_SECRET_KEY=build-only-secret-not-used-at-runtime-0000000000000000000000 python manage.py collectstatic --noinput
EXPOSE 3000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:3000", "--workers", "3", "--timeout", "60", "--access-logfile", "-", "--error-logfile", "-"]
