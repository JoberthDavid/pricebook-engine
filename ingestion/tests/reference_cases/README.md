# Casos de referência

Fase 0 de [`docs/arquitetura-parser.md`](../../../docs/arquitetura-parser.md) (seção 8.2). Cada pasta aqui dentro é um **caso**: planilhas reais do SICRO de uma mesma data-base, processadas com o código atual. O resultado gravado no banco fica guardado como referência, e cada fase da migração precisa reproduzi-lo.

## Estrutura de um caso

```
ingestion/tests/reference_cases/go-2023-01-onerado/
├── manifest.json       # planilhas e ordem de processamento
├── expected.json.gz    # instantâneo do banco gravado com o código atual
└── *.xlsx              # planilhas (opcional, ver abaixo)
```

`manifest.json`:

```json
{
  "description": "SICRO GO 01/2023 onerado",
  "files": [
    {"file": "SI.xlsx", "methodology": "SC", "uf": "GO", "type_system": "ON", "type_file": "SI", "data_base": "2023-01-01"},
    {"file": "MA.xlsx", "methodology": "SC", "uf": "GO", "type_system": "ON", "type_file": "MA", "data_base": "2023-01-01"},
    {"file": "MO.xlsx", "methodology": "SC", "uf": "GO", "type_system": "ON", "type_file": "MO", "data_base": "2023-01-01"},
    {"file": "EQ.xlsx", "methodology": "SC", "uf": "GO", "type_system": "ON", "type_file": "EQ", "data_base": "2023-01-01"},
    {"file": "AN.xlsx", "methodology": "SC", "uf": "GO", "type_system": "ON", "type_file": "AN", "data_base": "2023-01-01"}
  ]
}
```

- Os campos são os mesmos do `SourceFile` no admin. Use o `type_system` que seria escolhido no upload real.
- A ordem de `files` é a ordem de processamento. O analítico (AN) vem por último, porque consulta os itens dos sintéticos da mesma data-base.
- O `SourceFile` não permite dois arquivos com a mesma metodologia, data-base, sistema e tipo. Para comparar onerado e desonerado, crie dois casos.

## Onde ficam as planilhas

O teste procura cada planilha primeiro na pasta do caso e depois em `$PRICEBOOK_REFERENCE_FILES/<nome do caso>/`. Planilhas pequenas podem ser versionadas aqui. As grandes podem ficar fora do repositório, e então só o `manifest.json` e o `expected.json.gz` são versionados.

Sem as planilhas, ou sem o `expected.json.gz`, o teste do caso é ignorado (skip) com uma mensagem dizendo o que falta. Com `PRICEBOOK_REFERENCE_STRICT=1`, ele falha.

## Gravar a referência

A referência é gravada com o código atual. O caso `df-2023-07` foi gravado pelo caminho antigo, com pandas, e por isso também prova que o caminho novo reproduz o antigo. Um caso novo, gravado depois da fase 7, só fixa o comportamento atual: serve para detectar mudanças futuras, não para comparar com o código removido.

```bash
PRICEBOOK_REFERENCE_UPDATE=1 pytest -m reference -rs
```

O teste processa as planilhas num banco de teste vazio, grava `expected.json.gz` e aparece como *skipped*, com as contagens de cada seção. Confira as contagens e faça commit do arquivo.

Não regrave a referência para fazer um teste passar. Uma diferença precisa ser explicada e registrada (por exemplo, arredondamento na troca de `float` por `Decimal`). Só depois disso a referência pode ser regravada, e o motivo vai na mensagem do commit.

## Conferir

Desde a fase 7 só existe o caminho novo (parsers e ingestion). As referências existentes foram gravadas pelo caminho antigo, com pandas, antes da remoção: continuar batendo com elas é a garantia de que o comportamento não mudou.

```bash
pytest -m reference                                   # só os casos de referência
PRICEBOOK_REFERENCE_FILES=~/planilhas-sicro pytest      # planilhas fora do repositório
```

Se houver diferença, o teste lista, por seção, os registros que faltam (`-`) e os que sobram (`+`).

## O que o instantâneo contém

Todo o banco depois do processamento, com chaves naturais (nunca chaves primárias):

| Seção | Conteúdo |
|---|---|
| `source_files` | rótulo `metodologia/UF/data-base/sistema/tipo` e `status` |
| `units` | unidades e dimensional |
| `items` | código, arquivos de origem e descrições ligadas |
| `descriptions` | descrição, grupo e arquivos de origem |
| `monetary_values` | código, arquivo, unidade, valor, classificação, grupo e sistema |
| `compositions` | chave (código, unidade, FIC, produção, grupo), descrição e arquivos |
| `equipment_inputs`, `workman_inputs`, `material_inputs`, `auxiliary_inputs`, `transport_inputs` | composição (pela chave acima), código, descrição, unidade, quantidade, grupo, arquivos, utilização (EQ) e item proprietário (transportes) |

Como a composição é identificada por FIC e produção, uma associação errada de FIC ou produção (ponto D4 da proposta) aparece como diferença tanto nas composições quanto nos insumos delas.

O arquivo descompactado tem um registro por linha, ordenado. Para inspecionar: `zcat expected.json.gz | less`.

## Casos

| Caso | Conteúdo |
|---|---|
| `df-2023-07` | SICRO DF 07/2023: sintéticos de composições, materiais, mão de obra e equipamentos (sem e com desoneração) e analítico de composições. As planilhas estão versionadas (7,8 MB). Detalhes no `notes` do `manifest.json`. |
