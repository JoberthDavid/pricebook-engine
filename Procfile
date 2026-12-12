web: python manage.py migrate --noinput && gunicorn config.wsgi --timeout 120 --log-file -
worker: python manage.py run_worker
