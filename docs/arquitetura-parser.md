# Arquitetura proposta: parser plugável e estruturas de dados

> **Status:** proposta para avaliação. Ainda nada foi implementado.
> **Objetivo do documento:** servir de referência para a refatoração da ingestão de planilhas no pricebook-engine, a versão em refatoração do [scraper](https://github.com/JoberthDavid/scraper) (substituição do pandas).

---

## 1. Contexto

O sistema recebe planilhas de sistemas de custos (hoje só SICRO), interpreta o conteúdo e grava no banco os itens, as descrições, as composições, os insumos e os valores monetários. O caminho atual é:

```
SourceFile (admin) ─▶ tasks.process_file_in_background (Celery)
                        └─▶ S3 get_object
                        └─▶ FileXlsxPreparer   (pandas.read_excel → DataFrame)
                        └─▶ FileXlsxProcessor  (iterrows → models → bulk_create)
```

A leitura, a interpretação, a validação e a gravação estão misturadas em `core/usefuls/processing_file.py` e nos validadores (`si_validator.py`, `synthetic_validator.py`, `analytical_validator.py`, `xlsx_validator.py`).

### 1.1 Diagnóstico do código atual

| Ponto | Onde | Consequência |
|---|---|---|
| O pandas é usado como leitor de planilha com um laço `for` em volta; não há `groupby`, `merge` nem agregação | todo `processing_file.py` | Dependência pesada (pandas e numpy) para um uso que não precisa dela |
| `iterrows()` em todos os laços | `processing_file.py` | É a forma mais lenta de percorrer um DataFrame, e o tipo de cada célula vira o que o pandas inferir |
| Valores monetários passam por `float64` e só viram `Decimal` ao chegar no `DecimalField` | `si_validator.py` (bloco "IMPORTANTE: float64") | A conversão para dinheiro fica implícita e espalhada |
| `pd.read_excel` é chamado em três lugares | `processing_file.py`, `synthetic_validator.py`, `xlsx_validator.py` | Há leituras repetidas, e cada uma tem as suas próprias regras de tipo |
| O arquivo ANALÍTICO é interpretado por uma cadeia de `if/elif` com regex em colunas diferentes | `AllocationPreparer.scrape_multiple_input_data_from_analitic_composition` | A regra de negócio fica implícita. Uma linha inesperada é ignorada sem aviso ou estoura um `KeyError` |
| O ANALÍTICO é percorrido duas vezes: uma para os cabeçalhos, outra para os insumos | `CompositionPreparer`, `AllocationPreparer` | Os cabeçalhos são montados em listas paralelas (`code_list`, `fic_list`…) que dependem do alinhamento dos índices |
| A interpretação consulta o banco no meio do laço (`GenericItem.objects…`) | `processing_file.py` | Não dá para testar o parser sem banco |
| Referências a códigos inexistentes viram `KeyError` | `collection_of_code_and_description[...]` | O erro aparece no meio da gravação, sem número de linha |
| Não existe validação estrutural das composições (referências e ciclos) | — | O composition-engine assume uma árvore ou um DAG, mas nada garante isso na ingestão |

### 1.2 Natureza do problema

- **Sintéticos (SI, MA, MO, EQ):** tabelas, com uma linha por item. O trabalho é detectar onde os dados começam, tipar cada célula e validar.
- **Analítico (AN):** um **relatório** cuja ordem das linhas carrega significado. Uma linha de cabeçalho ("Valores em reais (R$)") abre uma composição, e as linhas seguintes são os insumos dela, classificados pelo formato do código. Isso é um **parser de uma sequência**, isto é, um tokenizador mais uma máquina de estados, e não um problema de dataframe.

---

## 2. Objetivos

1. **Plug and play:** incluir ou retirar uma metodologia (SICRO, SINAPI no futuro) ou um tipo de arquivo sem mexer no restante do sistema.
2. **Parser puro:** recebe os bytes do arquivo e devolve registros tipados ou erros. Não acessa Django, banco nem rede.
3. **Tipos explícitos:** código sempre como texto (preservando zeros à esquerda), dinheiro e quantidades sempre como `Decimal`, e células vazias como `None`.
4. **Erros localizados:** todo problema de formato informa a planilha, a linha, a coluna e o motivo.
5. **Validação antes da gravação:** referências e ciclos são verificados antes de qualquer `bulk_create`. A ingestão grava tudo ou nada.
6. **Sem pandas nem numpy.** Uma única biblioteca, pequena, para ler o arquivo.
7. **Comportamento idêntico ao atual**, garantido por testes de referência durante a migração.

Fora do escopo desta refatoração: mudar os models existentes, a API REST e o fluxo S3/Celery. A modelagem do banco fica exatamente como está, sem nenhuma migration nova: só a leitura e o processamento das planilhas mudam. O `tasks.py` só troca a chamada.

---

## 3. Visão geral

### 3.1 Camadas

```
┌────────────────────────┐   ┌──────────────────────────────────────────┐
│ api  (consulta REST)   │   │ ingestion  (tarefa do Celery, admin do   │
│                        │   │ SourceFile, adaptador ParseResult →      │
│                        │   │ models + bulk_create)                    │
└───────────┬────────────┘   └───────┬──────────────────▲───────────────┘
            │ lê                     │ grava            │ usa somente o
┌───────────▼────────────────────────▼─────┐            │ registro e o
│ core  (models e migrations, sem mudança) │            │ ParseResult
└──────────────────────────────────────────┘            │
┌───────────────────────────────────────────────────────┴──────────────┐
│ parsers  (app núcleo: contrato, registro de parsers, leitores)       │
│   ├── parsers_sicro   (app plug-in: AN, SI, MA, MO, EQ)              │
│   └── parsers_sinapi  (app plug-in futuro)                           │
└───────────────▲──────────────────────────────────────────────────────┘
                │ produz e consome
┌───────────────┴──────────────────────────────────────────────────────┐
│ structures  (app de estruturas de dados: puro Python, sem models)    │
│   registros tipados, Decimal, grafo de composições, árvore, erros    │
└──────────────────────────────────────────────────────────────────────┘
```

### 3.2 Regra de dependência

```
api ───▶ core ◀─── ingestion ──▶ parsers ──▶ structures
                                    ▲
                    parsers_sicro ──┘ (e também ──▶ structures)
```

- `structures` **não importa nada** do projeto nem do Django.
- `parsers` e `parsers_*` importam só `structures` e a biblioteca de leitura. A única exceção é o `apps.py` de cada app, que registra o parser.
- `ingestion` conhece o **registro** e o **`ParseResult`**, nunca um parser específico.
- `core` guarda só os models (e, até a fase 7, o caminho antigo em `core/usefuls`). Não depende de `api`, `ingestion` nem dos parsers.
- `api` só lê os models. Não depende de `ingestion` nem dos parsers.
- **Nenhuma seta volta.** Um teste de arquitetura garante isso (seção 8.3).

### 3.3 Fluxo após a refatoração

```
tasks.process_file_in_background(id)
  │
  ├─ 1. baixa os bytes do S3                        (sem mudança)
  ├─ 2. parser = registry.get(methodology, type_file)
  ├─ 3. result = parser.parse(conteudo, contexto)   (puro: sem banco)
  ├─ 4. structures.graph.validate(result)           (referências e ciclos)
  ├─ 5. se houver erros: registra o relatório no log e para
  └─ 6. ingestion.ingest(result, source_file)  (transaction.atomic + bulk_create)
```

---

## 4. App `structures`: estruturas de dados

### 4.1 Por que um app só para isso

As estruturas são o **contrato** entre o parser e a ingestão. Concentrá-las em um lugar:
- deixa explícito o que o parser entrega, independentemente de como ele foi escrito;
- permite reaproveitar o grafo e a árvore em outros usos (relatórios, conferências, exportação) sem passar pelo parser;
- evita que cada parser invente seu próprio formato.

O app **não tem models nem migrations**. Ele existe como app Django só para ficar organizado junto dos demais e aparecer no `INSTALLED_APPS`. O código dentro dele é Python puro.

> **Ponto para avaliar (D1):** como ele não usa nada do Django, poderia ser só um pacote Python na raiz, sem entrar no `INSTALLED_APPS`. A recomendação é registrá-lo como app vazio (só `apps.py`) por consistência, mas manter a regra de não importar Django.

### 4.2 Estrutura

```
structures/
├── __init__.py
├── apps.py            # AppConfig vazio
├── codes.py           # tipos de código (ItemCode) e normalização
├── money.py           # conversão segura para Decimal
├── records.py         # registros tipados que o parser entrega
├── result.py          # ParseResult e ParseIssue
├── graph.py           # grafo de composições: referências, ciclos, ordem topológica
├── tree.py            # visão em árvore de uma composição (explosão)
└── tests/
```

### 4.3 Registros tipados (`records.py`)

Imutáveis e leves (`@dataclass(frozen=True, slots=True)`). Os nomes refletem os models atuais para facilitar o mapeamento na ingestão.

```python
from dataclasses import dataclass
from decimal import Decimal

@dataclass(frozen=True, slots=True)
class SourceRef:
    """Origem de um registro na planilha (para mensagens de erro)."""
    sheet: str
    row: int                       # 1-based, como o Excel mostra

@dataclass(frozen=True, slots=True)
class ItemRecord:                  # → GenericItem + GenericDescription
    code: str                      # sempre texto: "0919013", "E9571", "P9824"
    description: str
    unit: str
    origin: SourceRef

@dataclass(frozen=True, slots=True)
class MonetaryValueRecord:         # → MonetaryValue
    code: str
    unit: str
    value: Decimal
    group: str                     # CO / MA / MO / EQ
    classification: str            # PC / CT / PR / IM
    origin: SourceRef

@dataclass(frozen=True, slots=True)
class CompositionRecord:           # → Composition
    code: str
    description: str
    unit: str
    production: Decimal
    fic: Decimal
    group: str                     # code[:2], como hoje
    inputs: tuple["InputRecord", ...]
    origin: SourceRef

@dataclass(frozen=True, slots=True)
class InputRecord:                 # → Equipment/Workman/Material/AuxiliaryActivity/TransportItem
    kind: str                      # EQ / MO / MA / AX / TF / LN / RP / PV / FO
    code: str                      # código do insumo (ou da composição auxiliar)
    quantity: Decimal
    unit: str
    use: Decimal | None = None     # só EQ (utilização produtiva)
    proprietary_code: str | None = None   # só transportes
    origin: SourceRef | None = None
```

Os códigos de grupo (`EQ`, `MO`, `AX`…) reutilizam os valores de `core/usefuls/choices.py`, que devem ser movidos para `structures` (constantes puras) e reexportados em `core` para não quebrar imports.

> **Atenção:** em `choices.py` há valores repetidos entre conjuntos diferentes: `SICRO` e `SANTA_CATARINA` valem `'SC'`, e `MATERIAL` e `MARANHAO` valem `'MA'`. Hoje isso não quebra nada, porque cada valor é gravado em um campo diferente (`methodology`, `uf`, `type_file`/`group`). Ao mover as constantes, agrupe-as em enums separados (`Methodology`, `Uf`, `FileType`, `InputKind`, ou `TextChoices` equivalentes). Assim um `'SC'` nunca é comparado com a constante do conjunto errado. Os valores gravados no banco continuam os mesmos.

### 4.4 Dinheiro (`money.py`)

Um único ponto de conversão para `Decimal`:

```python
def to_decimal(cell: object, *, field: str, origin: SourceRef) -> Decimal: ...
```

Regras:
- `Decimal` e `int` são convertidos diretamente.
- `float`, que é como o xlsx armazena qualquer número: `Decimal(repr(cell))`. O `repr` devolve a representação decimal mais curta que reproduz o float, que é o valor exibido no Excel. Não usar `Decimal(cell)`, que expõe o erro binário.
- Texto: aceitar `"1.234,56"` e `"1234.56"` de forma explícita. Qualquer outro formato gera `ParseIssue`.
- Vazio: erro ou `None`, conforme o campo, decidido por quem chama.

### 4.5 Resultado (`result.py`)

```python
@dataclass(frozen=True, slots=True)
class ParseIssue:
    severity: str                  # "error" | "warning"
    message: str
    origin: SourceRef | None
    column: str | None = None

@dataclass(frozen=True, slots=True)
class ParseResult:
    methodology: str               # SC / SN
    type_file: str                 # AN / SI / MA / MO / EQ
    items: tuple[ItemRecord, ...]
    monetary_values: tuple[MonetaryValueRecord, ...]
    compositions: tuple[CompositionRecord, ...]
    issues: tuple[ParseIssue, ...]

    @property
    def ok(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)
```

O parser **não lança exceção** por problema de dado. Ele acumula `ParseIssue` e segue até o fim, para que um único processamento mostre todos os problemas do arquivo. Exceção fica reservada para falha de leitura, como arquivo corrompido ou formato desconhecido.

### 4.6 Grafo de composições (`graph.py`)

As composições formam um **grafo direcionado**: a composição A usa a auxiliar B (`InputRecord.kind == "AX"`), que por sua vez usa C, e assim por diante.

```python
class CompositionGraph:
    def __init__(self, compositions: Iterable[CompositionRecord]): ...
    def missing_references(self, known_codes: set[str]) -> list[ParseIssue]: ...
    def find_cycles(self) -> list[list[str]]: ...         # DFS com marcação branco/cinza/preto
    def topological_order(self) -> list[str]: ...         # Kahn; folhas primeiro
```

- **Referências:** todo código citado por um insumo precisa existir no próprio arquivo ou nos itens já gravados para a mesma data-base. O conjunto `known_codes` vem da ingestão. O parser não consulta o banco.
- **Ciclos:** um ciclo (A → B → A) é erro. O composition-engine depende dessa estrutura ser acíclica.
- **Ordem topológica:** define a ordem de gravação quando houver dependência entre composições, e serve para a explosão em árvore.

Complexidade: O(V + E), em que V é o número de composições e E o de referências entre elas. Um arquivo analítico estadual tem da ordem de milhares de composições, então o custo é desprezível.

### 4.7 Árvore (`tree.py`)

Visão derivada do grafo para uma composição específica (explosão recursiva das auxiliares), com quantidades acumuladas. É útil para conferência e testes, e pode ser compartilhada com o composition-engine no futuro. Não é necessária para a ingestão: fica como segunda fase.

---

## 5. App `parsers`: núcleo plugável

### 5.1 Contrato

```python
# parsers/base.py
from typing import Protocol

@dataclass(frozen=True, slots=True)
class ParseContext:
    methodology: str
    type_file: str
    uf: str
    type_system: str               # ON / DS / NA
    data_base: date
    sheet_name: str | None = None

class Parser(Protocol):
    methodology: str               # "SC"
    type_file: str                 # "AN"
    def parse(self, content: bytes, context: ParseContext) -> ParseResult: ...
```

### 5.2 Registro de parsers (`registry.py`)

```python
_registry: dict[tuple[str, str], Parser] = {}

def register(parser: Parser) -> None:
    key = (parser.methodology, parser.type_file)
    if key in _registry:
        raise ImproperlyConfigured(f"Parser duplicado para {key}")
    _registry[key] = parser

def get(methodology: str, type_file: str) -> Parser:
    try:
        return _registry[(methodology, type_file)]
    except KeyError:
        raise UnsupportedFileType(methodology, type_file) from None

def available() -> list[tuple[str, str]]: ...
```

### 5.3 Como funciona o plug and play

Cada metodologia é um **app Django próprio** que se registra no `ready()`:

```python
# parsers_sicro/apps.py
class ParsersSicroConfig(AppConfig):
    name = "parsers_sicro"

    def ready(self):
        from parsers import registry
        from .analytic import SicroAnalyticParser
        from .synthetic import SicroCompositionsParser, SicroMaterialsParser, ...
        for parser in (SicroAnalyticParser(), SicroCompositionsParser(), ...):
            registry.register(parser)
```

```python
# config/settings.py
INSTALLED_APPS = [
    ...,
    "structures",
    "parsers",
    "parsers_sicro",
    # "parsers_sinapi",   ← descomentar quando existir
    "core",
]
```

- **Incluir uma metodologia:** criar o app `parsers_<nome>`, implementar `Parser` e adicioná-lo ao `INSTALLED_APPS`.
- **Retirar:** remover do `INSTALLED_APPS`. Um upload desse tipo passa a falhar com `UnsupportedFileType` e uma mensagem clara.
- O `core` não muda em nenhum dos dois casos.
- O admin pode mostrar `registry.available()` para validar o upload (metodologia e tipo de arquivo suportados) antes de enfileirar a tarefa.

> **Ponto para avaliar (D2):** a alternativa mais simples é um app `parsers` único com subpacotes `sicro/`, `sinapi/` e uma lista em `settings.PRICEBOOK_PARSERS`. Ela tem menos apps, mas "plugar" passa a depender de uma configuração específica do projeto em vez do mecanismo padrão do Django.

### 5.4 Leitores (`parsers/readers/`)

```python
class Row(NamedTuple):
    number: int                    # 1-based, como no Excel
    cells: tuple[object, ...]

class SheetReader(Protocol):
    name: str
    def sheet_names(self, content: bytes) -> list[str]: ...
    def iter_rows(self, content: bytes, sheet: str | None = None) -> Iterator[Row]: ...
```

- **Implementação padrão:** `python-calamine`. Escrito em Rust, lê `.xlsx` e `.xls` e substitui pandas, numpy, openpyxl e xlrd de uma vez.
- **Alternativa:** `openpyxl` com `read_only=True, values_only=True`, que é puro Python e já é dependência hoje.
- O leitor devolve **células cruas**, sem inferência. A tipagem é responsabilidade do parser, com as funções de `structures`.
- Os dois leitores entregam **as mesmas células**: vazio vira `None` (o calamine devolve `""`), número sem fração vira `int` (o calamine devolve todo número do xlsx como `float`) e data à meia-noite vira `date`. Cada linha traz o número que o Excel mostra, para as mensagens de erro.
- Os leitores ficam atrás do protocolo e podem ser trocados por configuração. O teste de equivalência entre os dois leitores entra na suíte do app.

> **D3 (decidida):** `python-calamine` é o leitor padrão. Nas 7 planilhas de DF 07/2023, os dois leitores devolveram os mesmos valores, e o calamine levou 1,7 s no total contra 23,2 s do openpyxl (1,6 s contra 22,1 s só no analítico). Versão fixada em **0.8.3**, a última que aceita Python 3.10 (a partir da 0.9.0 o mínimo é 3.11). O `openpyxl` fica como reserva, e a equivalência entre os dois roda na suíte do `parsers` com as planilhas reais. **Fase 7:** o openpyxl saiu do projeto; o calamine é o único leitor. Os testes geram planilhas com `parsers/testing.py`, que escreve xlsx só com a biblioteca padrão.

---

## 6. App `parsers_sicro`

### 6.1 Estrutura

```
parsers_sicro/
├── apps.py               # registra os parsers no registry
├── rules.py              # tabela de classificação de linhas (regex → tipo)
├── analytic.py           # máquina de estados do ANALÍTICO
├── synthetic.py          # SI, MA, MO, EQ (detecção de cabeçalho + tabela)
├── layout.py             # posições de coluna e marcadores textuais do SICRO
└── tests/
    ├── fixtures/         # recortes pequenos de planilhas reais
    └── ...
```

### 6.2 Classificação de linhas (`rules.py`)

A cadeia de `if/elif` atual vira uma **tabela ordenada de regras**. Cada regra tem um nome, um predicado e um construtor. A primeira que casar vence.

```python
@dataclass(frozen=True)
class RowRule:
    name: str
    matches: Callable[[RawRow], bool]
    build: Callable[[RawRow, ParseState], RowEvent]

RULES: tuple[RowRule, ...] = (
    RowRule("cabecalho_sicro",      is_sicro_banner,        build_fic),
    RowRule("custo_unitario",       is_unit_cost_line,      build_production),
    RowRule("abre_composicao",      is_composition_header,  build_open_composition),
    RowRule("equipamento",          code_matches(r"[EA]\d{4}"), build_equipment),
    RowRule("mao_de_obra",          code_matches(r"P\d{4}"),    build_workman),
    RowRule("material",             is_material_line,       build_material),
    RowRule("atividade_auxiliar",   is_auxiliary_line,      build_auxiliary),
    RowRule("tempo_fixo",           is_fixed_time_line,     build_fixed_time),
    RowRule("transporte_3_meios",   is_three_way_transport, build_transports_ln_rp_pv),
    RowRule("transporte_ferroviario", is_rail_transport,    build_transport_fo),
    RowRule("ignorar",              is_blank_or_title,      ignore),
)
```

Cada predicado fica isolado e tem teste unitário com linhas reais. Uma linha que não casa com nenhuma regra gera `ParseIssue("warning", "linha não reconhecida", origin)`, em vez de ser descartada sem aviso.

> As regras acima reproduzem o comportamento de `AllocationPreparer` e `CompositionPreparer` (seção 1.1). A ordem e os predicados devem ser copiados exatamente do código atual na primeira versão. Melhorias vêm depois, já cobertas pelos testes de referência.

### 6.3 Máquina de estados do ANALÍTICO (`analytic.py`)

Hoje o arquivo é percorrido duas vezes, com listas paralelas. A proposta é uma única passada:

```
                 cabecalho_sicro / custo_unitario
                 (atualiza fic / produção da composição atual)
                           ┌──────┐
                           ▼      │
  ┌────────┐ abre_composicao ┌──────────────┐ insumo (EQ/MO/MA/AX/transporte)
  │ INÍCIO │────────────────▶│ EM_COMPOSIÇÃO│◀───────────────┐
  └────────┘                 └──────┬───────┘────────────────┘
      │ insumo                      │ abre_composicao
      ▼                             ▼
  ParseIssue("insumo        fecha a composição atual
  antes de composição")     e abre a próxima
```

- O estado guarda a composição aberta e os insumos acumulados.
- Ao abrir a próxima composição, ou no fim do arquivo, a atual é **fechada**: vira um `CompositionRecord` imutável, e os campos obrigatórios (FIC, produção, unidade) são validados.
- Os marcadores textuais ("SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO", "Custo Unitário de Referência", "Valores em reais (R$)") ficam em `layout.py`, num só lugar.

> **Atenção (D4):** no código atual, FIC, produção/unidade e código vêm de **três linhas diferentes** de cada bloco ("SISTEMA DE CUSTOS…", "Custo Unitário de Referência" e "Valores em reais (R$)"). Elas são guardadas em listas separadas e só se juntam pelo índice (`CompositionPreparer.get_bulk_create_list`), o que pressupõe que cada bloco tenha exatamente uma linha de cada tipo. A máquina de estados precisa definir explicitamente qual linha abre o bloco e reproduzir exatamente a associação atual. Este é o ponto de maior risco da migração e deve ser o primeiro coberto pelos testes de referência, conferindo a ordem dessas linhas em planilhas reais.

> **D4 (resolvida na fase 6):** em DF 07/2023 cada bloco tem as três linhas, nesta ordem: título (FIC na coluna 7, vazia neste arquivo, então FIC 0, como o `fillna` antigo), "Custo Unitário de Referência" (produção e unidade) e "Valores em reais (R$)" (código e descrição). O parser associa as três ao próprio bloco e dá erro se um bloco não tiver exatamente uma linha de título e uma de custo unitário, em vez de deslocar FIC e produção para a composição seguinte. A primeira linha não vazia da planilha é descartada, como fazia o `read_excel` com `names=`.

### 6.4 Sintéticos (`synthetic.py`)

Reaproveitam a lógica de detecção que já existe em `synthetic_validator.py` e `si_validator.py`:
1. localizar a primeira linha de dados;
2. tipar cada linha (código, descrição, unidade, valor);
3. gerar `ItemRecord` e `MonetaryValueRecord`;
4. checar duplicidade de códigos (já existe hoje).

As checagens hoje feitas com `.str.fullmatch` e `to_numeric` viram funções por célula em `structures`/`parsers_sicro`. O volume (milhares de linhas) não justifica vetorização.

---

## 7. Ingestão (app `ingestion`)

O que hoje está em `processing_file.py` e `data_structure.py` (os `*Preparer`) vira o adaptador:

```
ingestion/
├── pipeline.py        # parse(), ingest(result, source_file) -> IngestReport, process()
├── writers.py         # bulk_create por tipo de model (uma consulta por passo)
└── tasks.py           # tarefas do Celery: um arquivo e uma data-base inteira
```

> Implementado na fase 5 para os sintéticos e na fase 6 para o analítico. As consultas de apoio (unidades, itens e descrições) ficaram dentro de `writers.py`, uma por passo, e o relatório (`IngestReport`) em `pipeline.py`. No analítico, códigos, descrições e unidades que a data-base não tem recusam o arquivo antes de gravar (o caminho antigo parava com `KeyError` no meio); ciclos entre composições viram aviso, porque o caminho antigo não os verifica e recusar mudaria quais arquivos são aceitos.

```python
def ingest(result: ParseResult, source_file: SourceFile) -> IngestReport:
    if not result.ok:
        raise IngestionRefused(result.issues)

    known = lookups.load(source_file)              # códigos já gravados na data-base
    issues = CompositionGraph(result.compositions).missing_references(known.codes | result_codes)
    if issues:
        raise IngestionRefused(issues)

    with transaction.atomic():
        writers.items(result.items, source_file, known)
        writers.monetary_values(result.monetary_values, source_file, known)
        writers.compositions(result.compositions, source_file, known)
        writers.inputs(result.compositions, source_file, known)
    return IngestReport(...)
```

- **Tudo ou nada:** com `transaction.atomic()`, uma falha no meio não deixa o banco pela metade, coisa que hoje pode acontecer.
- **Sem consultas dentro de laços:** os dicionários de consulta (`lookups`) são montados uma vez.
- Os `bulk_create(..., ignore_conflicts=True)` atuais são mantidos para não mudar o comportamento.
- `tasks.process_file_in_background` passa a registrar o relatório (erros ou contagens) no log, e o `status` só vira `True` se a ingestão terminar.

> **D5 (descartada):** a proposta era acrescentar ao `SourceFile` um campo `processing_report` (JSON) e um status com mais estados. A modelagem do banco fica como está, então o relatório vai para o log e o `status` continua booleano.

---

## 8. Testes

### 8.1 Por camada

| Camada | O que testar | Precisa de banco? |
|---|---|---|
| `structures` | `to_decimal`, normalização de códigos, ciclos e ordem topológica com grafos pequenos montados à mão | Não |
| `parsers` | registro (duplicidade, tipo não suportado), equivalência entre leitores | Não |
| `parsers_sicro` | cada regra de `rules.py` com linhas reais, máquina de estados com recortes do ANALÍTICO, sintéticos com recortes de SI/MA/MO/EQ | Não |
| `ingestion` | mapeamento para os models, transação (falha no meio não grava nada), referências ausentes | Sim |

### 8.2 Testes de referência (antes de começar)

1. Processar arquivos SICRO reais com o **código atual** (pandas) e exportar o resultado gravado no banco: itens, valores, composições e insumos, ordenados e em JSON.
2. Guardar essa exportação como referência no repositório (arquivos compactados, como já foi feito no composition-engine).
3. Cada fase da migração precisa reproduzir a referência. Qualquer diferença tem de ser explicada e documentada; a esperada é o arredondamento de float para `Decimal`.

Os testes de equivalência que já existem (`test_si_preparation_equivalence`, `test_synthetic_preparers_equivalence`, `test_processing_integrity`…) servem de base.

### 8.3 Teste de arquitetura

Um teste percorre os arquivos `.py` de `structures`, `parsers` e `parsers_*` com `ast` e falha se encontrar:
- `import django` ou `from django…` (exceto nos `apps.py`, que podem importar `django.apps`);
- `import core` ou `from core…`;
- em `structures`, qualquer import de `parsers`.

Alternativa pronta: a biblioteca `import-linter`, com contratos declarados no `pyproject.toml`.

### 8.4 CI

Os testes de `structures` e `parsers*` não precisam de banco e rodam em segundos. Podem virar um job separado no `ci.yml`, o que dá retorno rápido quando só o parser mudar.

---

## 9. Plano de migração

| Fase | Entrega | Critério de pronto |
|---|---|---|
| 0 | Testes de referência com o código atual (seção 8.2) | **Concluída.** Caso `df-2023-07` (SICRO DF 07/2023) gravado e verde |
| 1 | App `structures`: registros, `money`, `result`, `graph`, e `choices` movido | **Concluída.** Testes unitários e de arquitetura verdes; nenhuma migration nova |
| 2 | App `parsers`: contrato, registro e leitores (calamine e openpyxl) | **Concluída.** Equivalência entre leitores nas 7 planilhas de DF 07/2023 |
| 2b | Separação do `core` por domínio: `api` (consulta) e `ingestion` (tarefa, admin do `SourceFile`, referência). Models ficam no `core` | **Concluída.** URLs, nome da tarefa do Celery e banco sem mudança; referência verde |
| 3 | `parsers_sicro`: **SI** | **Concluída.** Leitura idêntica à preparação antiga nas 6.370 linhas do SI de DF 07/2023 (`ingestion/tests/test_parser_equivalence.py`). A gravação no banco é conferida pela referência na fase 5 |
| 4 | `parsers_sicro`: **MA, MO, EQ** | **Concluída.** Leitura idêntica à preparação antiga nos 5 arquivos (MA, MO e EQ sem e com desoneração) de DF 07/2023. A gravação no banco é conferida pela referência na fase 5 |
| 5 | `ingestion` ligado por tipo de arquivo, com flag (`PRICEBOOK_NEW_PIPELINE = {"SI", "MA", …}`) | **Concluída.** Padrão SI, MA, MO e EQ no caminho novo; referência de DF 07/2023 reproduzida pelo caminho antigo e pelo configurado (a chave saiu na fase 7) |
| 6 | `parsers_sicro`: **ANALÍTICO** (máquina de estados), com validação do grafo | **Concluída.** 6.370 composições e 61.128 insumos idênticos à leitura antiga; referência de DF 07/2023 reproduzida com todos os tipos pelo caminho novo |
| 7 | Remoção do caminho antigo: `processing_file.py`, `data_structure.py`, validadores baseados em pandas | **Concluída.** pandas, numpy, openpyxl, xlrd, pyxlsb, odfpy e SQLAlchemy fora do `requirements.txt`; chaves `PRICEBOOK_NEW_PIPELINE` e `PRICEBOOK_READER` removidas; referência de DF 07/2023 verde |
| 8 (opcional) | `tree.py`, `parsers_sinapi` | — |
| 9a | Ordem de processamento por data-base (seção 13.2): tarefa `process_data_base`, trava, verificação no analítico, ação "Processar data-base" | **Concluída.** Analítico recusado sem os quatro sintéticos processados; ordem do caso `df-2023-07` testada |
| 9b | Envio de todos os arquivos num só request, com identificação pelo conteúdo (seção 13.4) | **Concluída.** "Enviar data-base" no admin; os 10 relatórios de DF 07/2023 identificados (7 ingeridos, 3 ignorados) |

\* Saiu na fase 7, junto com o caminho antigo: o calamine ficou como leitor único.

Os dois caminhos convivem entre as fases 3 e 7. A flag permite voltar ao caminho antigo para um tipo de arquivo sem novo deploy de código.

---

## 10. Decisões em aberto

| # | Decisão | Recomendação |
|---|---|---|
| D1 | `structures` como app Django (sem models) ou pacote Python simples | App sem models, por organização, mantendo a proibição de importar Django |
| D2 | Um app por metodologia (`parsers_sicro`) ou app único com subpacotes | Um app por metodologia: o plug and play usa o `INSTALLED_APPS` do próprio Django |
| D3 | Leitor padrão: `python-calamine` ou `openpyxl` | **Decidida:** `python-calamine` 0.8.3, único leitor desde a fase 7 |
| D4 | Associação de FIC e produção a cada composição no ANALÍTICO | Reproduzir exatamente o comportamento atual e documentar a regra em `layout.py` |
| D5 | Relatório de processamento e status com mais estados no `SourceFile` | **Descartada:** a modelagem do banco não muda. O relatório vai para o log |
| D6 | Extrair `structures` e `parsers*` para um repositório próprio | Não por enquanto. Só se outro serviço precisar ler planilhas SICRO diretamente |
| D7 | Nomes dos apps (`structures`/`parsers` ou em português) | Seguir o padrão em inglês dos models atuais |
| D8 | Ordem por data-base: cadeia de tarefas (uma por arquivo) ou tarefa única que percorre os arquivos | **Decidida: tarefa única.** A trava precisa cobrir a sequência inteira; numa cadeia, cada tarefa teria de repassá-la à seguinte. A tarefa de cada arquivo continua a mesma |

---

## 11. Riscos

| Risco | Mitigação |
|---|---|
| A máquina de estados do AN associar FIC ou produção à composição errada | Fase 6 só depois da referência; teste específico por composição (D4) |
| O leitor novo tipar uma célula de forma diferente do pandas (ex.: código numérico perdendo zeros à esquerda) | O leitor devolve células cruas; normalização de código em `structures.codes`; teste de equivalência entre leitores |
| Diferença de centavos na troca de `float64` por `Decimal(repr(...))` | Comparar com a referência; documentar toda diferença encontrada |
| Planilhas de outras UFs ou datas-base com layout ligeiramente diferente | Recortes de várias UFs e datas-base em `tests/fixtures`; linhas não reconhecidas geram aviso, não são descartadas |
| Migração longa com dois caminhos convivendo | Fases curtas, uma por tipo de arquivo, com flag |

---

## 12. Referências no código atual

- `ingestion/tasks.py` (era `core/tasks.py`): `process_file_in_background`, ponto de entrada (Celery). O nome da tarefa continua `core.tasks.process_file_in_background`.
- `core/usefuls/processing_file.py`: `FileXlsxPreparer`, `FileXlsxProcessor`, `AllocationPreparer` e demais `*Preparer`.
- `core/usefuls/data_structure.py`: `CompositionPreparer` e preparadores de insumos.
- `core/usefuls/si_validator.py`, `synthetic_validator.py`, `analytical_validator.py`, `xlsx_validator.py`: detecção e validação.
- `core/usefuls/choices.py`: códigos de metodologia, tipo de arquivo, grupos e UFs.
- `core/models.py`: `SourceFile`, `GenericItem`, `GenericDescription`, `MonetaryValue`, `Composition`, `EquipmentItem`, `WorkmanItem`, `MaterialItem`, `AuxiliaryActivityItem`, `TransportItem`.

---

## 13. Melhoria planejada: sintéticos antes do analítico

**Pedido:** os arquivos de uma mesma data-base devem ser processados sempre na mesma ordem, com todos os sintéticos antes do analítico.

### 13.1 Situação atual

- O upload pelo admin já grava a planilha no S3 (`STORAGES["default"]` é o `S3Boto3Storage`).
- A ação "Processar arquivo" enfileira **um** arquivo (`process_file_in_background.delay(id)`).
- O worker roda com `--concurrency=2` (`Procfile`).

Nada impede que o analítico seja processado antes dos sintéticos, ou ao mesmo tempo que eles. Quando isso acontece, o analítico não encontra os itens e as composições da data-base (`KeyError` no meio da gravação) ou grava os insumos ligados a dados incompletos.

### 13.2 Proposta (sem mudar a modelagem)

1. **Ordem fixa por tipo**, definida em um só lugar (`ingestion/ordering.py`): SI, MA, MO, EQ e, por último, AN. Dentro do mesmo tipo, onerado antes de desonerado. É a ordem do caso de referência `df-2023-07`.
2. **Ação nova no admin, "Processar data-base"**: para cada data-base (metodologia e data) dos arquivos selecionados, enfileira a tarefa `process_data_base`. Ela pega os `SourceFile` pendentes (`status=False`) da data-base, ordena e chama `process_file_in_background` para cada um, um de cada vez. Se um falhar, a tarefa para e os seguintes (o analítico, por último) não rodam.
3. **Trava por data-base**: um lock no Redis, que já é o broker, com chave como `pricebook:SC:2023-07-01`, pego no início da tarefa e solto no fim. Impede duas execuções da mesma data-base ao mesmo tempo, mesmo com `concurrency=2`. Data-bases diferentes continuam em paralelo. O lock expira sozinho depois de uma hora, para não prender a data-base se o worker morrer no meio.
4. **Verificação no analítico**: antes de processar um AN, `process_file_in_background` confere se os quatro sintéticos (SI, MA, MO e EQ) da mesma metodologia e data-base já estão com `status=True`. Se não estiverem, recusa com uma mensagem clara. Isso protege também a ação atual, de um arquivo só.

Não precisa de campo novo nem de migration: o `status` booleano já marca o que foi processado.

### 13.3 Sobre buscar os arquivos do S3 por streaming

O `get_object` do S3 já devolve um stream (`StreamingBody`). Mas o xlsx é um arquivo zip, e o índice do zip fica no fim do arquivo. Por isso a planilha não pode ser interpretada enquanto chega: ela precisa ser baixada inteira antes de ser lida, na memória ou num arquivo temporário. O streaming serve para baixar em blocos para um arquivo temporário (`SpooledTemporaryFile`) sem ocupar muita memória, o que ajuda no analítico de 7,7 MB. **A ordem quem garante é a cadeia de tarefas**, não o streaming.

### 13.4 Envio de todos os arquivos da data-base de uma vez

No admin, um formulário "Enviar data-base" recebe metodologia, UF, data-base e **vários arquivos no mesmo request** (campo de upload múltiplo do Django, com `allow_multiple_selected`). Ao enviar:

1. **Cada arquivo é identificado pelo conteúdo**, não pelo nome, que muda conforme quem baixou. Nas planilhas do DNIT:
   - **tipo:** os detectores atuais reconhecem SI, MA, MO e EQ pelo formato das linhas; o analítico tem "Custo Unitário de Referência" no cabeçalho;
   - **sistema:** mão de obra e equipamentos trazem "Com desoneração" ou "Sem desoneração" no cabeçalho. Sem a marcação, o arquivo é onerado. Materiais são sempre NA;
   - **UF e data-base:** o cabeçalho traz, por exemplo, "Distrito Federal - Julho/2023". Isso é conferido com o que foi preenchido no formulário.
2. **Arquivos que o sistema não ingere** (Origem de Preços, Encargos Sociais) são ignorados e listados na mensagem de retorno.
3. **Tudo ou nada:** se algum arquivo não for reconhecido, divergir da UF ou data-base informada, ou repetir um `SourceFile` existente (restrição `unique_file`), nada é gravado e o formulário mostra o problema de cada arquivo.
4. Se tudo estiver certo, os `SourceFile` são criados (o upload para o S3 acontece no `save`, como hoje), e a cadeia ordenada do item 13.2 é enfileirada.

O formulário só cria `SourceFile` com os campos que já existem, sem mudar a modelagem. A identificação pelo conteúdo é Python puro e fica em `parsers_sicro/identify.py`, ao lado dos detectores, e chega à `ingestion` pelo registro do núcleo (`parsers.registry.identify`), como os parsers. Assim ela já usa o leitor novo e ganha testes com as planilhas do caso de referência, incluindo as que devem ser ignoradas.

> **Implementado (fase 9b):** botão "Enviar data-base" na lista de arquivos do admin (`ingestion/admin.py`, `ingestion/upload.py`). A UF e a data-base informadas são conferidas com o cabeçalho de cada arquivo; o mês vai no formato MM/AAAA.

### 13.5 Quando fazer

A ordem e a trava (13.2) são independentes dos parsers. A identificação pelo conteúdo (13.4) depende do leitor da fase 2 e dos detectores das fases 3 e 4. Faz mais sentido fazer tudo junto da fase 5, quando o `tasks.py` passa a chamar o caminho novo, para mexer nele uma vez só.

## 14. SICRO em PDF

Em alguns anos o DNIT só publicou os relatórios do SICRO em PDF. Eles têm o
mesmo conteúdo do xlsx, com outra disposição, e geram os mesmos registros.
A modelagem não muda. A única mudança no banco é a migration
`0002_sourcefile_accepts_pdf`, que só altera o validador de extensão do
`SourceFile`.

- O formato é detectado pelo conteúdo (`parsers.formats`), e o registro
  de parsers usa a chave (metodologia, tipo, formato).
- `parsers.readers.pdf` usa pdfplumber. Ele foi escolhido por ser simples
  de manter, mesmo sendo mais lento: o analítico de DF 01/2017 (6.060
  páginas) leva cerca de 6 minutos. O leitor devolve palavras com
  posição, página a página.
- `parsers_sicro.pdf_synthetic` lê SI, MA, MO e EQ, e
  `parsers_sicro.pdf_analytic` lê o AN. As regras de leitura estão
  descritas no docstring de cada módulo.
- Os custos impressos não são lidos. O composition-engine recalcula os
  custos das composições ingeridas e os confere.
- Caso de teste: `ingestion/tests/reference_cases/df-2017-01` (os quatro
  sintéticos e 5 páginas do analítico).

### 14.1 Problemas do próprio PDF (DF 01/2017)

Lidos os 6.060 blocos do analítico, 6.045 saem sem erro. Os que restam
são defeitos do arquivo publicado, não da leitura:

| Problema | Ocorrências | Efeito |
|---|---|---|
| Quantidade em branco (o custo da linha está impresso) | 26 linhas em 15 composições | composição ignorada na leitura |
| Linha de tempo fixo só com o código do item | 3 | composição ignorada na leitura |
| Código de 6 dígitos (zero à esquerda perdido), por exemplo 407819 | 12 | aviso; lido como 0407819 |
| Descrição truncada no sintético SI (o AN traz a descrição inteira) | 4 composições | composição ignorada na ingestão |
| Insumo ausente dos sintéticos (M3511 em 36 linhas, 5931414 em 1) | 19 composições | composição ignorada na ingestão |

### 14.2 Política: pular a composição com problema

Decisão do projeto: no analítico em PDF, uma composição com problema é
pulada, e as outras são gravadas. O arquivo não é recusado por causa dela.

- O parser marca o resultado com `skip_bad_compositions`. Os erros de
  cada composição pulada viram avisos "composição X ignorada: motivo", e
  o código dela vai para `ParseResult.skipped`.
- Na ingestão, se o resultado tem essa marca, as composições que citam
  algo ausente da data-base (código, descrição ou unidade) também são
  puladas, com o mesmo tipo de aviso. As demais são gravadas numa
  transação só.
- O relatório da ingestão informa quantas composições foram ignoradas,
  e os avisos dizem quais e por quê.
- Se nenhuma composição sobrar, o arquivo é recusado.
- O analítico em xlsx continua tudo ou nada.

Em DF 01/2017 isso dá 6.022 composições gravadas e 38 ignoradas (15 na
leitura e 23 na ingestão).

## 15. Fila de processamento no banco (sem Celery e Redis)

Decisão do projeto: o processamento em segundo plano deixa de usar Celery
e Redis. A fila passa a ser a tabela `IngestionRun`, a mesma do histórico
(seção 14). Migration `0004_ingestion_queue`: só as tabelas do histórico
mudam.

| Antes | Agora |
|---|---|
| `process_data_base.delay(...)` manda uma mensagem ao Redis | `jobs.enqueue_data_base(...)` cria linhas "Na fila" no banco |
| worker do Celery (`celery -A config worker`) | `python manage.py run_worker` (app `workers`) |
| trava por data-base no Redis (`ingestion/locks.py`) | `claim_next` não escolhe item de uma data-base com outro em andamento |
| parar no primeiro arquivo com falha | o analítico é recusado se faltar sintético processado, e a recusa fica registrada |
| trava expira em 1 h | item "Em andamento" há mais de 2 h vira falha (`release_stale`) |
| arquivo lido do S3 com `boto3` | arquivo lido pelo storage do Django (`FileField.open`) |

Garantias:

- **Atomicidade do envio:** arquivos e pedidos de processamento são
  gravados na mesma transação. Antes, o pedido ia para o Redis num
  `on_commit`, e uma falha nesse momento deixava arquivos sem pedido.
- **Um item, um worker:** o item é escolhido com `SELECT ... FOR UPDATE
  SKIP LOCKED` (PostgreSQL), dentro da transação que o marca "Em
  andamento". Dois workers nunca pegam o mesmo item. No SQLite, que
  serializa as escritas, o efeito é o mesmo.
- **Ordem:** a data-base que entrou primeiro na fila é atendida
  primeiro; dentro dela vale a ordem de `ingestion.ordering`.
- **Pedido repetido:** um arquivo que já está na fila ou em andamento
  não entra de novo.

Custo: o worker consulta o banco a cada 5 segundos quando a fila está
vazia. É uma consulta simples por índice, irrelevante para o volume deste
sistema (algumas dezenas de arquivos por mês).

### 15.1 App `workers`: transporte separado do negócio

O mecanismo de execução fica no app `workers`, que não depende de nenhum
app do projeto (o teste de arquitetura garante):

- `workers.register(nome, drain)`: um app registra a função que processa
  a sua fila (o `ingestion` registra `jobs.drain` no `ready()`).
- `workers.notify()`: um app avisa que pôs trabalho na fila (o
  `ingestion` avisa depois do commit, em `enqueue_file`).
- `WORKERS_BACKEND`: o backend que decide quando as drenagens rodam.
  Hoje, `PollingBackend` (o comando `run_worker` chama as drenagens a cada
  5 s; `notify()` não faz nada).

O estado da fila e as regras (ordem, uma data-base por vez, itens
travados) ficam no `ingestion`, no banco. Assim, trocar o transporte não
muda o comportamento: um backend Celery teria uma tarefa que chama
`workers.drain_all()` e um `notify()` que a enfileira; vários workers ao
mesmo tempo continuam seguros, porque `claim_next` reserva cada item.
O `ingestion` só pode usar a API pública (`import workers`), nunca um
backend específico.

## 16. Um analítico por mês, preços por UF

Regra do domínio: a estrutura das composições (o analítico) é a mesma em
todas as UFs e nos dois sistemas; só os custos de mão de obra e de
equipamento mudam entre onerado e desonerado, e eles não são lidos do
analítico. Os sintéticos (SI, MA, MO, EQ) são preços e mudam por UF e
sistema.

- `SourceFile` (migration 0007): `unique_file` (sem a UF) vira
  `unique_analytic_per_data_base` (um AN por metodologia e mês) e
  `unique_synthetic_per_uf` (um sintético por mês, UF, sistema e tipo).
  A migration para, com a lista, se o banco já tiver dois analíticos no
  mesmo mês.
- Envio de data-base: o analítico é ignorado, com aviso, quando a
  estrutura do mês já foi ingerida ou já veio no mesmo envio.
- Ordem: o analítico exige cada tipo de sintético processado em alguma
  UF do mês (as consultas da gravação já eram por data-base).
- `CompositionValidation`: ligada ao SI da UF e do sistema, de onde vem
  o custo de referência; uma validação por composição, mês, UF e
  sistema. A API recebe o id do SI.

## 17. Models por app

O `core` guarda só o catálogo do scraper. Os outros models ficam no app
dono do domínio:

| App | Models |
|---|---|
| `core` | `SourceFile`, `Unit`, `GenericItem`, `GenericDescription`, `MonetaryValue`, `Composition` e os insumos |
| `ingestion` | `IngestionRun` (fila e histórico) e `IngestionIssue` |
| `validations` | `CompositionValidation` |

`structures`, `parsers` e `parsers_*` não têm models (não importam o
Django), e `workers`, `api` e `config` não têm dados próprios.

Como o pricebook-engine ainda não estava em produção, as migrations foram
refeitas: o `core` ficou com `0001` (a do scraper), `0002` (PDF) e `0003`
(SourceFile enxuto e restrições por UF), e o `ingestion` e o
`validations` ganharam a sua `0001`. Um banco criado antes disso precisa
ser recriado.

O `core` não depende de nenhum outro app. Filtros e campos que outros
apps mostram nas telas do catálogo (problemas de processamento,
validação das composições) entram por `core.admin_extensions`.

## 18. Validação das composições pelo pricebook-engine (via manifold-api)

Quem pede a validação é o pricebook-engine, dono dos dados: ação
"Validar composições (composition-engine)" num SI, no admin. Não há
gravação externa: o endpoint `POST /validacoes-composicoes/` e o
`COMPOSITION_ENGINE_TOKEN` foram removidos; `/validacoes-composicoes/`
ficou só de leitura.

```
admin (SI) → ValidationRequest "na fila" → worker (app workers)
  para cada composição do analítico do mês:
    POST manifold-api /api/integrations/composition-engine/calcular-composicao/
         (Bearer = ServiceCredential do Service pricebook-engine)
      → composition-engine POST /compositions/{código}/calculate
         (JWT do Manifold, aud composition-engine, scope composition:calculate)
         → lê composições e preços pela integração "scraper" do Manifold,
           que aponta para o pricebook-engine
      ← unit_cost
    |unit_cost - preço no SI| <= 0,02 → validada; senão divergente;
    falha no cálculo → erro
```

- Um pedido por SI (mês, UF e sistema). O andamento aparece em "Pedidos
  de validação"; os resultados, nas composições (filtro e histórico) e
  em "Validações de composições".
- Parada do worker: o pedido volta para a fila e continua de onde parou.
  Falta de configuração, credencial recusada ou rede fora: o pedido para
  como falha. Vinte cálculos seguidos com erro também param o pedido.
- O manifold-api responde 502 a qualquer erro no composition-engine;
  esses casos ficam como "erro no cálculo" daquela composição.
- Cadastro no manifold-api: `scripts/configurar_ambiente_local.py` do manifold-api (ver `docs/manifold/README.md`).
- `valores-monetarios` ganhou o filtro `source_file_uf`. O
  composition-engine ainda não o envia: com preços de mais de uma UF no
  mesmo mês, ele precisa passar a enviar a UF do cálculo.

## 19. Índices de reajustamento do DNIT

Os PDFs de índices de reajustamento de obras rodoviárias não são arquivos de uma metodologia (não têm UF, sistema nem data-base), então não passam pelo `ingestion`. São dois apps:

- `parsers_indices` (Python puro): `reader.read(bytes)` devolve os valores (`IndexValue`: rótulo, rótulo normalizado, base, mês, valor) e os problemas. Ele acha as colunas de mês pelo título ("jan/05" ou "01/24"), põe cada número na coluna de título mais próxima (meses faltando ficam vazios) e confere a coluna "Variação no mês" com a variação calculada.
- `indices` (Django): séries (nome + base), grafias normalizadas de cada série, valores mensais, revisões e publicações. A publicação é o PDF enviado e também o item da fila (registrada no `workers`).

Uma série é identificada por nome e base: quando o DNIT rebaseia (ago/1994 → dez/2000), é outra série. As grafias resolvem as variações de nome entre os anos ("Terraplanagem"/"Terraplenagem", "Emulsões (RR1C e RR2C)"/"Emulsão Asfáltica"). O cadastro inicial (`indices/seed.py`) tem as 33 séries e as 50 grafias dos PDFs de 1994 a out/2026.

O PDF é gravado inteiro ou recusado: erro de leitura ou rótulo sem grafia cadastrada recusa o PDF todo. Variação acima de 15% de um mês para o seguinte gera aviso. O `tests/test_architecture.py` permite que `indices` importe `parsers_indices`, e só ele.

## 20. Preços ANP de produtos asfálticos

Mesmo desenho dos índices (seção 19): `parsers_anp` (Python puro) lê as duas planilhas da ANP, por UF (mês | produto | estado | preço) e por região (produto | mês | Norte … Sul | Brasil), e o app `anp` grava. A fila é registrada no `workers`.

- Um preço é identificado por produto, abrangência (UF ou região), local e mês. "-" (UF: menos de três distribuidoras) e "***" (região: sem comercialização) não são gravados, e uma célula vazia não apaga um preço já gravado.
- Os nomes dos produtos são resolvidos por grafias normalizadas. Em set/2015 a ANP renomeou os CAP com polímero ("SBS 55-75" → "55-75-E"); as duas grafias apontam para o mesmo produto. Duas grafias com preço no mesmo mês e local recusam a planilha.
- `SicroAsphaltMaterial` liga o código SICRO (que publica esses materiais sem preço) ao produto ANP. A API `/precos-asfalticos-sicro/` devolve uma linha por material SICRO, local e mês, com o preço convertido para a unidade do SICRO (R$/t = R$/kg × 1.000).
- Só 16 UFs têm preço por UF em algum mês; para as outras, o preço disponível é o da região.

## 21. Core de arquivos e um app por fonte

O core guarda só o arquivo recebido, de qualquer fonte: `core.File` (arquivo no storage, nome original, SHA-256 único, formato, tamanho, fonte). `core.files.store` grava e recusa conteúdo repetido, entre todas as fontes. O significado do arquivo fica no app da fonte, que aponta para o `File` pelo campo `upload`:

- `sicro.SourceFile` (metodologia, UF, data-base, sistema, tipo), com o catálogo do SICRO no mesmo app;
- `indices.IndexPublication` (PDFs de índices do DNIT);
- `anp.PricePublication` (planilhas de preços de asfaltos);
- no futuro, `sinapi` e outras fontes, do mesmo jeito.

Apagar o registro da fonte apaga o `File` (`core.files.delete_with`), para que o mesmo arquivo possa ser reenviado. O core não importa nenhum app de fonte, e uma fonte não importa outra (`tests/test_architecture.py`). A API continua com as mesmas URLs e campos: `source_file`, `original_name`, `sha256`, `file_format` e `uploaded_at` do arquivo de origem vêm do `File`.

## 22. Tela única de envio

Todo arquivo entra por **Arquivos › Enviar arquivos** (core). O core não conhece as fontes: cada app registra uma `core.uploads.Source` no `ready()` (o SICRO em `ingestion.sources`, os índices e a ANP nos seus `jobs`), com `receive` (grava no core, confere e põe na fila), `status` (situação do processamento de um `File`, mostrada na lista de Arquivos) e `reprocess`. O core abre os zips antes de entregar à fonte.

No SICRO, a UF e o mês vêm do conteúdo, e o envio é tudo ou nada: com qualquer problema, nenhum arquivo é gravado. As telas antigas (Enviar data-base, cadastro de um arquivo de origem, Enviar índices, Enviar planilhas ANP) saíram; as listas de publicações dos índices e da ANP saíram do índice do admin e continuam acessíveis pelos links da lista de Arquivos.

## 23. Quantidade em branco no analítico em PDF

Algumas linhas de insumo do analítico publicado vêm sem a coluna Quantidade, mas com o custo unitário e o custo total. Por padrão a linha é um erro e a composição é ignorada (`composição X ignorada: composição X, <seção> <insumo>: coluna 'quantidade' vazia`).

Com `ParseContext.derive_missing_quantity` (gravado em `IngestionRun.derive_missing_quantity`), o parser calcula a quantidade como custo total ÷ custo unitário da linha, com 5 casas, nas seções B a F; a seção A (equipamentos) nunca é calculada, porque a quantidade do equipamento se divide em horas produtivas e improdutivas que o custo da linha não separa. A conta só é aceita se a linha tiver exatamente dois números nas colunas de custo (o pdfplumber às vezes parte um número em palavras vizinhas, que são reunidas quando a distância é de até 1,5 pt), o custo unitário não for zero, a quantidade for positiva e quantidade × custo unitário reproduzir o custo total dentro do arredondamento de 4 casas. Deu certo: aviso `quantidade em branco, calculada pelo custo da linha: custo total T ÷ custo unitário U = Q`. Não deu: o erro mantém `coluna 'quantidade' vazia` e acrescenta `; tentativa de calcular pelo custo da linha falhou: <motivo>`, e a composição continua ignorada.

`ingestion.quantities` acha as candidatas no último processamento terminado (fora as de equipamento e as já tentadas), e a ação do admin de Arquivos de origem põe o analítico na fila com a opção ligada.

