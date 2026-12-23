# pricebook-engine

> **Versão em refatoração do [scraper](https://github.com/JoberthDavid/scraper).** Este repositório parte do mesmo código e histórico e serve para substituir o pandas na ingestão de planilhas por três apps novos (`structures`, `parsers` e `parsers_sicro`), conforme a proposta em [`docs/arquitetura-parser.md`](docs/arquitetura-parser.md). Enquanto a migração não terminar, o serviço em produção continua sendo o `scraper`. O comportamento deste repositório deve ser idêntico ao dele, e quem garante isso são os testes de referência (fase 0 do plano).

API Django REST que importa as planilhas do SICRO (arquivos analíticos e sintéticos) e expõe composições, insumos e valores monetários para os demais serviços. O processamento roda num worker com fila no próprio banco de dados (sem Celery nem Redis) e os arquivos ficam no S3.

## Estrutura

Cada app cuida de um domínio:

| App | Conteúdo |
|---|---|
| `accounts` | Usuário do admin com login por e-mail (o mesmo modelo do manifold-api); a API continua com o JWT do manifold |
| `core` | Arquivos recebidos de todas as fontes (`core.File`: arquivo, nome original, SHA-256, formato, tamanho, fonte), a recusa de conteúdo repetido e as extensões de admin. Não depende de nenhum outro app |
| `sicro` | Catálogo do SICRO e a API de leitura dele (`/arquivos-base/`, `/itens/`, `/composicoes/`, `/valores-monetarios/`…): arquivos de origem (o que cada relatório é: metodologia, UF, data-base, sistema e tipo, apontando para o `core.File`), itens, descrições, valores, composições e insumos |
| `ingestion` | Entrada das planilhas: fila e histórico de processamento (models próprios), gravação, a recepção dos relatórios do SICRO na tela única de envio e testes de referência |
| `workers` | Execução em segundo plano, independente do negócio: registro de filas, backend trocável (hoje polling) e o comando `run_worker` |
| `validations` | Validação das composições: pedidos na fila (ação no admin, num SI), chamada ao composition-engine pelo manifold-api, comparação com o preço do SI e leitura em `/validacoes-composicoes/` |
| `indices` | Índices de reajustamento do DNIT: séries, grafias, valores mensais e revisões; fila no worker e leitura em `/indices-reajustamento/` |
| `anp` | Preços de distribuição de produtos asfálticos da ANP (R$/kg, por UF e por região): produtos, grafias, preços, revisões e a correspondência com os materiais asfálticos do SICRO; fila no worker e leitura em `/precos-asfalticos/` e `/precos-asfalticos-sicro/` |
| `ner` | Estações pluviométricas da DNIT 182/2018-PRO (NERE e índice de dias de chuva), usadas pelo budget-engine no cálculo do NER; leitura em `/estacoes-pluviometricas/` |
| `structures` | Estruturas de dados do parser, em Python puro |
| `parsers` | Núcleo dos parsers: contrato, registro e leitores de planilha |
| `parsers_sicro` | Parsers e identificação das planilhas do SICRO: os quatro sintéticos e o analítico |
| `parsers_indices` | Leitor dos PDFs de índices de reajustamento do DNIT (1994 em diante) |
| `parsers_anp` | Leitor das planilhas de preços de produtos asfálticos da ANP (por UF e por região) |
| `config` | Projeto Django: settings, URLs raiz, WSGI/ASGI e middleware |

As dependências entre os apps são verificadas por `tests/test_architecture.py`.

## Envio das planilhas

Todo arquivo é enviado pela mesma tela: no admin, **Arquivos › Enviar arquivos**. Escolha a fonte (SICRO, índices DNIT ou preços ANP) e selecione os arquivos, soltos ou num zip. A lista de **Arquivos** mostra a situação do processamento de cada um (com link para o detalhe) e tem a ação **Reprocessar**.

No SICRO, a UF, o mês, o tipo e o sistema (com ou sem desoneração) de cada relatório são lidos do conteúdo, e um mesmo envio pode ter mais de uma data-base. Encargos Sociais e Origem de Preços podem ir junto e são ignorados. O analítico é a estrutura das composições, igual em todas as UFs e nos dois sistemas: o banco guarda um por mês, e o analítico de uma segunda UF (ou do outro sistema) é ignorado com aviso. Os sintéticos são preços e entram por UF e sistema. Se algum arquivo tiver problema (não reconhecido, repetido, já enviado), nada é gravado. Depois do envio, os arquivos entram na fila de processamento, e o worker processa cada data-base em ordem: sintéticos primeiro, analítico por último.

A ação **Processar data-base** coloca na fila os arquivos pendentes de uma data-base já enviada. A ação **Processar arquivo** coloca na fila só os arquivos selecionados; um analítico é recusado enquanto os quatro sintéticos da data-base não estiverem processados.

## Fila de processamento

Não há Celery nem Redis. A fila é a tabela **Processamentos** (`IngestionRun`): cada pedido de processamento é uma linha "Na fila", que o worker passa para "Em andamento" e depois para o resultado (gravado, gravado com composições ignoradas, recusado ou falha). A mesma linha fica como histórico, com os problemas encontrados em **Problemas de processamento**.

O worker é um comando do Django, do app `workers`:

```bash
python manage.py run_worker          # fica rodando e consulta a fila a cada 5 s
python manage.py run_worker --once   # processa o que estiver na fila e sai
```

O app `workers` separa o transporte do negócio: o `ingestion` guarda a fila (no banco) e registra no `workers` a função que a processa; o `workers` só decide quando chamá-la. O backend fica em `WORKERS_BACKEND` nos settings. Para voltar a usar Celery (com Redis ou RabbitMQ), basta um backend novo em `workers/backends/` e trocar o processo `worker` do `Procfile`; o `ingestion` não muda.

Ele processa um arquivo de cada vez e nunca dois da mesma data-base ao mesmo tempo. Ctrl+C (ou o SIGTERM de um deploy) termina o arquivo atual antes de sair. Um item que fique "Em andamento" por mais de duas horas (worker morto no meio) é marcado como falha e libera a data-base. Um item ainda "Na fila" pode ser cancelado pela ação **Cancelar** em Processamentos. A tela **Filas de processamento** (app `workers`, no admin) mostra se há worker rodando e, para cada fila, o que está em andamento, os próximos e os últimos que terminaram; ela se atualiza sozinha. Detalhes: `ingestion/jobs.py`, `workers/__init__.py` e a seção 15 de [`docs/arquitetura-parser.md`](docs/arquitetura-parser.md).

### Composições ignoradas por quantidade em branco

O analítico em PDF traz algumas linhas de insumo sem quantidade, só com os custos, e a leitura normal ignora a composição inteira. A ação **Recalcular composições ignoradas por quantidade em branco** (Arquivos de origem, só para o analítico em PDF) procura essas composições no último processamento e, se houver alguma, põe o arquivo de novo na fila. Nessa passada, a quantidade em branco vira **custo total ÷ custo unitário da linha**, exceto em equipamentos (que continuam ignorados). Cada quantidade calculada fica como aviso, com a conta; quando a conta não sai (custo unitário zero, custos ausentes ou um resultado que não reproduz o custo total), a composição continua ignorada e o problema registra a tentativa e o motivo. Os processamentos feitos assim aparecem com o filtro *Quantidade em branco pelo custo da linha*.

## Configuração

Crie um `.env` a partir do `.env.example`. As variáveis obrigatórias são `SECRET_KEY` e as quatro `AWS_*`. Sem `DATABASE_URL`, o banco é o `db.sqlite3` na raiz do projeto.

## Execução

Para desenvolver, um comando aplica as migrations e sobe o worker da fila e o servidor do Django juntos (Ctrl+C encerra os dois). Ele ativa o `.venv` sozinho:

```bash
./scripts/dev.sh
```

Ou, em dois terminais:

```bash
python manage.py runserver
python manage.py run_worker
```

O worker não recarrega o código sozinho: depois de mudar parsers ou a ingestão, encerre e rode de novo.

Em produção (Railway) são dois serviços do mesmo repositório, com o mesmo banco e as mesmas variáveis:

- **web**: `railway.json`. O build roda o `collectstatic`, o pré-deploy aplica as migrations e o servidor é o gunicorn. O Railway só põe o deploy no ar depois que `GET /health/` responde 200 (sem token, consulta o banco).
- **worker**: `railway.worker.json` (em Settings › Config-as-code do serviço, aponte para `/railway.worker.json`). Roda `python manage.py run_worker`. Num deploy novo, o worker recebe SIGTERM e termina o arquivo atual antes de sair; o `drainingSeconds` (15 min) é o prazo que o Railway espera antes de matá-lo (o analítico em PDF inteiro leva uns 6 min).

O `Procfile` faz o mesmo para plataformas que o usam. O passo a passo da estrutura toda (os cinco serviços, as variáveis e a ordem) está em `docs/deploy.md` do manifold-api.

## Migrations

Cada app com models tem as suas migrations versionadas (`core/migrations`, `sicro/migrations`, `ingestion/migrations`, `validations/migrations`, `workers/migrations`, `indices/migrations`, `anp/migrations`, `ner/migrations`). Ao alterar um `models.py`, gere a migration e faça commit dela junto com a mudança:

```bash
python manage.py makemigrations
```

O CI falha se algum modelo tiver mudança sem migration.

## Testes e lint

```bash
pip install -r requirements-dev.txt
ruff check .
pytest                 # testes unitários; não acessam o S3
pytest -m integration  # só os testes que usam o bucket S3 real
pytest -m "not slow and not integration"  # sem os que leem os arquivos reais (~40 s)
```

Os testes dos apps `structures`, `parsers` e `parsers_sicro` e o teste de arquitetura (`tests/test_architecture.py`) são Python puro e rodam sem banco nem `.env`: `pytest structures/tests parsers/tests parsers_sicro/tests tests`. A suíte do `parsers` inclui a equivalência entre os leitores calamine e openpyxl nas planilhas reais.

Os testes de referência (`pytest -m reference`) processam planilhas reais do SICRO com o caminho de produção e comparam o banco resultante com um instantâneo gravado. São eles que garantem que a refatoração não muda o comportamento. Como gravar e conferir uma referência: [`ingestion/tests/reference_cases/README.md`](ingestion/tests/reference_cases/README.md).

Os testes unitários usam um banco SQLite de teste e não precisam das credenciais reais, mas as variáveis obrigatórias precisam existir (valores fictícios bastam).

O CI (`.github/workflows/ci.yml`) roda lint e testes unitários em Python 3.12, com os testes lentos (marcados com `slow`, que leem os arquivos reais) num job em paralelo, a cada push na `main` e em cada pull request. Os testes de integração rodam só sob demanda, pela aba Actions (Run workflow, marcando "Rodar também os testes de integração"). Para isso, cadastre no repositório as variáveis `AWS_STORAGE_BUCKET_NAME` e `AWS_S3_REGION_NAME` e os segredos `AWS_ACCESS_KEY_ID` e `AWS_SECRET_ACCESS_KEY`.

## Validação das composições

A validação é pedida no admin, de três jeitos: o botão **Validar data-base** (no topo das listas de arquivos de origem, de composições e de pedidos de validação), para todas as composições do mês em todas as UFs e sistemas ou nos escolhidos; a ação **Validar estas composições**, na lista de composições, só para as selecionadas; ou a ação **Validar composições (composition-engine)** em SIs selecionados. O pedido entra na fila (**Pedidos de validação**) e o worker (`run_worker`) calcula cada composição do analítico do mês no composition-engine, pelo manifold-api, e compara com o preço do SI. Diferença de até `VALIDATION_TOLERANCE` (padrão R$ 0,02) conta como validada.

Para funcionar, no `.env`: `MANIFOLD_API_BASE_URL` e `MANIFOLD_SERVICE_TOKEN` (a credencial do Service `pricebook-engine` no manifold-api). O cadastro no manifold-api é feito pelo `scripts/configurar_ambiente_local.py` do manifold-api (ver `docs/manifold/README.md`). Em desenvolvimento, o pricebook-engine roda na porta 8003 (`./scripts/dev.sh`), a que o manifold-api usa para os dados do composition-engine.

## Massa por unidade dos materiais

`GET /massas-unitarias/?code__in=M0028,M0191&data_base=2023-07-01`
devolve a massa (t) por unidade de cada material, tirada dos analíticos
carregados: na mesma composição, a massa do material na seção "Momento de
transporte" ÷ a quantidade dele na seção de materiais (areia e brita: 1,5
t/m³). É calculada na leitura, sem tabela própria, e acompanha a data-base.

