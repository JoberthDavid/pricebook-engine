"""
Testes de referência (fase 0 de docs/arquitetura-parser.md).

Para cada caso em ingestion/tests/reference_cases/, processa as planilhas com
o caminho de produção e compara o banco resultante com o instantâneo
gravado em expected.json.gz.

Variáveis de ambiente:

- PRICEBOOK_REFERENCE_FILES: pasta com as planilhas que não estão no
  repositório, organizada como <pasta>/<nome do caso>/<arquivo>.xlsx.
- PRICEBOOK_REFERENCE_UPDATE=1: em vez de comparar, grava (ou regrava) o
  expected.json.gz com o código atual. As referências existentes foram
  gravadas pelo caminho antigo (pandas), removido na fase 7; regravar só
  com uma diferença explicada e registrada.
- PRICEBOOK_REFERENCE_STRICT=1: planilha ou referência ausente faz o teste
  falhar em vez de ser ignorado.

O passo a passo está em ingestion/tests/reference_cases/README.md.
"""

from __future__ import annotations

import os

import pytest

from ingestion.reference import compare
from ingestion.reference.cases import CASES_DIR, FILES_ENV, discover_cases

UPDATE = os.environ.get("PRICEBOOK_REFERENCE_UPDATE") == "1"
STRICT = os.environ.get("PRICEBOOK_REFERENCE_STRICT") == "1"

CASES = discover_cases()


@pytest.mark.slow
@pytest.mark.reference
@pytest.mark.django_db
@pytest.mark.parametrize("case", CASES or [None], ids=[c.name for c in CASES] or ["sem-casos"])
def test_reference_case(case):
    if case is None:
        pytest.skip(
            f"Nenhum caso de referência em {CASES_DIR}. "
            "Veja ingestion/tests/reference_cases/README.md."
        )

    missing = case.missing_files()
    if missing:
        message = (
            f"{case.name}: planilhas não encontradas ({', '.join(missing)}). "
            f"Procurado em: {', '.join(str(d) for d in case.search_dirs())}. "
            f"Defina {FILES_ENV} se as planilhas estiverem fora do repositório."
        )
        if STRICT:
            pytest.fail(message)
        pytest.skip(message)

    if not UPDATE and not case.expected_path.exists():
        message = (
            f"{case.name}: {case.expected_path.name} ainda não foi gravado. Grave a "
            "referência com PRICEBOOK_REFERENCE_UPDATE=1 usando o código atual."
        )
        if STRICT:
            pytest.fail(message)
        pytest.skip(message)

    # Importados aqui para que a coleta dos testes não dependa do banco.
    from ingestion.reference.runner import run_case
    from ingestion.reference.snapshot import take_snapshot

    run_case(case)
    actual = take_snapshot()

    if UPDATE:
        compare.write(actual, case.expected_path)
        counts = ", ".join(
            f"{key}={len(value)}" for key, value in sorted(actual.items()) if isinstance(value, list)
        )
        pytest.skip(f"{case.name}: referência gravada em {case.expected_path} ({counts})")

    differences = compare.diff(compare.read(case.expected_path), actual)
    assert not differences, f"{case.name} difere da referência:\n" + "\n".join(differences)
