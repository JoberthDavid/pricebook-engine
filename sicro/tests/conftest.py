import pytest


@pytest.fixture(autouse=True)
def _sem_redirecionamento_https(settings):
    """
    Com DEBUG=False o projeto liga SECURE_SSL_REDIRECT, e o cliente de
    teste recebe 301 em vez da resposta. Os testes não dependem disso.
    """
    settings.SECURE_SSL_REDIRECT = False
