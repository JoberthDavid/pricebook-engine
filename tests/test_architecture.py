"""
Regra de dependência entre os apps (docs/arquitetura-parser.md, 3.2 e 8.3).

    api ───────▶ core ◀─────── ingestion ──▶ parsers ──▶ structures
                                                ▲
                          parsers_<metodologia> ┘ (e também ──▶ structures)

Parte 1, parsers e estruturas (Python puro).

Percorre os .py de `structures`, `parsers` e `parsers_*` com `ast` e
falha se encontrar:

- Django, exceto `django.apps` nos `apps.py`;
- `core`, `api` ou `ingestion`;
- pandas ou numpy (objetivo 6: o parser novo não usa nenhum dos dois);
- em `structures`, qualquer app de parser;
- em `parsers`, algum app de metodologia (`parsers_*`).

Imports relativos são resolvidos antes da checagem.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _packages() -> list[str]:
    names = ["structures", "parsers"] + sorted(p.name for p in ROOT.glob("parsers_*") if p.is_dir())
    return [name for name in names if (ROOT / name / "__init__.py").exists()]


def _python_files(package: str) -> list[Path]:
    return sorted(p for p in (ROOT / package).rglob("*.py") if "__pycache__" not in p.parts)


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imports(path: Path) -> list[tuple[int, str]]:
    """(linha, módulo absoluto) de cada import do arquivo."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    module = _module_name(path)
    is_package = path.name == "__init__.py"
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = module.split(".")
                if not is_package:
                    base = base[:-1]
                base = base[: len(base) - (node.level - 1)]
                target = ".".join(base + ([node.module] if node.module else []))
            else:
                target = node.module or ""
            found.append((node.lineno, target))
    return found


def _top(module: str) -> str:
    return module.split(".")[0]


DJANGO_APPS = {"accounts", "core", "security", "sicro", "ingestion", "workers", "validations", "indices", "anp"}


def _violation(package: str, path: Path, module: str) -> str | None:
    top = _top(module)
    if top == "django":
        if path.name == "apps.py" and (module == "django.apps" or module.startswith("django.apps.")):
            return None
        return "Django só pode ser importado em apps.py (django.apps)"
    if top in DJANGO_APPS:
        return f"não pode depender de {top}"
    if top in {"pandas", "numpy"}:
        return f"não pode usar {top}"
    if package == "structures" and (top == "parsers" or top.startswith("parsers_")):
        return "structures não pode depender dos parsers"
    if package == "parsers" and top.startswith("parsers_"):
        return "o núcleo parsers não pode depender de uma metodologia"
    return None


PACKAGES = _packages()


@pytest.mark.parametrize("package", PACKAGES)
def test_dependency_rule(package):
    problems = []
    for path in _python_files(package):
        for line, module in _imports(path):
            reason = _violation(package, path, module)
            if reason:
                problems.append(f"{path.relative_to(ROOT)}:{line}: import {module}: {reason}")
    assert not problems, "\n".join(problems)


def test_structures_exists():
    assert "structures" in PACKAGES


# ----------------------------------------------------------------------
# O próprio verificador
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "package, file_name, module, allowed",
    [
        ("structures", "apps.py", "django.apps", True),
        ("structures", "graph.py", "django.apps", False),
        ("structures", "apps.py", "django.db", False),
        ("parsers", "base.py", "django.core.exceptions", False),
        ("structures", "graph.py", "core.models", False),
        ("parsers_sicro", "rules.py", "pandas", False),
        ("parsers", "readers.py", "numpy.typing", False),
        ("structures", "graph.py", "parsers.registry", False),
        ("structures", "graph.py", "parsers_sicro.rules", False),
        ("parsers", "registry.py", "parsers_sicro", False),
        ("parsers_sicro", "apps.py", "parsers.registry", True),
        ("parsers_sicro", "rules.py", "structures.records", True),
        ("parsers", "readers.py", "openpyxl", True),
        ("structures", "money.py", "decimal", True),
    ],
)
def test_violation_rules(package, file_name, module, allowed):
    path = ROOT / package / file_name
    assert (_violation(package, path, module) is None) is allowed


def test_relative_imports_are_resolved(tmp_path, monkeypatch):
    package = tmp_path / "parsers_demo"
    (package / "sub").mkdir(parents=True)
    (package / "__init__.py").write_text("from . import sub\n")
    (package / "sub" / "__init__.py").write_text("")
    module = package / "sub" / "rules.py"
    module.write_text("from ..base import X\nfrom .helpers import y\nimport sicro.models\n")
    monkeypatch.setitem(globals(), "ROOT", tmp_path)
    assert _imports(module) == [
        (1, "parsers_demo.base"),
        (2, "parsers_demo.sub.helpers"),
        (3, "sicro.models"),
    ]
    assert _imports(package / "__init__.py") == [(1, "parsers_demo")]


# ----------------------------------------------------------------------
# Parte 2: apps de domínio do Django (código de produção, sem os testes)
# ----------------------------------------------------------------------
#
# - core (models): não depende da API, da ingestão nem dos parsers.
# - api (consulta): só lê os models; não depende da ingestão nem dos parsers.
# - ingestion (entrada das planilhas): usa o núcleo `parsers` e os
#   models, mas não um app de metodologia diretamente (eles se registram
#   no registro de parsers). Do app `workers`, só a API pública
#   (`import workers`), nunca um backend (`workers.backends.*`).
# - workers (execução em segundo plano): não conhece o negócio; não
#   depende de nenhum app do projeto. Os apps se registram nele.
# - validations (validação das composições pelo composition-engine):
#   depende do catálogo (core) e da API pública do workers; nenhum outro
#   app depende dele.
#
# O core é o catálogo do scraper: não depende de nenhum outro app. Quem
# mostra informação própria nas telas dele usa core.admin_extensions.

