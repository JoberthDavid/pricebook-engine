# Imagem para a VPS (manifold-api/deploy/vps). O Railway não usa este
# arquivo: ele constrói pelo railway.json (Railpack).
#
# A mesma imagem roda o servidor (padrão) e o worker
# (`python manage.py run_worker`).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Os settings exigem estas variáveis já na importação; no build bastam
# valores falsos (o collectstatic não acessa banco nem S3).
RUN SECRET_KEY=build AWS_ACCESS_KEY_ID=build AWS_SECRET_ACCESS_KEY=build \
    AWS_STORAGE_BUCKET_NAME=build AWS_S3_REGION_NAME=us-east-1 \
    python manage.py collectstatic --noinput

RUN useradd --create-home --uid 1000 app && chown -R app /app
USER app

EXPOSE 8000
CMD ["gunicorn", "config.wsgi", "--bind", "0.0.0.0:8000", "--threads", "8", "--timeout", "120", "--access-logfile", "-"]
