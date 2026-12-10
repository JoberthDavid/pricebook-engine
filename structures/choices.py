"""
Códigos do domínio: metodologia, tipo de arquivo, sistema, grupos,
classificação monetária e UF.

Movido de `core/usefuls/choices.py` (hoje `sicro/usefuls/choices.py`), que reexporta tudo daqui.
As constantes e as listas de opções (`UF`, `FILE`, `METHODOLOGY`…) são
as mesmas, valor por valor e rótulo por rótulo, porque os models e as
migrations dependem delas. Mudar um rótulo aqui faz o Django pedir uma
migration nova. A única diferença em relação ao original é o rótulo de
`ACRE`, que lá era 'AMAZONAS' (migration 0005; o valor gravado, 'AC',
não muda).

Alguns valores se repetem entre conjuntos diferentes: `SICRO` e
`SANTA_CATARINA` valem 'SC', `MATERIAL` e `MARANHAO` valem 'MA'. As
enumerações no fim do arquivo separam os conjuntos, para que o código
novo não compare um 'SC' com a constante do conjunto errado. Elas
herdam de `str`, então são iguais aos valores gravados no banco
(`Methodology.SICRO == 'SC'`).

Este módulo não importa nada do projeto nem do Django.
"""

from enum import Enum

SICRO = 'SC'
SINAPI = 'SN'
ANALITICO = 'AN'
SINTETICO = 'SI'
COMPOSICAO = 'CO'
EQUIPAMENTO = 'EQ'
MAODEOBRA = 'MO'
MATERIAL = 'MA'
AUXILIAR = 'AX'
TEMPO_FIXO = 'TF'
LEITO_NATURAL = 'LN'
REVESTIMENTO_PRIMARIO = 'RP'
PAVIMENTADO = 'PV'
FERROVIARIO = 'FO'
ONERADO = 'ON'
DESONERADO = 'DS'
NAO_APLICAVEL = 'NA'
CUSTO = 'CT'
PRECO = 'PC'
PRODUTIVO = 'PR'
IMPRODUTIVO = 'IM'

ACRE = 'AC'
ALAGOAS = 'AL'
AMAPA = 'AP'
AMAZONAS = 'AM'
BAHIA = 'BA'
CEARA = 'CE'
DISTRITO_FEDERAL = 'DF'
ESPIRITO_SANTO = 'ES'
GOIAS = 'GO'
MARANHAO = 'MA'
MATO_GROSSO = 'MT'
MATO_GROSSO_DO_SUL = 'MS'
MINAS_GERAIS = 'MG'
PARA = 'PA'
PARAIBA = 'PB'
PARANA = 'PR'
PERNAMBUCO = 'PE'
PIAUI = 'PI'
RIO_DE_JANEIRO = 'RJ'
RIO_GRANDE_DO_NORTE = 'RN'
RIO_GRANDE_DO_SUL = 'RS'
RONDONIA = 'RO'
RORAIMA = 'RR'
SANTA_CATARINA = 'SC'
SAO_PAULO = 'SP'
SERGIPE = 'SE'
TOCANTINS = 'TO'

UF = [
    (ACRE, 'ACRE'),
    (ALAGOAS, 'ALAGOAS'),
    (AMAPA, 'AMAPÁ'),
    (AMAZONAS, 'AMAZONAS'),
    (BAHIA, 'BAHIA'),
    (CEARA, 'CEARÁ'),
    (DISTRITO_FEDERAL, 'DISTRITO FEDERAL'),
    (ESPIRITO_SANTO, 'ESPÍRITO SANTO'),
    (GOIAS, 'GOIÁS'),
    (MARANHAO, 'MARANHÃO'),
    (MATO_GROSSO, 'MATO GROSSO'),
    (MATO_GROSSO_DO_SUL, 'MATO GROSSO DO SUL'),
    (MINAS_GERAIS, 'MINAS GERAIS'),
    (PARA, 'PARÁ'),
    (PARAIBA, 'PARAÍBA'),
    (PARANA, 'PARANÁ'),
    (PERNAMBUCO, 'PERNAMBUCO'),
    (PIAUI, 'PIAUÍ'),
    (RIO_DE_JANEIRO, 'RIO DE JANEIRO'),
    (RIO_GRANDE_DO_NORTE, 'RIO GRANDE DO NORTE'),
    (RIO_GRANDE_DO_SUL, 'RIO GRANDE DO SUL'),
    (RONDONIA, 'RONDÔNIA'),
    (RORAIMA, 'RORAIMA'),
    (SANTA_CATARINA, 'SANTA CATARINA'),
    (SAO_PAULO, 'SÃO PAULO'),
    (SERGIPE, 'SERGIPE'),
    (TOCANTINS, 'TOCANTINS'),
]

