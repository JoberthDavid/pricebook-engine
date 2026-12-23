"""Tabela de referência do ICMS: alíquotas internas e interestaduais.

Vértices: as 27 UFs. Aresta origem → destino:

- origem = destino: alíquota interna da UF (a diagonal da tabela);
- origem no Sul ou no Sudeste, exceto o Espírito Santo, e destino no
  Norte, no Nordeste, no Centro-Oeste ou no Espírito Santo: 7%;
- demais operações interestaduais: 12%.

É a tabela que a migration grava ao criar o grafo; no admin, as alíquotas
podem ser mudadas uma a uma (lista ou matriz).
"""

from decimal import Decimal

UFS = (
    'AC', 'AL', 'AM', 'AP', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MT', 'MS', 'MG', 'PA',
    'PB', 'PR', 'PE', 'PI', 'RN', 'RS', 'RJ', 'RO', 'RR', 'SC', 'SP', 'SE', 'TO',
)

INTERNAL = {
    'AC': '19', 'AL': '20', 'AM': '20', 'AP': '18', 'BA': '20.5', 'CE': '20', 'DF': '20',
    'ES': '17', 'GO': '19', 'MA': '23', 'MT': '17', 'MS': '17', 'MG': '18', 'PA': '19',
    'PB': '20', 'PR': '19.5', 'PE': '20.5', 'PI': '22.5', 'RN': '20', 'RS': '17', 'RJ': '22',
    'RO': '19.5', 'RR': '20', 'SC': '17', 'SP': '18', 'SE': '20', 'TO': '20',
}

# Sul e Sudeste, exceto o Espírito Santo: vendem a 7% para as demais UFs.
SOUTH_SOUTHEAST = frozenset({'MG', 'PR', 'RJ', 'RS', 'SC', 'SP'})

NOTE = 'Tabela de referência (alíquotas internas e interestaduais).'


def reference_rate(origin: str, destination: str) -> Decimal:
    if origin == destination:
        return Decimal(INTERNAL[origin])
    if origin in SOUTH_SOUTHEAST and destination not in SOUTH_SOUTHEAST:
        return Decimal('7')
    return Decimal('12')


def reference_edges():
    """(origem, destino, alíquota) das 729 arestas."""
    return [(origin, destination, reference_rate(origin, destination)) for origin in UFS for destination in UFS]
