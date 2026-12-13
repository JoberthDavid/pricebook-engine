web: python manage.py migrate --noinput && gunicorn config.wsgi --threads 8 --timeout 120 --log-file -
worker: python manage.py run_worker
