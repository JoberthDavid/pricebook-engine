#!/usr/bin/env bash
# Ambiente de desenvolvimento: sobe o worker da fila de processamento e o
# servidor do Django juntos. Ctrl+C encerra os dois.
#
#   ./scripts/dev.sh            # servidor em 127.0.0.1:8003 (a porta que o manifold-api espera)
#   ./scripts/dev.sh 0.0.0.0:8000
#
# O log do worker (app workers) sai no mesmo terminal, com o prefixo [worker]. A fila
# fica no banco de dados: não há Redis nem Celery para subir.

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

python manage.py migrate --noinput

python -u manage.py run_worker > >(sed -u 's/^/[worker] /') 2>&1 &
WORKER_PID=$!  # PID do próprio worker (a saída vai para o sed por substituição de processo)

# Se o worker parar (erro na inicialização, por exemplo), o servidor
# continua no ar, mas nada da fila é processado: avisa bem visível.
(
    while kill -0 "$WORKER_PID" 2>/dev/null; do sleep 5; done
    echo
    echo "[worker] *** O WORKER PAROU: a fila não será processada. Veja o erro acima com o prefixo [worker]."
    echo "[worker] *** Corrija e rode ./scripts/dev.sh de novo (ou python manage.py run_worker em outro terminal)."
) &
WATCH_PID=$!

stop() {
    trap - INT TERM EXIT
    kill "$WATCH_PID" 2>/dev/null || true
    echo
    echo "Encerrando o worker..."
    kill -TERM "$WORKER_PID" 2>/dev/null || true  # termina o arquivo em processamento e sai
    wait "$WORKER_PID" 2>/dev/null || true
}
trap stop INT TERM EXIT

python manage.py runserver "${1:-127.0.0.1:8003}"
