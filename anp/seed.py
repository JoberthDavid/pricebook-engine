"""
Os produtos asfálticos das planilhas da ANP (2008 a 2026), as grafias de
cada um e a correspondência com os materiais asfálticos do SICRO.

Usado pela migration 0002_seed. Grafias e correspondências novas são
cadastradas pelo admin.

Decisão (confirmada com o usuário): em set/2015 a ANP trocou "Cimento
asfáltico modificado por polímero SBS 55-75 / 60-85 / 65-90" por "CAP
modificado por polímero 55-75-E / 60-85-E / 65-90-E"; é o mesmo produto.
O SBS 50-65 e a emulsão LA-E não têm sucessor e terminam em ago/2015.
"""

PRODUCTS = [
    # (nome, último mês publicado "MM/AAAA" ou None, [grafias normalizadas])
    ("ASFALTOS DILUÍDOS CM-30", None, ["ASFALTOS DILUIDOS CM 30"]),
    ("ASFALTOS DILUÍDOS CM-70", None, ["ASFALTOS DILUIDOS CM 70"]),
    ("ASFALTOS DILUÍDOS CR-250", None, ["ASFALTOS DILUIDOS CR 250"]),
    ("ASFALTOS DILUÍDOS CR-70", None, ["ASFALTOS DILUIDOS CR 70"]),
    ("CAP MODIFICADO POR BORRACHA DE PNEU AB22", None, ["CAP MODIFICADO POR BORRACHA DE PNEU AB22"]),
    ("CAP MODIFICADO POR BORRACHA DE PNEU AB8", None, ["CAP MODIFICADO POR BORRACHA DE PNEU AB8"]),
    (
        "CAP MODIFICADO POR POLÍMERO 55-75-E",
        None,
        ["CAP MODIFICADO POR POLIMERO 55 75 E", "CIMENTO ASFALTICO MODIFICADO POR POLIMERO SBS 55 75"],
    ),
    (
        "CAP MODIFICADO POR POLÍMERO 60-85-E",
        None,
        ["CAP MODIFICADO POR POLIMERO 60 85 E", "CIMENTO ASFALTICO MODIFICADO POR POLIMERO SBS 60 85"],
    ),
    (
        "CAP MODIFICADO POR POLÍMERO 65-90-E",
        None,
        ["CAP MODIFICADO POR POLIMERO 65 90 E", "CIMENTO ASFALTICO MODIFICADO POR POLIMERO SBS 65 90"],
    ),
    (
        "CIMENTO ASFÁLTICO MODIFICADO POR POLÍMERO SBS 50-65",
        "08/2015",
        ["CIMENTO ASFALTICO MODIFICADO POR POLIMERO SBS 50 65"],
    ),
    ("CIMENTOS ASFÁLTICOS CAP-150-200", None, ["CIMENTOS ASFALTICOS CAP 150 200"]),
    ("CIMENTOS ASFÁLTICOS CAP-30-45", None, ["CIMENTOS ASFALTICOS CAP 30 45"]),
    ("CIMENTOS ASFÁLTICOS CAP-50-70", None, ["CIMENTOS ASFALTICOS CAP 50 70"]),
    ("CIMENTOS ASFÁLTICOS CAP-85-100", None, ["CIMENTOS ASFALTICOS CAP 85 100"]),
    (
        "EMULSÃO ASFÁLTICA CATIÔNICA DE RUPTURA CONTROLADA PARA SERVIÇO DE LAMA ASFÁLTICA",
        None,
        ["EMULSAO ASFALTICA CATIONICA DE RUPTURA CONTROLADA PARA SERVICO DE LAMA ASFALTICA"],
    ),
    (
        "EMULSÃO ASFÁLTICA DE RUPTURA LENTA CATIÔNICA PARA SERVIÇO DE LAMA ASFÁLTICA",
        None,
        ["EMULSAO ASFALTICA DE RUPTURA LENTA CATIONICA PARA SERVICO DE LAMA ASFALTICA"],
    ),
    (
        "EMULSÃO ASFÁLTICA DE RUPTURA LENTA DE CARGA NEUTRA PARA SERVIÇO DE LAMA ASFÁLTICA",
        None,
        ["EMULSAO ASFALTICA DE RUPTURA LENTA DE CARGA NEUTRA PARA SERVICO DE LAMA ASFALTICA"],
    ),
    ("EMULSÃO ASFÁLTICA PARA SERVIÇO DE IMPRIMAÇÃO", None, ["EMULSAO ASFALTICA PARA SERVICO DE IMPRIMACAO"]),
    ("EMULSÕES ASF. MOD. POR POLÍMEROS RC1C-E", None, ["EMULSOES ASF MOD POR POLIMEROS RC1C E"]),
    ("EMULSÕES ASF. MOD. POR POLÍMEROS RL1C-E", None, ["EMULSOES ASF MOD POR POLIMEROS RL1C E"]),
    ("EMULSÕES ASF. MOD. POR POLÍMEROS RM1C-E", None, ["EMULSOES ASF MOD POR POLIMEROS RM1C E"]),
    ("EMULSÕES ASF. MOD. POR POLÍMEROS RR1C-E", None, ["EMULSOES ASF MOD POR POLIMEROS RR1C E"]),
    ("EMULSÕES ASF. MOD. POR POLÍMEROS RR2C-E", None, ["EMULSOES ASF MOD POR POLIMEROS RR2C E"]),
    ("EMULSÕES ASFÁLTICAS LA-E", "08/2015", ["EMULSOES ASFALTICAS LA E"]),
    ("EMULSÕES ASFÁLTICAS RL-1C", None, ["EMULSOES ASFALTICAS RL 1C"]),
    ("EMULSÕES ASFÁLTICAS RM-1C", None, ["EMULSOES ASFALTICAS RM 1C"]),
    ("EMULSÕES ASFÁLTICAS RM-2C", None, ["EMULSOES ASFALTICAS RM 2C"]),
    ("EMULSÕES ASFÁLTICAS RR-1C", None, ["EMULSOES ASFALTICAS RR 1C"]),
    ("EMULSÕES ASFÁLTICAS RR-2C", None, ["EMULSOES ASFALTICAS RR 2C"]),
]

