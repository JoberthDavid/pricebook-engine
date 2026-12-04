# Scraper

API Django REST que importa as planilhas do SICRO (arquivos analíticos e sintéticos) e expõe composições, insumos e valores monetários para os demais serviços. O processamento roda em tarefas Celery (Redis) e os arquivos ficam no S3.

## Configuração

Crie um `.env` a partir do `.env.example`. As variáveis obrigatórias são `SECRET_KEY`, as quatro `AWS_*` e `REDIS_URL`.

## Execução

```bash
pip install -r requirements.txt
python manage.py runserver
celery -A scraper worker --loglevel=info   # em outro terminal
```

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

Os testes unitários usam um banco SQLite de teste e não precisam das credenciais reais, mas as variáveis obrigatórias precisam existir (valores fictícios bastam).

O CI (`.github/workflows/ci.yml`) roda lint e testes unitários em Python 3.12 e 3.10 a cada push na `main` e em cada pull request. Os testes de integração rodam só sob demanda, pela aba Actions (Run workflow, marcando "Rodar também os testes de integração"). Para isso, cadastre no repositório as variáveis `AWS_STORAGE_BUCKET_NAME` e `AWS_S3_REGION_NAME` e os segredos `AWS_ACCESS_KEY_ID` e `AWS_SECRET_ACCESS_KEY`.
