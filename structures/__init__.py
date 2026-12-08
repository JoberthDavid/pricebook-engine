"""
Estruturas de dados do parser: Python puro, sem models e sem Django.

Contrato entre os parsers e a ingestão (docs/arquitetura-parser.md,
seção 4). Nenhum módulo daqui importa Django, `core`, `parsers*`,
pandas ou numpy; o teste de arquitetura garante isso.
"""