FILE = [
    (ANALITICO, 'ANALÍTICO'),
    (SINTETICO, 'SINTÉTICO'),
    (EQUIPAMENTO, 'EQUIPAMENTO'),
    (MAODEOBRA, 'MÃO DE OBRA'),
    (MATERIAL, 'MATERIAL'),
]

METHODOLOGY = [
    (SICRO, 'SICRO'),
    (SINAPI, 'SINAPI'),
]

TYPE_SYSTEM = [
    (ONERADO, 'ONERADO'),
    (DESONERADO, 'DESONERADO'),
    (NAO_APLICAVEL, 'NÃO APLICÁVEL'),
]

GENERIC_GROUP = [
    (COMPOSICAO, 'COMPOSIÇÃO'),
    (EQUIPAMENTO, 'EQUIPAMENTO'),
    (MAODEOBRA, 'MÃO DE OBRA'),
    (MATERIAL, 'MATERIAL'),
]

INPUT_GROUP = [
    (EQUIPAMENTO, 'EQUIPAMENTO'),
    (MAODEOBRA, 'MÃO DE OBRA'),
    (MATERIAL, 'MATERIAL'),
    (AUXILIAR, 'ATIVIDADE AUXILIAR'),
    (TEMPO_FIXO, 'TEMPO FIXO'),
    (LEITO_NATURAL, 'LEITO NATURAL'),
    (REVESTIMENTO_PRIMARIO, 'REVESTIMENTO PRIMÁRIO'),
    (PAVIMENTADO, 'PAVIMENTADO'),
    (FERROVIARIO, 'FERROVIÁRIO'),
]

MONETARY = [
    (CUSTO, 'CUSTO'),
    (PRECO, 'PREÇO'),
    (PRODUTIVO, 'PRODUTIVO'),
    (IMPRODUTIVO, 'IMPRODUTIVO'),
]

COMPOSITION_GROUP = [
    ('03', 'APARELHO DE APOIO'),
    ('04', 'ARMAÇÃO'),
    ('06', 'BUEIRO METÁLICO'),
    ('07', 'BUEIRO CELULAR'),
    ('08', 'BUEIRO TUBULAR'),
    ('09', 'INSTALAÇÕES INDUSTRIAIS'),
    ('11', 'CONCRETO'),
    ('12', 'CONCRETO PROJETADO'),
    ('14', 'CORTE'),
    ('15', 'CONTENÇÕES'),
    ('16', 'DEMOLIÇÃO'),
    ('17', 'DERROCAGEM'),
    ('18', 'LEVANTAMENTOS HIDROGRÁFICOS'),
    ('19', 'DRAGAGEM'),
    ('20', 'DRENAGEM'),
    ('21', 'ESCORAMENTO'),
    ('23', 'ESTACA'),
    ('24', 'ESTRUTURA METÁLICA'),
    ('26', 'FERROVIA-AMV'),
    ('28', 'FERROVIA-DEMOLIÇÃO'),
    ('29', 'FERROVIA-CORREÇÃO GEOMÉTRICA'),
    ('30', 'FERROVIA-GRADE'),
    ('31', 'FORMAS'),
    ('32', 'GABIÃO'),
    ('36', 'MOLHES'),
    ('37', 'OBRAS COMPLEMENTARES'),
    ('38', 'REFORÇO, ALARGAMENTO E MANUTENÇÃO DE OAE'),
    ('40', 'PAVIMENTAÇÃO RODOVIÁRIA'),
    ('42', 'PONTE ESTAIADA'),
    ('44', 'PROTEÇÃO AMBIENTAL'),
    ('45', 'PROTENSÃO'),
    ('48', 'SERVIÇOS AUXILIARES'),
    ('49', 'SERVIÇOS DE MANUTENÇÃO'),
    ('52', 'SINALIZAÇÃO'),
    ('53', 'SINALIZAÇÃO NÁUTICA'),
    ('54', 'SOLO REFORÇADO COM FITA'),
    ('55', 'TERRAPLENAGEM'),
    ('56', 'TIRANTES'),
    ('59', 'TRANSPORTE'),
    ('61', 'TUBULAÇÃO'),
    ('62', 'TÚNEL'),
    ('64', 'USINAGEM'),
    ('68', 'BUEIROS PRÉ-MOLDADOS'),
    ('71', 'IP4'),
]