- As quantidades do analítico têm 5 casas. Só votam as composições em que o
  arredondamento muda a razão em no máximo 0,5% (`precise` de
  `compositions`); o valor é o mais frequente do maior grupo de votos a até
  1% entre si. `consistent` exige esse grupo com 80% dos votos (`agreeing`).
  Sem composição precisa (massas minúsculas, como isopor em peças), vem a
  estimativa soma das massas / soma das quantidades, não consistente.
- Há um analítico por data-base, válido para todas as UFs. A busca é por
  material: o que não estiver no analítico da data-base pedida vem do mais
  recente que o tenha, com `data_base` e `substituted` em cada resultado.
  Materiais nunca transportados não vêm.
- Uso: sugerir a conversão de unidades das cotações (eng-app) e, depois, o
  momento de transporte (caso de uso 10). Scope `sicro:read`.

## O que entra no pricebook

Dados de referência: publicados por fonte oficial (DNIT, ANP), datados ou
versionados, carregados de arquivos com a origem registrada, iguais para
todos os orçamentos e só lidos pelos outros serviços (pelo manifold). Dados
do usuário ou do projeto (cotações, fornecedores, escolhas do orçamento) e
regras de cálculo do orçamento ficam no budget-engine e no
composition-engine.

## Índices de reajustamento

