"""
Configuração comum dos testes.

A API exige o JWT do manifold-api (app security). Nos testes, toda
requisição já chega autenticada com todos os scopes, para que cada app
teste as suas rotas sem montar tokens. Os testes da autenticação em si
usam a marca `real_auth` e passam pelo caminho de verdade.
"""

from types import SimpleNamespace

import pytest

ALL_SCOPES = ["sicro:read", "validations:read", "indices:read", "anp:read", "ner:read"]


@pytest.fixture(autouse=True)
def _api_token(request, monkeypatch):
    if request.node.get_closest_marker("real_auth"):
        return
    try:
        from security.authentication import ManifoldJWTAuthentication
    except ImportError:  # job dos parsers: sem Django
        return
    principal = SimpleNamespace(is_authenticated=True, is_anonymous=False, username="user:testes", scopes=ALL_SCOPES)
    payload = {"sub": "user:testes", "scope": ALL_SCOPES}
    monkeypatch.setattr(ManifoldJWTAuthentication, "authenticate", lambda self, request: (principal, payload))
