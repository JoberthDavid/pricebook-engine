"""
GET /health/: o serviço está no ar e alcança o banco.

Sem autenticação e sem dados: é o que o Railway consulta antes de pôr um
deploy no ar (healthcheckPath no railway.json). Fica fora do
redirecionamento para HTTPS (SECURE_REDIRECT_EXEMPT), porque a consulta
do Railway chega por HTTP, direto no container.
"""

from django.db import connection
from django.http import JsonResponse


def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:  # noqa: BLE001 - qualquer falha do banco é "fora do ar"
        return JsonResponse({"status": "erro", "banco": "inacessível"}, status=503)
    return JsonResponse({"status": "ok"})
