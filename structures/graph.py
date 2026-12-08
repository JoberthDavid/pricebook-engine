"""
Grafo de composições: referências, ciclos e ordem topológica.

As composições formam um grafo direcionado. A composição A depende de B
quando um insumo de A tem o código de B, seja ele uma atividade
auxiliar (AX) ou um transporte (TF, LN, RP, PV, FO), cujo código é o de
uma composição de transporte. Só contam como arestas os códigos que são
composições do próprio grafo. Os demais (materiais, equipamentos, mão
de obra) são folhas e só entram na verificação de referências.

Tudo é O(V + E). Um analítico estadual tem da ordem de milhares de
composições.

Composições repetidas: vale a última, como no código atual, que monta
um dicionário por código. `duplicates()` informa quais se repetiram.
"""

from __future__ import annotations

import heapq
from collections.abc import Iterable

from structures.records import CompositionRecord
from structures.result import ParseIssue

_WHITE, _GRAY, _BLACK = 0, 1, 2


class CycleError(ValueError):
    def __init__(self, cycles: list[list[str]]):
        self.cycles = cycles
        shown = "; ".join(" → ".join(cycle) for cycle in cycles[:5])
        super().__init__(f"o grafo de composições tem ciclos: {shown}")


class CompositionGraph:
    def __init__(self, compositions: Iterable[CompositionRecord]):
        self._compositions: dict[str, CompositionRecord] = {}
        self._duplicates: dict[str, int] = {}
        for composition in compositions:
            if composition.code in self._compositions:
                self._duplicates[composition.code] = self._duplicates.get(composition.code, 1) + 1
            self._compositions[composition.code] = composition

        self._dependencies: dict[str, tuple[str, ...]] = {}
        for code, composition in self._compositions.items():
            referenced = (i.code for i in composition.inputs)
            self._dependencies[code] = tuple(
                dict.fromkeys(ref for ref in referenced if ref in self._compositions)
            )

    # ------------------------------------------------------------------
    # Consulta
    # ------------------------------------------------------------------

    def __len__(self) -> int:
        return len(self._compositions)

    def __contains__(self, code: object) -> bool:
        return code in self._compositions

    @property
    def codes(self) -> frozenset[str]:
        return frozenset(self._compositions)

    def composition(self, code: str) -> CompositionRecord:
        return self._compositions[code]

    def dependencies(self, code: str) -> tuple[str, ...]:
        """Composições usadas diretamente por `code`, na ordem do arquivo."""
        return self._dependencies[code]

    def duplicates(self) -> dict[str, int]:
        """Código → quantas vezes apareceu, para os que se repetiram."""
        return dict(self._duplicates)

    # ------------------------------------------------------------------
    # Referências
    # ------------------------------------------------------------------

    def missing_references(self, known_codes: Iterable[str]) -> list[ParseIssue]:
        """
        Um erro para cada insumo que cita um código inexistente.

        `known_codes` são os códigos já gravados para a mesma data-base;
        quem monta é a ingestão. As composições do próprio grafo também
        contam como conhecidas. Nos transportes, o item transportado
        (`proprietary_code`) também precisa existir.
        """
        known = set(known_codes) | set(self._compositions)
        issues: list[ParseIssue] = []
        for code, composition in self._compositions.items():
            for record in composition.inputs:
                for field, ref in (("código", record.code), ("item transportado", record.proprietary_code)):
                    if ref is not None and ref not in known:
                        issues.append(
                            ParseIssue.error(
                                f"composição {code}: {field} {ref} ({record.kind}) não existe "
                                "no arquivo nem na data-base",
                                origin=record.origin or composition.origin,
                            )
                        )
        return issues

    # ------------------------------------------------------------------
    # Ciclos
    # ------------------------------------------------------------------

    def find_cycles(self) -> list[list[str]]:
        """
        Ciclos encontrados por DFS (branco/cinza/preto), cada um como a
        lista de códigos que fecha no primeiro: ["A", "B", "A"]. Iterativo,
        para não depender do limite de recursão. Determinístico: percorre
        os códigos em ordem alfabética.
        """
        color = dict.fromkeys(self._compositions, _WHITE)
        cycles: list[list[str]] = []
        seen: set[tuple[str, ...]] = set()

        for start in sorted(self._compositions):
            if color[start] != _WHITE:
                continue
            path: list[str] = [start]
            position = {start: 0}
            stack = [(start, iter(self._dependencies[start]))]
            color[start] = _GRAY

            while stack:
                node, children = stack[-1]
                child = next(children, None)
                if child is None:
                    stack.pop()
                    path.pop()
                    del position[node]
                    color[node] = _BLACK
                    continue
                if color[child] == _WHITE:
                    color[child] = _GRAY
                    position[child] = len(path)
                    path.append(child)
                    stack.append((child, iter(self._dependencies[child])))
                elif color[child] == _GRAY:
                    cycle = path[position[child]:]
                    key = _canonical_cycle(cycle)
                    if key not in seen:
                        seen.add(key)
                        cycles.append(cycle + [child])
        return cycles

    # ------------------------------------------------------------------
    # Ordem topológica
    # ------------------------------------------------------------------

    def topological_order(self) -> list[str]:
        """
        Algoritmo de Kahn com as dependências primeiro (folhas antes de
        quem as usa). Entre as prontas, a menor em ordem alfabética, para
        o resultado não depender da ordem do arquivo. Levanta
        `CycleError` se houver ciclo.
        """
        pending = {code: len(deps) for code, deps in self._dependencies.items()}
        dependents: dict[str, list[str]] = {code: [] for code in self._compositions}
        for code, deps in self._dependencies.items():
            for dep in deps:
                dependents[dep].append(code)

        ready = [code for code, count in pending.items() if count == 0]
        heapq.heapify(ready)
        order: list[str] = []
        while ready:
            code = heapq.heappop(ready)
            order.append(code)
            for dependent in dependents[code]:
                pending[dependent] -= 1
                if pending[dependent] == 0:
                    heapq.heappush(ready, dependent)

        if len(order) < len(self._compositions):
            raise CycleError(self.find_cycles())
        return order


def _canonical_cycle(cycle: list[str]) -> tuple[str, ...]:
    """O mesmo ciclo começando em pontos diferentes vira uma chave só."""
    start = cycle.index(min(cycle))
    return tuple(cycle[start:] + cycle[:start])


def validate(compositions: Iterable[CompositionRecord], known_codes: Iterable[str]) -> list[ParseIssue]:
    """Referências ausentes e ciclos, como erros. Lista vazia: grafo válido."""
    graph = CompositionGraph(compositions)
    issues = graph.missing_references(known_codes)
    for cycle in graph.find_cycles():
        issues.append(
            ParseIssue.error(
                "ciclo entre composições: " + " → ".join(cycle),
                origin=graph.composition(cycle[0]).origin,
            )
        )
    return issues
