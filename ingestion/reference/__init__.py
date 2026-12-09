"""
Testes de referência (fase 0 de docs/arquitetura-parser.md, seção 8.2).

Um *caso de referência* é um conjunto de planilhas reais de uma mesma
data-base, processadas em ordem pelo caminho de produção
(`ingestion.tasks.process_file_in_background`). O estado do banco depois do
processamento vira um *instantâneo* (snapshot) em JSON, com chaves
naturais (códigos, descrições, unidades) em vez de chaves primárias, e
é gravado compactado no repositório. Cada fase da migração precisa
reproduzir esse instantâneo.

Módulos:

- `cases`: leitura do `manifest.json` de cada caso (Python puro).
- `compare`: gravação, leitura e comparação de instantâneos (Python puro).
- `snapshot`: extração do instantâneo a partir do banco (Django).
- `runner`: processamento de um caso pelo caminho de produção (Django).
"""
