"""Acesso à API com o JWT do manifold-api (EdDSA, JWKS, audience, scopes)."""

import base64
import time
import urllib.error
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from security import jwks
from security.jwks import jwks_client

pytestmark = [pytest.mark.real_auth, pytest.mark.django_db]

KID = "teste-ed25519"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _jwk(private_key, kid=KID) -> dict:
    raw = private_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {"kty": "OKP", "crv": "Ed25519", "use": "sig", "alg": "EdDSA", "kid": kid, "x": _b64(raw)}


@pytest.fixture
def key(settings, monkeypatch):
    settings.MANIFOLD_JWKS_URL = "http://manifold.test/.well-known/jwks.json"
    settings.MANIFOLD_JWT_ISSUER = "manifold-api"
    settings.MANIFOLD_JWT_AUDIENCE = "pricebook-engine"
    private_key = Ed25519PrivateKey.generate()
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        return {"keys": [_jwk(private_key)]}

    monkeypatch.setattr(jwks, "fetch", fetch)
    jwks_client.clear_cache()
    yield private_key, calls
    jwks_client.clear_cache()


def token(private_key, *, scopes=("sicro:read",), sub="user:7", aud="pricebook-engine", iss="manifold-api",
          exp=300, kid=KID, alg="EdDSA", drop=()):  # fmt: skip
    now = int(time.time())
    payload = {"iss": iss, "sub": sub, "aud": aud, "scope": list(scopes), "iat": now, "exp": now + exp,
               "jti": str(uuid.uuid4())}  # fmt: skip
    for claim in drop:
        payload.pop(claim)
    if alg != "EdDSA":
        return jwt.encode(payload, "segredo", algorithm=alg, headers={"kid": kid})
    return jwt.encode(payload, private_key, algorithm="EdDSA", headers={"kid": kid})


def get(client, path, value=None):
    headers = {"HTTP_AUTHORIZATION": f"Bearer {value}"} if value else {}
    return client.get(path, HTTP_ACCEPT="application/json", **headers)


def test_without_token_is_401(client, key):
    response = get(client, "/composicoes/")
    assert response.status_code == 401
    assert response["WWW-Authenticate"] == "Bearer"


def test_valid_token_with_the_scope_of_the_app(client, key):
    private_key, calls = key
    assert get(client, "/composicoes/", token(private_key)).status_code == 200
    assert get(client, "/precos-asfalticos/", token(private_key, scopes=["anp:read"])).status_code == 200
    assert get(client, "/indices-reajustamento/", token(private_key, scopes=["indices:read"])).status_code == 200
    assert get(client, "/validacoes-composicoes/", token(private_key, scopes=["validations:read"])).status_code == 200
    assert len(calls) == 1  # JWKS em cache


def test_scope_of_another_app_is_403(client, key):
    private_key, _ = key
    assert get(client, "/precos-asfalticos/", token(private_key, scopes=["sicro:read"])).status_code == 403
    assert get(client, "/composicoes/", token(private_key, scopes=["anp:read"])).status_code == 403


def test_service_subject_is_accepted_and_others_are_not(client, key):
    private_key, _ = key
    assert get(client, "/composicoes/", token(private_key, sub="service:3")).status_code == 200
    assert get(client, "/composicoes/", token(private_key, sub="admin")).status_code == 401
    assert get(client, "/composicoes/", token(private_key, sub="user:")).status_code == 401


@pytest.mark.parametrize(
    "changes",
    [
        {"aud": "budget-engine"},
        {"iss": "outro"},
        {"exp": -10},
        {"kid": "desconhecida"},
        {"alg": "HS256"},
        {"drop": ("jti",)},
        {"scopes": ["", "sicro:read"]},
    ],
)
def test_invalid_tokens_are_401(client, key, changes):
    private_key, _ = key
    assert get(client, "/composicoes/", token(private_key, **changes)).status_code == 401


def test_token_signed_by_another_key_is_401(client, key):
    assert get(client, "/composicoes/", token(Ed25519PrivateKey.generate())).status_code == 401


@pytest.mark.parametrize(
    "changes, reason",
    [
        ({"aud": "budget-engine"}, "audience diferente de 'pricebook-engine'"),
        ({"iss": "outro"}, "issuer diferente de 'manifold-api'"),
        ({"exp": -10}, "expirado"),
        ({"kid": "desconhecida"}, "Chave de assinatura desconhecida."),
        ({"drop": ("jti",)}, "falta a claim 'jti'"),
    ],
)
def test_the_reason_is_in_the_response(client, key, changes, reason):
    private_key, _ = key
    response = get(client, "/composicoes/", token(private_key, **changes))
    assert response.json()["detail"] == f"Token JWT inválido: {reason}"


def test_bad_authorization_header_is_401(client, key):
    response = client.get("/composicoes/", HTTP_AUTHORIZATION="Token abc", HTTP_ACCEPT="application/json")
    assert response.status_code == 401


def test_jwks_unavailable_is_503(client, key, monkeypatch):
    private_key, _ = key

    def down(url, timeout):
        raise urllib.error.URLError("fora do ar")

    monkeypatch.setattr(jwks, "fetch", down)
    jwks_client.clear_cache()
    assert get(client, "/composicoes/", token(private_key)).status_code == 503


def test_jwks_not_configured_is_503(client, key, settings):
    private_key, _ = key
    settings.MANIFOLD_JWKS_URL = ""
    jwks_client.clear_cache()
    assert get(client, "/composicoes/", token(private_key)).status_code == 503


def test_api_root_needs_a_token_only(client, key):
    private_key, _ = key
    assert get(client, "/").status_code == 401
    assert get(client, "/", token(private_key, scopes=["anp:read"])).status_code == 200


def test_admin_keeps_the_django_login(admin_client, settings):
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    assert admin_client.get("/admin/").status_code == 200
