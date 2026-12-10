"""
Cliente do manifold-api para calcular uma composição no composition-engine.

    pricebook-engine ──POST {MANIFOLD_API_BASE_URL}{MANIFOLD_CALCULATE_PATH}──▶ manifold-api
        Authorization: Bearer <MANIFOLD_SERVICE_TOKEN>       (ServiceCredential do
        corpo JSON: composition_code, source_file_uf,          Service pricebook-engine)
                    type_system, methodology,
                    monetary_base_date, reference_base_date
                                                               │ JWT aud=composition-engine,
                                                               ▼ scope composition:calculate
                                  composition-engine  POST /compositions/{código}/calculate
                                  resposta: {"composition_id", "reference_base_date", "unit_cost"}

O manifold-api devolve 200 com a resposta do composition-engine, ou 502
com {"detail": "..."} para qualquer erro no destino (inclusive
composição não encontrada). Por isso:

- CalculationError: o cálculo daquela composição falhou (502 ou resposta
  sem custo). A validação dela fica como "erro no cálculo" e as outras
  seguem.
- ManifoldUnavailable: o problema é do caminho, não da composição
  (configuração ausente, credencial recusada, rede). O pedido para.

Sem biblioteca nova: usa urllib, da biblioteca padrão.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings


class CalculationError(Exception):
    """O cálculo desta composição falhou; as outras podem seguir."""


class ManifoldUnavailable(Exception):
    """Não dá para falar com o composition-engine pelo manifold-api agora."""


@dataclass(frozen=True)
class CalculationContext:
    uf: str
    type_system: str
    methodology: str
    monetary_base_date: date  # mês dos preços
    reference_base_date: date  # mês da estrutura (analítico)


class ManifoldClient:
    def __init__(self, base_url: str, token: str, path: str, timeout: float):
        if not base_url or not token:
            raise ManifoldUnavailable(
                "configure MANIFOLD_API_BASE_URL e MANIFOLD_SERVICE_TOKEN para validar composições"
            )
        self.url = base_url.rstrip("/") + "/" + path.lstrip("/")
        self.token = token
        self.timeout = timeout

    @classmethod
    def from_settings(cls) -> ManifoldClient:
        return cls(
            base_url=getattr(settings, "MANIFOLD_API_BASE_URL", ""),
            token=getattr(settings, "MANIFOLD_SERVICE_TOKEN", ""),
            path=getattr(settings, "MANIFOLD_CALCULATE_PATH", ""),
            timeout=getattr(settings, "MANIFOLD_TIMEOUT", 120),
        )

    def calculate(self, composition_code: str, context: CalculationContext) -> Decimal:
        """Custo unitário da composição calculado pelo composition-engine."""
        body = json.dumps(
            {
                "composition_code": composition_code,
                "source_file_uf": context.uf,
                "type_system": context.type_system,
                "methodology": context.methodology,
                "monetary_base_date": context.monetary_base_date.isoformat(),
                "reference_base_date": context.reference_base_date.isoformat(),
            }
        ).encode()
        request = urllib.request.Request(
            self.url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            detail = _detail(error)
            if error.code in (401, 403):
                raise ManifoldUnavailable(f"o manifold-api recusou a credencial do pricebook-engine: {detail}") from error
            if error.code == 404:
                raise ManifoldUnavailable(f"rota de cálculo não cadastrada no manifold-api ({self.url}): {detail}") from error
            if error.code == 502:
                raise CalculationError(detail or "o composition-engine não calculou a composição") from error
            raise ManifoldUnavailable(f"manifold-api respondeu HTTP {error.code}: {detail}") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ManifoldUnavailable(f"não foi possível falar com o manifold-api: {error}") from error
        except json.JSONDecodeError as error:
            raise CalculationError("resposta do composition-engine não é JSON") from error

        try:
            return Decimal(str(payload["unit_cost"]))
        except (KeyError, TypeError, InvalidOperation) as error:
            raise CalculationError(f"resposta sem custo unitário: {str(payload)[:200]}") from error


def _detail(error: urllib.error.HTTPError) -> str:
    try:
        return str(json.loads(error.read() or b"{}").get("detail", ""))[:500]
    except Exception:
        return ""
