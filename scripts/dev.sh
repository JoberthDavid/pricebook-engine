#!/usr/bin/env bash
# Ambiente de desenvolvimento: sobe o worker do Celery e o servidor do
# Django juntos. Ctrl+C encerra os dois.
#
#   ./scripts/dev.sh            # servidor em 127.0.0.1:8000
#   ./scripts/dev.sh 0.0.0.0:8000
#
# Requer o Redis do REDIS_URL (.env) rodando. O log do worker sai no mesmo
# terminal, com o prefixo [celery].

set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -z "${VIRTUAL_ENV:-}" ]]; then
    for venv in .venv venv; do
        if [[ -f "$venv/bin/activate" ]]; then
            # shellcheck disable=SC1091
            source "$venv/bin/activate"
            break
        fi
    done
fi
if [[ -z "${VIRTUAL_ENV:-}" ]]; then
    echo "Ambiente virtual não encontrado (.venv ou venv). Crie-o e instale o requirements-dev.txt." >&2
    exit 1
fi

if ! python - <<'PY'
import sys
from decouple import config
import redis

try:
    redis.Redis.from_url(config("REDIS_URL")).ping()
except Exception as error:
    print(f"Redis indisponível ({error}).", file=sys.stderr)
    print("Suba o Redis (ex.: sudo systemctl start redis-server) e rode de novo.", file=sys.stderr)
    sys.exit(1)
PY
then
    exit 1
fi

celery -A config worker --loglevel=info --concurrency=2 > >(sed -u 's/^/[celery] /') 2>&1 &
CELERY_PID=$!  # PID do próprio celery (a saída vai para o sed por substituição de processo)

stop() {
    trap - INT TERM EXIT
    echo
    echo "Encerrando o worker do Celery..."
    kill -TERM "$CELERY_PID" 2>/dev/null || true  # desligamento normal: termina a tarefa em andamento
    wait "$CELERY_PID" 2>/dev/null || true
}
trap stop INT TERM EXIT

python manage.py runserver "${1:-127.0.0.1:8000}"
