# pricebook-engine

> **Versão em refatoração do [scraper](https://github.com/JoberthDavid/scraper).** Este repositório parte do mesmo código e histórico e serve para substituir o pandas na ingestão de planilhas por três apps novos (`structures`, `parsers` e `parsers_sicro`), conforme a proposta em [`docs/arquitetura-parser.md`](docs/arquitetura-parser.md). Enquanto a migração não terminar, o serviço em produção continua sendo o `scraper`. O comportamento deste repositório deve ser idêntico ao dele, e quem garante isso são os testes de referência (fase 0 do plano).

API Django REST que importa as planilhas do SICRO (arquivos analíticos e sintéticos) e expõe composições, insumos e valores monetários para os demais serviços. O processamento roda em tarefas Celery (Redis) e os arquivos ficam no S3.

## Estrutura

Cada app cuida de um domínio:

| App | Conteúdo |
|---|---|
| `core` | Models e migrations. Até a fase 7, também o caminho antigo de processamento (`core/usefuls`) |
| `api` | API REST de consulta: viewsets, serializers, filtros e rotas |
| `ingestion` | Entrada das planilhas: tarefa do Celery, admin do `SourceFile` e testes de referência |
| `structures` | Estruturas de dados do parser, em Python puro |
| `parsers` | Núcleo dos parsers: contrato, registro e leitores de planilha |
| `parsers_sicro` | Parsers e identificação das planilhas do SICRO: os quatro sintéticos e o analítico |
| `config` | Projeto Django: settings, URLs raiz, Celery, WSGI/ASGI e middleware |

As dependências entre os apps são verificadas por `tests/test_architecture.py`.

## Envio das planilhas

No admin, a lista de arquivos de origem tem o botão **Enviar data-base**. Nele, informe metodologia, UF e mês e selecione todos os relatórios da data-base de uma vez. O tipo de cada arquivo e o sistema (com ou sem desoneração) são lidos do conteúdo; Encargos Sociais e Origem de Preços podem ir junto e são ignorados. Se algum arquivo tiver problema (UF ou mês diferentes, repetido, não reconhecido), nada é gravado. Depois do envio, a data-base é processada em ordem: sintéticos primeiro, analítico por último.

A ação **Processar data-base** faz o mesmo para arquivos já enviados. A ação **Processar arquivo** processa um arquivo só; um analítico é recusado enquanto os quatro sintéticos da data-base não estiverem processados.

## Configuração

Crie um `.env` a partir do `.env.example`. As variáveis obrigatórias são `SECRET_KEY`, as quatro `AWS_*` e `REDIS_URL`.

## Execução

Para desenvolver, um comando sobe o worker do Celery e o servidor do Django juntos (Ctrl+C encerra os dois). Ele ativa o `.venv` e confere se o Redis do `REDIS_URL` está rodando:

```bash
./scripts/dev.sh
```

Ou, em dois terminais:

```bash
python manage.py runserver
celery -A config worker --loglevel=info
```

O worker não recarrega o código sozinho: depois de mudar parsers ou a ingestão, encerre e rode de novo.

Em produção (Railway), os processos estão no `Procfile`. O processo `web` aplica as migrations (`migrate`) antes de subir o servidor.

## Migrations

As migrations ficam versionadas em `core/migrations`. Ao alterar `core/models.py`, gere a migration e faça commit dela junto com a mudança:

```bash
python manage.py makemigrations core
```

O CI falha se algum modelo tiver mudança sem migration.

## Testes e lint

```bash
pip install -r requirements-dev.txt
ruff check .
pytest                 # testes unitários; não acessam S3 nem Redis
pytest -m integration  # só os testes que usam o bucket S3 real
```

Os testes dos apps `structures`, `parsers` e `parsers_sicro` e o teste de arquitetura (`tests/test_architecture.py`) são Python puro e rodam sem banco nem `.env`: `pytest structures/tests parsers/tests parsers_sicro/tests tests`. A suíte do `parsers` inclui a equivalência entre os leitores calamine e openpyxl nas planilhas reais.

Os testes de referência (`pytest -m reference`) processam planilhas reais do SICRO com o caminho de produção e comparam o banco resultante com um instantâneo gravado. São eles que garantem que a refatoração não muda o comportamento. Como gravar e conferir uma referência: [`ingestion/tests/reference_cases/README.md`](ingestion/tests/reference_cases/README.md).

Os testes unitários usam um banco SQLite de teste e não precisam das credenciais reais, mas as variáveis obrigatórias precisam existir (valores fictícios bastam).

O CI (`.github/workflows/ci.yml`) roda lint e testes unitários em Python 3.10 a cada push na `main` e em cada pull request. Os testes de integração rodam só sob demanda, pela aba Actions (Run workflow, marcando "Rodar também os testes de integração"). Para isso, cadastre no repositório as variáveis `AWS_STORAGE_BUCKET_NAME` e `AWS_S3_REGION_NAME` e os segredos `AWS_ACCESS_KEY_ID` e `AWS_SECRET_ACCESS_KEY`.
