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


def _reason(exc: InvalidTokenError) -> str:
    """O motivo da recusa, em texto, para a resposta e o log (sem o token)."""
    if isinstance(exc, jwt.ExpiredSignatureError):
        return "expirado"
    if isinstance(exc, jwt.InvalidAudienceError):
        return f"audience diferente de {settings.MANIFOLD_JWT_AUDIENCE!r}"
    if isinstance(exc, jwt.InvalidIssuerError):
        return f"issuer diferente de {settings.MANIFOLD_JWT_ISSUER!r}"
    if isinstance(exc, jwt.InvalidSignatureError):
        return "assinatura não confere com as chaves do JWKS"
    if isinstance(exc, jwt.MissingRequiredClaimError):
        return f"falta a claim {exc.claim!r}"
    if isinstance(exc, jwt.ImmatureSignatureError):
        return "emitido no futuro (relógios diferentes?)"
    return str(exc) or exc.__class__.__name__


class ManifoldJWTAuthentication(BaseAuthentication):
    REQUIRED_CLAIMS = ["iss", "sub", "aud", "scope", "iat", "exp", "jti"]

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
            audience=settings.MANIFOLD_JWT_AUDIENCE,
            issuer=settings.MANIFOLD_JWT_ISSUER,
            options={"require": self.REQUIRED_CLAIMS},
        )

    def authenticate_header(self, request):
        return "Bearer"
