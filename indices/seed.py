"""
As 33 séries dos índices de reajustamento de obras rodoviárias do DNIT
(PDFs de 1994 a 2026) e as grafias de cada uma nos PDFs, já normalizadas
(parsers_indices.names.normalize_label).

Usado pela migration 0002_seed_rodoviario. Grafias novas que aparecerem
em PDFs futuros são cadastradas pelo admin, na própria série.

Decisões (confirmadas com o usuário):
- "Índice Nacional da Construção Civil" e "Índice Nacional de Custo da
  Construção" são a mesma série (INCC).
- "Emulsões (RR1C e RR2C)" e "Emulsão Asfáltica" são a mesma série.
- "Obras de Arte Especiais" (com aço, base dez/2000, até dez/2023) e
  "Serviços com Aço para Obras de Arte Especiais" (base dez/2022) são
  séries diferentes.
- `discontinued` é o último mês publicado das séries que deixaram de
  sair: o ADP tem nota do DNIT (descontinuado após nov/2025); as demais
  pararam de aparecer nos PDFs (as de ago/1994 foram rebaseadas em
  dez/2000; cinco saíram do PDF a partir de 2024).
"""

SERIES = [
    # (nome, base "MM/AAAA", último mês publicado "MM/AAAA" ou None, [grafias])
    ("Terraplenagem", "08/1994", "11/2000", ["TERRAPLANAGEM"]),
    ("Obras de Arte Especiais", "08/1994", "11/2000", ["OBRAS DE ARTES ESPECIAIS"]),
    ("Pavimentação", "08/1994", "11/2000", ["PAVIMENTACAO"]),
    ("Consultoria", "08/1994", "11/2000", ["CONSULTORIA"]),
    ("Ferro e Aço Derivados", "08/1994", "12/2008", ["FERRO E ACO DERIVADOS"]),
    ("IGP-DI", "08/1994", None, ["IGP DI"]),
    (
        "Índice Nacional de Custo da Construção (INCC)",
        "08/1994",
        None,
        ["INDICE NACIONAL DA CONSTRUCAO CIVIL", "INDICE NACIONAL DE CUSTO DA CONSTRUCAO"],
    ),
    (
        "Vergalhões e Arames de Aço ao Carbono",
        "08/1994",
        "12/2023",
        ["VERGALHOES E ARAMES DE ACO AO CARBONO", "VERGALHOES E ARAMES DE ACO CARBONO"],
    ),
    ("Produtos de Aço Galvanizado", "03/1999", "12/2023", ["PRODUTOS DE ACO GALVALNIZADO", "PRODUTOS DE ACO GALVANIZADO"]),
    ("Terraplenagem", "12/2000", None, ["TERRAPLANAGEM", "TERRAPLENAGEM"]),
    ("Obras de Arte Especiais (com aço)", "12/2000", "12/2023", ["OBRAS DE ARTES ESPECIAIS", "OBRAS DE ARTE ESPECIAIS"]),
    (
        "Obras de Arte Especiais sem Aço",
        "12/2000",
        None,
        ["OBRAS DE ARTES ESPECIAIS SEM ACO", "OBRAS DE ARTE ESPECIAIS SEM ACO"],
    ),
    ("Pavimentação", "12/2000", None, ["PAVIMENTACAO"]),
    (
        "Pavimentos de Concreto de Cimento Portland",
        "12/2000",
        None,
        [
            "PAV CONC CIMENTO PORTLAND",
            "PAVIMENTOS CONCRETO CIMENTO PORTLAND",
            "PAVIMENTOS DE CONCRETO DE CIMENTO PORTLAND",
        ],
    ),
    (
        "Consultoria, Supervisão e Projeto",
        "12/2000",
        None,
        ["CONSULTORIA", "CONSULTORIA SUPERVISAO E PROJETOS", "CONSULTORIA SUPERVISAO E PROJETO"],
    ),
    ("Drenagem", "12/2000", None, ["DRENAGEM"]),
    ("Sinalização Horizontal", "12/2000", None, ["SINALIZACAO HORIZONTAL"]),
    ("Conservação Rodoviária", "12/2000", None, ["CONSERVACAO RODOVIARIA"]),
    ("Ligantes Betuminosos", "12/2000", "12/2023", ["LIGANTES BETUMINOSOS"]),
    ("Asfalto Diluído de Petróleo (ADP)", "12/2000", "11/2025", ["ASFALTO DILUIDO", "ASFALTO DILUIDO DE PETROLEO ADP"]),
    (
        "Cimento Asfáltico de Petróleo (CAP)",
        "12/2000",
        None,
        [
            "CIMENTO ASFALTICO CAP 7 A 20",
            "CIMENTO ASFALTICO DE PETROLEO",
            "CIMENTO ASFALTICO PETROLEO CAP 7 E 20",
            "CIMENTO ASFALTICO PETROLEO CAP",
        ],
    ),
    ("Emulsão Asfáltica", "12/2000", None, ["EMULSOES", "EMULSOES RR1C E RR2C", "EMULSAO ASFALTICA"]),
    ("Sinalização Vertical", "05/2005", None, ["SINALIZACAO VERTICAL"]),
    ("Produtos Siderúrgicos", "12/2007", "12/2023", ["PRODUTOS SIDERURGICOS"]),
    ("Administração Local", "12/2016", None, ["ADMINISTRACAO LOCAL"]),
    ("Mobilização e Desmobilização", "12/2016", None, ["MOBILIZACAO E DESMOBILIZACAO"]),
    ("Obras Complementares e Meio Ambiente", "12/2016", None, ["OBRAS COMPLEMENTARES E MEIO AMBIENTE"]),
    (
        "Emulsão Asfáltica Modificada",
        "12/2018",
        None,
        ["EMULSAO ASFALTICA MODIFICADA", "EMULSAO ASFALTICA MODIFICADO"],
    ),
    ("Emulsão Asfáltica de Imprimação", "12/2018", None, ["EMULSAO ASFALTICA DE IMPRIMACAO"]),
    ("Asfalto Modificado por Polímero", "12/2018", None, ["ASFALTO MODIFICADO POR POLIMERO"]),
    ("Asfalto Borracha", "12/2018", None, ["ASFALTO BORRACHA"]),
    ("Superestrutura de Passarelas Metálicas", "07/2021", None, ["SUPERESTRUTURA DE PASSARELAS METALICAS"]),
    (
        "Serviços com Aço para Obras de Arte Especiais",
        "12/2022",
        None,
        ["SERVICOS COM ACO PARA OBRAS DE ARTE ESPECIAIS"],
    ),
]


def month(text):
    """ "MM/AAAA" -> (ano, mês)."""
    if text is None:
        return None
    mm, yyyy = text.split("/")
    return int(yyyy), int(mm)
