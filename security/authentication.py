"""Autenticação das requisições à API por JWT EdDSA emitido pelo manifold-api."""

import logging
from types import SimpleNamespace

import jwt
from django.conf import settings
from jwt.exceptions import InvalidTokenError, PyJWTError
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication, get_authorization_header

from security.exceptions import AuthenticationServiceUnavailable
from security.jwks import JWKSUnavailableError, jwks_client

logger = logging.getLogger(__name__)

# "user:<id>" quando um usuário chama pelo manifold-api; "service:<id>"
# quando é um serviço (o composition-engine, por exemplo).
SUBJECT_PREFIXES = ("user:", "service:")


def _reason(exc: InvalidTokenError, audience: str | None = None) -> str:
    """O motivo da recusa, em texto, para a resposta e o log (sem o token)."""
    if isinstance(exc, jwt.ExpiredSignatureError):
        return "expirado"
    if isinstance(exc, jwt.InvalidAudienceError):
        return f"audience diferente de {(audience or settings.MANIFOLD_JWT_AUDIENCE)!r}"
    if isinstance(exc, jwt.InvalidIssuerError):
        return f"issuer diferente de {settings.MANIFOLD_JWT_ISSUER!r}"
    if isinstance(exc, jwt.InvalidSignatureError):
        return "assinatura não confere com as chaves do JWKS"
    if isinstance(exc, jwt.MissingRequiredClaimError):
        return f"falta a claim {exc.claim!r}"
    if isinstance(exc, jwt.ImmatureSignatureError):
        return "emitido no futuro (relógios diferentes?)"
    return str(exc) or exc.__class__.__name__


REQUIRED_CLAIMS = ["iss", "sub", "aud", "scope", "iat", "exp", "jti"]


def decode(token: str, audience: str | None = None) -> dict:
    """
    Confere um JWT do Manifold (EdDSA, chave do JWKS, issuer, audience,
    validade e claims obrigatórias) e devolve as claims. A audience
    padrão é a da API (MANIFOLD_JWT_AUDIENCE); o login integrado do
    admin usa a sua (MANIFOLD_ADMIN_AUDIENCE). Erros: InvalidTokenError
    e JWKSUnavailableError.
    """
    header = jwt.get_unverified_header(token)
    if header.get("alg") != "EdDSA":
        raise InvalidTokenError("Algoritmo JWT não permitido.")
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        raise InvalidTokenError("O token JWT não possui kid válido.")
    try:
        jwk = jwks_client.get_key(kid)
    except KeyError as exc:
        raise InvalidTokenError("Chave de assinatura desconhecida.") from exc
    try:
        public_key = jwt.PyJWK.from_dict(jwk).key
    except PyJWTError as exc:
        raise InvalidTokenError("Chave pública JWKS inválida.") from exc
    return jwt.decode(
        token,
        key=public_key,
        algorithms=["EdDSA"],
        audience=audience or settings.MANIFOLD_JWT_AUDIENCE,
        issuer=settings.MANIFOLD_JWT_ISSUER,
        options={"require": REQUIRED_CLAIMS},
    )


class ManifoldJWTAuthentication(BaseAuthentication):
    REQUIRED_CLAIMS = REQUIRED_CLAIMS

    def authenticate(self, request):
        authorization = get_authorization_header(request).split()
        if not authorization:
            return None
        if len(authorization) != 2 or authorization[0].lower() != b"bearer":
            raise exceptions.AuthenticationFailed("Cabeçalho Authorization inválido.")
        try:
            token = authorization[1].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise exceptions.AuthenticationFailed("Token de autenticação inválido.") from exc

        try:
            payload = self._decode_token(token)
        except JWKSUnavailableError as exc:
            raise AuthenticationServiceUnavailable() from exc
        except InvalidTokenError as exc:
            reason = _reason(exc)
            logger.warning("JWT recusado: %s", reason)
            raise exceptions.AuthenticationFailed(f"Token JWT inválido: {reason}") from exc

        subject = payload.get("sub")
        if not isinstance(subject, str) or not any(
            subject.startswith(prefix) and len(subject) > len(prefix) for prefix in SUBJECT_PREFIXES
        ):
            raise exceptions.AuthenticationFailed("Subject do token JWT inválido.")

        scopes = payload.get("scope")
        if not isinstance(scopes, list) or not all(isinstance(s, str) and s.strip() for s in scopes):
            raise exceptions.AuthenticationFailed("Scopes do token JWT inválidos.")

        principal = SimpleNamespace(is_authenticated=True, is_anonymous=False, username=subject, scopes=scopes)
        return principal, payload

    def _decode_token(self, token):
        return decode(token)

    def authenticate_header(self, request):
        return "Bearer"


# O motivo de uma recusa, em texto (também usado pelo login integrado).
reason = _reason