Os PDFs do DNIT são enviados em **Arquivos › Enviar arquivos** (fonte: índices de reajustamento), soltos ou num zip. Cada PDF entra na fila e o worker (`run_worker`) grava os valores mensais em cada série (33 séries cadastradas pela migration, de 1994 a 2026). Um mês já gravado com outro valor é atualizado e a mudança fica em **Revisões de valores**. Um PDF com nome de série desconhecido é recusado e a mensagem lista os nomes: cadastre a grafia na série e use a ação **Reprocessar** em Arquivos.

Leitura:

- `GET /indices-reajustamento/`: séries (filtros `name`, `base_date`, `active`);
- `GET /indices-reajustamento-valores/`: valores (filtros `index`, `name`, `base_date`, `month`, `month__in`, `month_after`, `month_before`; meses como `2025-03-01`);
- `GET /indices-reajustamento-revisoes/`: valores que um PDF posterior mudou;
- `GET /indices-reajustamento-publicacoes/`: os PDFs recebidos, com o arquivo, a situação, os meses, as contagens, o resumo e os problemas (filtro `status`).

## Preços ANP de produtos asfálticos

As planilhas da ANP (por UF e por região) são enviadas em **Arquivos › Enviar arquivos** (fonte: preços ANP), soltas ou num zip. O worker grava os preços em R$/kg (sem ICMS, PIS/Pasep e Cofins, à vista e sem frete). "-" e "***" são meses sem preço, não zero. Um preço que muda numa planilha posterior é atualizado e fica em **Revisões de preços**.

