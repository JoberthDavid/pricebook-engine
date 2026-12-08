"""
Regra de dependência entre os apps (docs/arquitetura-parser.md, 3.2 e 8.3).

    core  ──▶  parsers  ──▶  structures
                 ▲
    parsers_<metodologia> ┘ (e também ──▶ structures)

Percorre os .py de `structures`, `parsers` e `parsers_*` com `ast` e
falha se encontrar:

- Django, exceto `django.apps` nos `apps.py`;
- `core`;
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


def _violation(package: str, path: Path, module: str) -> str | None:
    top = _top(module)
    if top == "django":
        if path.name == "apps.py" and (module == "django.apps" or module.startswith("django.apps.")):
            return None
        return "Django só pode ser importado em apps.py (django.apps)"
    if top == "core":
        return "não pode depender de core"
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
    module.write_text("from ..base import X\nfrom .helpers import y\nimport core.models\n")
    monkeypatch.setitem(globals(), "ROOT", tmp_path)
    assert _imports(module) == [
        (1, "parsers_demo.base"),
        (2, "parsers_demo.sub.helpers"),
        (3, "core.models"),
    ]
    assert _imports(package / "__init__.py") == [(1, "parsers_demo")]
