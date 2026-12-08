from decimal import Decimal

import pytest

from structures.graph import CompositionGraph, CycleError, validate
from structures.records import CompositionRecord, InputRecord, SourceRef

ONE = Decimal(1)


def inp(kind, code, *, proprietary=None, row=None):
    origin = SourceRef("AN", row) if row else None
    return InputRecord(kind, code, ONE, "un", proprietary_code=proprietary, origin=origin)


def comp(code, *inputs, row=1):
    return CompositionRecord(
        code=code,
        description=f"Composição {code}",
        unit="un",
        production=ONE,
        fic=Decimal(0),
        group=code[:2],
        inputs=tuple(inputs),
        origin=SourceRef("AN", row),
    )


# A usa a auxiliar B e o transporte T (que leva o material M0001);
# B usa C; C só usa insumos simples.
A = comp("1000001", inp("AX", "1000002"), inp("TF", "5900001", proprietary="M0001"), inp("MA", "M0001"))
B = comp("1000002", inp("AX", "1000003"), inp("EQ", "E9001"))
C = comp("1000003", inp("MO", "P9801"))
T = comp("5900001", inp("EQ", "E9001"))


def test_dependencies_are_compositions_only_in_file_order():
    graph = CompositionGraph([A, B, C, T])

    assert len(graph) == 4
    assert graph.dependencies("1000001") == ("1000002", "5900001")
    assert graph.dependencies("1000002") == ("1000003",)
    assert graph.dependencies("1000003") == ()
    assert "1000001" in graph and "M0001" not in graph


def test_topological_order_puts_dependencies_first_deterministically():
    order = CompositionGraph([A, B, C, T]).topological_order()

    assert order == ["1000003", "1000002", "5900001", "1000001"]
    assert CompositionGraph([T, C, B, A]).topological_order() == order


def test_no_cycles_in_dag():
    assert CompositionGraph([A, B, C, T]).find_cycles() == []


def test_cycle_is_found_once_and_breaks_topological_order():
    x = comp("2000001", inp("AX", "2000002"))
    y = comp("2000002", inp("AX", "2000003"))
    z = comp("2000003", inp("AX", "2000001"))
    graph = CompositionGraph([x, y, z, C])

    assert graph.find_cycles() == [["2000001", "2000002", "2000003", "2000001"]]
    with pytest.raises(CycleError) as raised:
        graph.topological_order()
    assert raised.value.cycles == [["2000001", "2000002", "2000003", "2000001"]]
    assert "2000001 → 2000002 → 2000003 → 2000001" in str(raised.value)


def test_self_reference_is_a_cycle():
    graph = CompositionGraph([comp("3000001", inp("AX", "3000001"))])
    assert graph.find_cycles() == [["3000001", "3000001"]]


def test_two_independent_cycles():
    graph = CompositionGraph(
        [
            comp("4000001", inp("AX", "4000002")),
            comp("4000002", inp("AX", "4000001")),
            comp("4000003", inp("AX", "4000004")),
            comp("4000004", inp("AX", "4000003")),
        ]
    )
    assert graph.find_cycles() == [
        ["4000001", "4000002", "4000001"],
        ["4000003", "4000004", "4000003"],
    ]


def test_deep_chain_does_not_hit_recursion_limit():
    size = 5000
    chain = [comp(f"{i:07d}", inp("AX", f"{i + 1:07d}")) for i in range(size)]
    chain.append(comp(f"{size:07d}"))
    graph = CompositionGraph(chain)

    assert graph.find_cycles() == []
    assert graph.topological_order()[0] == f"{size:07d}"


def test_missing_references_use_known_codes_and_input_origin():
    a = comp(
        "1000001",
        inp("AX", "1000009", row=10),
        inp("TF", "5900001", proprietary="M0002", row=11),
        inp("MA", "M0001", row=12),
        row=9,
    )
    t = comp("5900001")
    graph = CompositionGraph([a, t])

    issues = graph.missing_references(known_codes={"M0001"})

    assert [issue.origin.row for issue in issues] == [10, 11]
    assert all(issue.is_error for issue in issues)
    assert "1000009" in issues[0].message and "(AX)" in issues[0].message
    assert "item transportado M0002" in issues[1].message

    assert graph.missing_references(known_codes={"M0001", "M0002", "1000009"}) == []


def test_missing_reference_without_input_origin_points_to_composition():
    graph = CompositionGraph([comp("1000001", inp("MA", "M0001"), row=7)])
    (issue,) = graph.missing_references(known_codes=set())
    assert issue.origin == SourceRef("AN", 7)


def test_duplicates_keep_last_like_current_code():
    first = comp("1000001", inp("AX", "1000003"))
    last = comp("1000001", inp("MO", "P9801"))
    graph = CompositionGraph([first, C, last])

    assert graph.duplicates() == {"1000001": 2}
    assert graph.composition("1000001") is last
    assert graph.dependencies("1000001") == ()


def test_validate_reports_references_and_cycles():
    x = comp("2000001", inp("AX", "2000002"), row=3)
    y = comp("2000002", inp("AX", "2000001"), inp("MA", "M0001"), row=8)

    issues = validate([x, y], known_codes=set())

    messages = [issue.message for issue in issues]
    assert any("M0001" in message for message in messages)
    assert "ciclo entre composições: 2000001 → 2000002 → 2000001" in messages
    assert validate([A, B, C, T], known_codes={"M0001", "E9001", "P9801"}) == []