A correspondência com o SICRO fica em **Materiais SICRO ↔ produtos ANP** (editável; 14 materiais cadastrados pela migration).

Leitura:

- `GET /precos-asfalticos/`: preços da ANP (filtros `product`, `name`, `scope` = `UF` ou `RG`, `locality` = sigla da UF ou `N`, `NE`, `CO`, `SE`, `S`, `BR`, `month`, `month_after`, `month_before`);
- `GET /precos-asfalticos-sicro/`: os mesmos preços com o código e a descrição do SICRO, na unidade do SICRO (R$/t) (filtros `sicro_code`, `scope`, `locality` e os de mês);
- `GET /precos-asfalticos-produtos/`: os produtos, as grafias e os materiais SICRO;
- `GET /precos-asfalticos-sicro-materiais/`: a correspondência material SICRO ↔ produto ANP (filtros `sicro_code`, `product`);
- `GET /precos-asfalticos-revisoes/`: preços que uma planilha posterior mudou;
- `GET /precos-asfalticos-publicacoes/`: as planilhas recebidas (filtros `status`, `scope`).
- `GET /aliquotas-icms-interestaduais/`: o grafo do ICMS, uma aresta por par de UFs (27 × 27): `origin_uf`, `destination_uf`, `internal` (origem = destino), `rate` (%) e `notes` (filtros `origin_uf`, `destination_uf`);
- `GET /aliquotas-icms/`: a alíquota interna de cada UF (a diagonal do grafo; filtro `uf`).