# ----------------------------------------------------------------------
# Enumerações por conjunto (para o código novo)
# ----------------------------------------------------------------------


class _Code(str, Enum):
    """Membro que se comporta como o texto gravado no banco."""

    def __str__(self) -> str:
        return self.value


class Methodology(_Code):
    SICRO = SICRO
    SINAPI = SINAPI


class FileType(_Code):
    ANALITICO = ANALITICO
    SINTETICO = SINTETICO
    EQUIPAMENTO = EQUIPAMENTO
    MAODEOBRA = MAODEOBRA
    MATERIAL = MATERIAL


class TypeSystem(_Code):
    ONERADO = ONERADO
    DESONERADO = DESONERADO
    NAO_APLICAVEL = NAO_APLICAVEL


class ItemGroup(_Code):
    """Grupo de um item ou valor monetário (`GENERIC_GROUP`)."""

    COMPOSICAO = COMPOSICAO
    EQUIPAMENTO = EQUIPAMENTO
    MAODEOBRA = MAODEOBRA
    MATERIAL = MATERIAL


class InputKind(_Code):
    """Tipo de insumo de uma composição (`INPUT_GROUP`)."""

    EQUIPAMENTO = EQUIPAMENTO
    MAODEOBRA = MAODEOBRA
    MATERIAL = MATERIAL
    AUXILIAR = AUXILIAR
    TEMPO_FIXO = TEMPO_FIXO
    LEITO_NATURAL = LEITO_NATURAL
    REVESTIMENTO_PRIMARIO = REVESTIMENTO_PRIMARIO
    PAVIMENTADO = PAVIMENTADO
    FERROVIARIO = FERROVIARIO


TRANSPORT_KINDS = frozenset(
    {
        InputKind.TEMPO_FIXO,
        InputKind.LEITO_NATURAL,
        InputKind.REVESTIMENTO_PRIMARIO,
        InputKind.PAVIMENTADO,
        InputKind.FERROVIARIO,
    }
)


class Classification(_Code):
    """Classificação de um valor monetário (`MONETARY`)."""

    CUSTO = CUSTO
    PRECO = PRECO
    PRODUTIVO = PRODUTIVO
    IMPRODUTIVO = IMPRODUTIVO


class Uf(_Code):
    ACRE = ACRE
    ALAGOAS = ALAGOAS
    AMAPA = AMAPA
    AMAZONAS = AMAZONAS
    BAHIA = BAHIA
    CEARA = CEARA
    DISTRITO_FEDERAL = DISTRITO_FEDERAL
    ESPIRITO_SANTO = ESPIRITO_SANTO
    GOIAS = GOIAS
    MARANHAO = MARANHAO
    MATO_GROSSO = MATO_GROSSO
    MATO_GROSSO_DO_SUL = MATO_GROSSO_DO_SUL
    MINAS_GERAIS = MINAS_GERAIS
    PARA = PARA
    PARAIBA = PARAIBA
    PARANA = PARANA
    PERNAMBUCO = PERNAMBUCO
    PIAUI = PIAUI
    RIO_DE_JANEIRO = RIO_DE_JANEIRO
    RIO_GRANDE_DO_NORTE = RIO_GRANDE_DO_NORTE
    RIO_GRANDE_DO_SUL = RIO_GRANDE_DO_SUL
    RONDONIA = RONDONIA
    RORAIMA = RORAIMA
    SANTA_CATARINA = SANTA_CATARINA
    SAO_PAULO = SAO_PAULO
    SERGIPE = SERGIPE
    TOCANTINS = TOCANTINS


# O que `from structures.choices import *` traz: as constantes e listas
# do módulo original (o que sicro.usefuls.choices reexporta) e as
# enumerações.
__all__ = [name for name in dir() if name.isupper()] + [
    "Methodology",
    "FileType",
    "TypeSystem",
    "ItemGroup",
    "InputKind",
    "Classification",
    "Uf",
]
