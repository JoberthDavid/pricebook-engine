"""Massa por unidade dos materiais, tirada dos analíticos do SICRO.

Na seção "Momento de transporte" do relatório analítico, cada material
transportado aparece com a sua massa (t) por unidade do serviço; na seção
de materiais, com a quantidade na unidade dele. A razão das duas, na mesma
composição, é a massa por unidade que o SICRO adotou (ex.: areia e brita,
1,5 t/m³). Não há tabela de densidades no pricebook: o valor é calculado
na leitura a partir do que já foi carregado, por isso acompanha cada
data-base. Material ausente do analítico pedido é buscado no mais
próximo que o tenha (lookup), com o aviso "substituted".

As quantidades do analítico têm 5 casas: com massas pequenas (isopor em
peças, 0,00001 t) o arredondamento distorce a razão em dezenas de por
cento. Por isso só votam as composições "precisas", em que o
arredondamento muda a razão em no máximo 0,5%. Cada uma vota com a sua
razão; o valor adotado é o mais frequente entre os votos que ficam a até
1% uns dos outros. "consistent" diz se esse grupo tem ao menos 80% dos
votos. Sem nenhuma composição precisa, o valor é a estimativa soma das
massas / soma das quantidades, e não é consistente (não se sugere).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from sicro.models import MaterialItem, SourceFile, TransportItem
from sicro.usefuls.choices import ANALITICO

MASS_UNIT = "t"
TOLERANCE = Decimal("0.01")
CONSISTENT_SHARE = Decimal("0.8")
RATIO = Decimal("0.000001")
# Meia unidade da 5ª casa (arredondamento do analítico) e o erro aceito.
HALF_STEP = Decimal("0.000005")
PRECISION = Decimal("0.005")


VIAS = ("LN", "RP", "PV", "FO")


@dataclass(frozen=True)
class TransportOption:
    """Composição de transporte usada para o material num tipo de via."""

    via: str
    code: str
    description: str
    unit: str
    # Composições do analítico que transportam o material por ela.
    compositions: int


@dataclass(frozen=True)
class UnitMass:
    code: str
    unit: str
    mass_per_unit: Decimal
    # Composições com o material transportado; as precisas votam.
    compositions: int
    precise: int
    agreeing: int
    # Data-base do analítico de onde veio (preenchida por lookup).
    data_base: date | None = None
    substituted: bool = False
    # Composição de transporte mais usada em cada tipo de via (LN, RP, PV,
    # FO): é o que leva o material até a obra (cotação posta na obra).
    transports: tuple[TransportOption, ...] = ()

    @property
    def consistent(self) -> bool:
        return self.precise > 0 and Decimal(self.agreeing) >= CONSISTENT_SHARE * self.precise


def analytic_groups(*, data_base: date | None) -> list[tuple[list[SourceFile], bool]]:
    """Analíticos carregados por data-base, na ordem de uso.

    Há um analítico por data-base (vale para todas as UFs). Primeiro o da
    data-base pedida; depois os demais, do mais recente para o mais
    antigo. O segundo valor diz se a data-base difere da pedida.
    """
    groups: dict[date, list[SourceFile]] = defaultdict(list)
    for item in SourceFile.objects.filter(status=True, type_file=ANALITICO).order_by("id"):
        groups[item.data_base].append(item)

    ordered = sorted(groups, key=lambda key: (key != data_base, -key.toordinal()))
    return [(groups[key], bool(data_base) and key != data_base) for key in ordered]


def _group(votes: list[Decimal]) -> tuple[Decimal, int]:
    """Valor mais frequente do maior grupo de votos a até 1% entre si."""
    counts = Counter(votes)
    best = None
    for candidate in counts:
        agreeing = sum(
            count for value, count in counts.items()
            if abs(value - candidate) <= candidate * TOLERANCE
        )
        key = (agreeing, counts[candidate], -candidate)
        if best is None or key > best[0]:
            best = (key, candidate, agreeing)
    return best[1], best[2]


def unit_masses(codes: list[str], files: list[SourceFile]) -> dict[str, UnitMass]:
    if not codes or not files:
        return {}

    consumed: dict[tuple[int, int], tuple[str, str, Decimal]] = {}
    for row in (
        MaterialItem.objects
        .filter(source_files__in=files, generic_item__code__in=codes, input_quantity__gt=0)
        .values_list("composition_id", "generic_item_id", "generic_item__code", "unit__unit", "input_quantity")
        .distinct()
    ):
        composition_id, item_id, code, unit, quantity = row
        consumed.setdefault((composition_id, item_id), (code, unit, quantity))

    # Uma composição vota uma vez por material, mesmo com vários
    # transportes (leito natural, revestimento primário, pavimentado).
    pairs: dict[tuple[int, int], Decimal] = {}
    for composition_id, item_id, mass in (
        TransportItem.objects
        .filter(source_files__in=files, proprietary_item__code__in=codes, input_quantity__gt=0)
        .values_list("composition_id", "proprietary_item_id", "input_quantity")
        .distinct()
    ):
        key = (composition_id, item_id)
        if key in consumed and key not in pairs:
            pairs[key] = mass

    votes: dict[str, list[Decimal]] = defaultdict(list)
    totals: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0), 0])
    units: dict[str, str] = {}
    for key, mass in pairs.items():
        code, unit, quantity = consumed[key]
        units[code] = unit
        total = totals[code]
        total[0] += mass
        total[1] += quantity
        total[2] += 1
        if HALF_STEP / mass + HALF_STEP / quantity <= PRECISION:
            votes[code].append((mass / quantity).quantize(RATIO))

    transports = transport_options(list(totals), files)

    result = {}
    for code, (mass_sum, quantity_sum, count) in totals.items():
        values = votes.get(code, [])
        if values:
            mass, agreeing = _group(values)
        else:
            mass, agreeing = (mass_sum / quantity_sum).quantize(RATIO), 0
        result[code] = UnitMass(
            code=code,
            unit=units[code],
            mass_per_unit=mass,
            compositions=count,
            precise=len(values),
            agreeing=agreeing,
            transports=transports.get(code, ()),
        )
    return result


def transport_options(codes: list[str], files: list[SourceFile]) -> dict[str, tuple[TransportOption, ...]]:
    """Por material, a composição de transporte mais frequente em cada via.

    No SICRO a composição de transporte depende do tipo de material (granel,
    carga seca, betuminoso...) e da via; cada composição do analítico que
    transporta o material vota uma vez por via.
    """
    if not codes or not files:
        return {}
    counts: dict[tuple[str, str], Counter] = defaultdict(Counter)
    labels: dict[str, tuple[str, str]] = {}
    for _composition, material, via, code, description, unit in (
        TransportItem.objects
        .filter(source_files__in=files, proprietary_item__code__in=codes, input_group__in=VIAS)
        .values_list(
            "composition_id", "proprietary_item__code", "input_group",
            "generic_item__code", "generic_description__description", "unit__unit",
        )
        .distinct()
    ):
        if not code:
            continue
        counts[(material, via)][code] += 1
        labels.setdefault(code, (description or "", unit or ""))

    options: dict[str, list[TransportOption]] = defaultdict(list)
    for (material, via), counter in counts.items():
        code, count = min(counter.items(), key=lambda pair: (-pair[1], pair[0]))
        description, unit = labels[code]
        options[material].append(TransportOption(via, code, description, unit, count))
    return {
        material: tuple(sorted(items, key=lambda option: VIAS.index(option.via)))
        for material, items in options.items()
    }


def lookup(codes: list[str], *, data_base: date | None) -> dict[str, UnitMass]:
    """Massa por unidade de cada material, no analítico mais próximo do pedido
    que o tenha (a busca é por material: o analítico da data-base pode não
    trazer todos os materiais)."""
    found: dict[str, UnitMass] = {}
    for files, substituted in analytic_groups(data_base=data_base):
        missing = [code for code in codes if code not in found]
        if not missing:
            break
        for code, mass in unit_masses(missing, files).items():
            found[code] = replace(mass, data_base=files[0].data_base, substituted=substituted)
    return found