**ICMS (grafo origem → destino).** Os vértices são as UFs; a aresta origem → destino tem a alíquota da operação: na diagonal, a interna da UF; fora dela, a interestadual — 7% do Sul e do Sudeste (exceto o Espírito Santo) para o Norte, o Nordeste, o Centro-Oeste e o Espírito Santo, e 12% nas demais. A migration `anp/0006` grava essa tabela de referência (`anp/icms_reference.py`); no admin, **Alíquotas de ICMS** edita na lista (filtros por origem e destino) ou em **Ver matriz**, com a origem nas linhas e o destino nas colunas. O budget-engine usa a aresta da UF da refinaria ou distribuidora para a UF da obra.

A página inicial da API (`/`) lista as rotas de todos os apps.


## Estações pluviométricas do NER

As 82 estações da DNIT 182/2018-PRO (`ner/data/ner_stations_dnit_182_2018.csv`) são cadastradas pela migration. O budget-engine as lê pelo manifold (operação `listar-estacoes-pluviometricas`) para calcular o NER (número de roçadas por ano) de um trecho.

- `GET /estacoes-pluviometricas/`: todas as estações, sem paginação (filtros `code`, `code__in`, `state`, `municipality`, `search`).

Para atualizar o cadastro com outro CSV (mesmas colunas): `python manage.py import_ner_stations caminho.csv` (`--any-count` aceita um número de estações diferente de 82; `--dry-run` só valida).
## Acesso à API

A API exige login, como no budget-engine: um JWT EdDSA emitido pelo manifold-api, no cabeçalho `Authorization: Bearer <token>`. O pricebook-engine confere a assinatura pelas chaves públicas do manifold-api (JWKS), o issuer, a audience (`pricebook-engine`), a validade e o subject (`user:<id>` ou `service:<id>`). Cada rota exige o scope de leitura do seu app:

| Scope | Rotas |
|---|---|
| `sicro:read` | `/arquivos-base/`, `/itens/`, `/composicoes/`, `/valores-monetarios/`, `/massas-unitarias/`, `/compositions/...` e as demais do catálogo |
| `validations:read` | `/validacoes-composicoes/` |
| `indices:read` | `/indices-reajustamento*/` |
| `anp:read` | `/precos-asfalticos*/` |
| `ner:read` | `/estacoes-pluviometricas/` |

Sem token: 401. Token sem o scope da rota: 403. JWKS fora do ar ou não configurado: 503. A página inicial (`/`) aceita qualquer token válido. O admin continua com o login do Django.

No `.env`: `MANIFOLD_JWKS_URL` (por exemplo `http://127.0.0.1:8000/.well-known/jwks.json`), `MANIFOLD_JWT_ISSUER` (padrão `manifold-api`) e `MANIFOLD_JWT_AUDIENCE` (padrão `pricebook-engine`). No manifold-api, a integração `pricebook-engine` (que lê este serviço) emite o JWT com audience `pricebook-engine` e scope `sicro:read`; o `scripts/configurar_ambiente_local.py` do manifold-api deixa tudo configurado.