DOMAIN_RULES: dict[str, set[str]] = {
    # core: os arquivos recebidos, de todas as fontes. Não depende de ninguém.
    "core": {"sicro", "ingestion", "parsers", "workers", "validations", "indices", "anp"},
    # Uma fonte não depende de outra (sicro, indices, anp; no futuro, sinapi).
    "sicro": {"ingestion", "parsers", "workers", "validations", "indices", "anp"},
    "indices": {"sicro", "ingestion", "parsers", "validations", "anp"},
    "anp": {"sicro", "ingestion", "parsers", "validations", "indices"},
    "ingestion": {"validations", "indices", "anp"},
    "workers": {"core", "sicro", "ingestion", "parsers", "structures", "validations", "indices", "anp"},
    "validations": {"ingestion", "parsers", "indices", "anp"},
    # security: autenticação da API (JWT do manifold-api); os apps usam, ele não usa ninguém.
    "security": {"accounts", "core", "sicro", "ingestion", "parsers", "workers", "validations", "indices", "anp"},
    # accounts: usuários e login integrado pelo Manifold; usa só o security.
    "accounts": {"core", "sicro", "ingestion", "parsers", "workers", "validations", "indices", "anp"},
}

# Os parsers_* que um app de domínio pode importar diretamente: índices
# e preços ANP não passam pelo registro de parsers do ingestion (não são
# arquivos de metodologia), então cada app usa o seu leitor.
ALLOWED_PARSERS = {"indices": {"parsers_indices"}, "anp": {"parsers_anp"}}

# Módulos internos de um app que os outros não podem importar.
PRIVATE_MODULES = ("workers.backends", "workers.registry")


def _domain_violation(package: str, module: str) -> str | None:
    top = _top(module)
    allowed = ALLOWED_PARSERS.get(package, set())
    if top in DOMAIN_RULES[package] or (top.startswith("parsers_") and top not in allowed):
        return f"{package} não pode depender de {top}"
    for private in PRIVATE_MODULES:
        if top != package and (module == private or module.startswith(private + ".")):
            return f"{package} só pode usar a API pública de {top} (import {top}), não {private}"
    return None


def _production_files(package: str) -> list[Path]:
    return [
        p
        for p in _python_files(package)
        if "tests" not in p.relative_to(ROOT / package).parts
        and "migrations" not in p.relative_to(ROOT / package).parts
    ]


@pytest.mark.parametrize("package", sorted(DOMAIN_RULES))
def test_domain_dependency_rule(package):
    assert (ROOT / package / "__init__.py").exists()
    problems = []
    for path in _production_files(package):
        for line, module in _imports(path):
            reason = _domain_violation(package, module)
            if reason:
                problems.append(f"{path.relative_to(ROOT)}:{line}: import {module}: {reason}")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize(
    "package, module, allowed",
    [
        ("core", "structures.choices", True),
        ("core", "sicro.models", False),
        ("core", "ingestion.jobs", False),
        ("core", "parsers.registry", False),
        ("core", "parsers_sicro.analytic", False),
        ("core", "workers", False),
        ("core", "indices.models", False),
        ("core", "anp.models", False),
        ("core", "validations.models", False),
        ("sicro", "core.models", True),
        ("sicro", "structures.choices", True),
        ("sicro", "ingestion.models", False),
        ("sicro", "anp.models", False),
        ("sicro", "parsers_sicro.rules", False),
        ("sicro", "validations.models", False),
        ("indices", "sicro.api.serializers", False),
        ("sicro", "security.permissions", True),
        ("security", "sicro.models", False),
        ("accounts", "security.authentication", True),
        ("accounts", "core.models", False),
        ("security", "accounts.models", False),
        ("ingestion", "core.files", True),
        ("ingestion", "sicro.models", True),
        ("ingestion", "parsers.registry", True),
        ("ingestion", "structures.records", True),
        ("ingestion", "parsers_sicro.rules", False),
        ("ingestion", "parsers_indices", False),
        ("ingestion", "validations.models", False),
        ("ingestion", "workers", True),
        ("ingestion", "workers.backends.polling", False),
        ("ingestion", "workers.registry", False),
        ("workers", "workers.backends.polling", True),
        ("workers", "ingestion.jobs", False),
        ("workers", "core.models", False),
        ("indices", "core.files", True),
        ("indices", "parsers_indices.reader", True),
        ("indices", "parsers_sicro.rules", False),
        ("indices", "parsers_anp", False),
        ("indices", "sicro.models", False),
        ("indices", "workers", True),
        ("anp", "core.files", True),
        ("anp", "parsers_anp.reader", True),
        ("anp", "parsers_indices", False),
        ("anp", "sicro.models", False),
        ("anp", "indices.models", False),
        ("validations", "sicro.models", True),
        ("validations", "core.models", True),
        ("validations", "ingestion.models", False),
        ("validations", "workers", True),
        ("validations", "workers.backends.polling", False),
    ],
)
def test_domain_rules(package, module, allowed):
    assert (_domain_violation(package, module) is None) is allowed

