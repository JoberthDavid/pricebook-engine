"""
Núcleo plugável dos parsers: contrato, registro e leitores de planilha.

Não conhece nenhuma metodologia. Cada metodologia é um app
`parsers_<nome>` que registra os seus parsers no `ready()`
(docs/arquitetura-parser.md, seção 5). Nada aqui importa Django, exceto
`apps.py`, nem `core`, pandas ou numpy.
"""
