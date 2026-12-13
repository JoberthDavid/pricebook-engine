"""GET /massas-unitarias/: massa por unidade dos materiais (sicro.unit_mass).

Parâmetros:
    code__in   códigos dos materiais, separados por vírgula (obrigatório, até 200)
    data_base  AAAA-MM-DD (opcional; sem ela, a mais recente)

Há um analítico por data-base, válido para todas as UFs. Cada material vem
do analítico da data-base pedida ou, se não estiver lá, do mais recente que
o tenha, com "data_base" e "substituted" próprios. Materiais sem
transporte em nenhuma composição carregada não vêm.

"transports" traz, por tipo de via (LN, RP, PV, FO), a composição de
transporte que o SICRO mais usa para o material: é com ela que a cotação
do budget-engine calcula o frete até a obra.
"""

from datetime import date

from rest_framework import status, viewsets
from rest_framework.response import Response

from sicro.api.viewsets import ReadOnly, SicroRead
from sicro.unit_mass import MASS_UNIT, lookup

MAX_CODES = 200


def _decimal_text(value):
    return format(value.normalize(), "f")


class UnitMassViewSet(viewsets.ViewSet):
    permission_classes = [ReadOnly, SicroRead]

    def list(self, request):
        params = request.query_params
        codes = sorted({code.strip().upper() for code in params.get("code__in", "").split(",") if code.strip()})
        if not codes:
            return Response({"code__in": ["Informe ao menos um código."]}, status=status.HTTP_400_BAD_REQUEST)
        if len(codes) > MAX_CODES:
            return Response(
                {"code__in": [f"No máximo {MAX_CODES} códigos por consulta."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data_base = None
        if params.get("data_base"):
            try:
                data_base = date.fromisoformat(params["data_base"])
            except ValueError:
                return Response(
                    {"data_base": ["Use uma data no formato AAAA-MM-DD."]}, status=status.HTTP_400_BAD_REQUEST
                )

        masses = lookup(codes, data_base=data_base)
        return Response({
            "mass_unit": MASS_UNIT,
            "results": [
                {
                    "code": item.code,
                    "unit": item.unit,
                    "mass_per_unit": _decimal_text(item.mass_per_unit),
                    "compositions": item.compositions,
                    "precise": item.precise,
                    "agreeing": item.agreeing,
                    "consistent": item.consistent,
                    "data_base": item.data_base.isoformat(),
                    "substituted": item.substituted,
                    "transports": [
                        {
                            "via": option.via,
                            "code": option.code,
                            "description": option.description,
                            "unit": option.unit,
                            "compositions": option.compositions,
                        }
                        for option in item.transports
                    ],
                }
                for item in (masses[code] for code in codes if code in masses)
            ],
        })
