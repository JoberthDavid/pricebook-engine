"""GET /health/: a verificação de saúde do Railway, sem token e sem HTTPS."""

import pytest
from django.conf import settings


@pytest.mark.real_auth
@pytest.mark.django_db
def test_health_without_token_https_or_known_host(client, settings):
    settings.SECURE_SSL_REDIRECT = True
    settings.SECURE_REDIRECT_EXEMPT = [r"^health/$"]

    response = client.get("/health/", HTTP_HOST="healthcheck.railway.app")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    # O resto continua indo para HTTPS.
    assert client.get("/admin/", HTTP_HOST="healthcheck.railway.app").status_code == 301


def test_railway_healthcheck_host_is_allowed():
    assert "healthcheck.railway.app" in settings.ALLOWED_HOSTS