# Materiais asfálticos do SICRO (relatório de materiais, DF jul/2023) que
# têm produto equivalente na ANP: (código, descrição, unidade, produto ANP).
# Sem equivalente claro e por isso fora daqui: M1952 (CAP 150/200-E, a
# ANP não publica) e M3228 (CAP 50/70 com 15% de borracha: AB8 ou AB22?).
SICRO = [
    ("M0104", "Asfalto diluído de petróleo - CM-30", "t", "ASFALTOS DILUÍDOS CM-30"),
    ("M1943", "Cimento asfáltico de petróleo - CAP 50/70", "t", "CIMENTOS ASFÁLTICOS CAP-50-70"),
    ("M1944", "Cimento asfáltico de petróleo - CAP 150/200", "t", "CIMENTOS ASFÁLTICOS CAP-150-200"),
    ("M1945", "Cimento asfáltico de petróleo - CAP 85/100", "t", "CIMENTOS ASFÁLTICOS CAP-85-100"),
    ("M1946", "Emulsão asfáltica - RR-1C", "t", "EMULSÕES ASFÁLTICAS RR-1C"),
    ("M1947", "Emulsão asfáltica - RM-1C", "t", "EMULSÕES ASFÁLTICAS RM-1C"),
    ("M1949", "Emulsão asfáltica - RL-1C", "t", "EMULSÕES ASFÁLTICAS RL-1C"),
    ("M1950", "Emulsão asfáltica com polímero - RC-1C-E", "t", "EMULSÕES ASF. MOD. POR POLÍMEROS RC1C-E"),
    ("M1955", "Cimento asfáltico de petróleo com polímero - CAP 55/75-E", "t", "CAP MODIFICADO POR POLÍMERO 55-75-E"),
    ("M1956", "Emulsão asfáltica com polímero - RR-2C-E", "t", "EMULSÕES ASF. MOD. POR POLÍMEROS RR2C-E"),
    ("M1958", "Emulsão asfáltica com polímero - RM-1C-E", "t", "EMULSÕES ASF. MOD. POR POLÍMEROS RM1C-E"),
    ("M2092", "Emulsão asfáltica para imprimação", "t", "EMULSÃO ASFÁLTICA PARA SERVIÇO DE IMPRIMAÇÃO"),
    ("M2097", "Emulsão asfáltica - RR-2C", "t", "EMULSÕES ASFÁLTICAS RR-2C"),
    ("M3900", "Emulsão asfáltica com polímero - RR-1C-E", "t", "EMULSÕES ASF. MOD. POR POLÍMEROS RR1C-E"),
]
