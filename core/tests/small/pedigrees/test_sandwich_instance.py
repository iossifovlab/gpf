# pylint: disable=C0114,C0116
import logging
from collections import deque
from collections.abc import Callable

import networkx as nx
import pytest

import gpf.pedigrees.pedigrees
from gpf.pedigrees.family import Family, Person
from gpf.pedigrees.pedigrees import (
    FamilyConnections,
    Individual,
    IndividualGroup,
    IntervalForVertex,
    MatingUnit,
    Realization,
    SandwichInstance,
    SandwichSolver,
)


def _person(
    person_id: str, sex: str, mom_id: str = "0", dad_id: str = "0",
) -> Person:
    return Person(
        person_id=person_id,
        family_id="fam",
        mom_id=mom_id,
        dad_id=dad_id,
        sex=sex,
        status="1",
        role="unknown",
        generated=False,
    )


def _connections(persons: list[Person]) -> FamilyConnections:
    connections = FamilyConnections.from_family(
        Family.from_persons(persons))
    assert connections is not None
    return connections


def _name(vertex: IndividualGroup) -> str:
    if isinstance(vertex, Individual):
        assert vertex.member is not None
        return vertex.member.person_id
    ids = ",".join(sorted(_name(i) for i in vertex.individual_set()))
    prefix = "M" if isinstance(vertex, MatingUnit) else "S"
    return f"{prefix}{{{ids}}}"


def _edges(graph: nx.Graph) -> set[tuple[str, ...]]:
    return {
        tuple(sorted((_name(a), _name(b)))) for a, b in graph.edges()
    }


def _vertices(instance: SandwichInstance) -> set[str]:
    return {_name(v) for v in instance.vertices}


def _ranks(connections: FamilyConnections) -> dict[str, int]:
    return {
        i.member.person_id: i.rank for i in connections.get_individuals()
        if i.member is not None
    }


def _trio() -> list[Person]:
    return [
        _person("m", "2"),
        _person("d", "1"),
        _person("p", "1", "m", "d"),
    ]


def _wives(count: int) -> list[Person]:
    persons = [_person("h", "1")]
    for index in range(1, count + 1):
        persons.extend([
            _person(f"w{index}", "2"),
            _person(f"k{index}", "1", f"w{index}", "h"),
        ])
    return persons


def _individual(person_id: str) -> Individual:
    individual = Individual(member=_person(person_id, "1"))
    individual.rank = 0
    return individual


def _graph(
    individuals: list[Individual], edges: list[tuple[int, int]],
) -> nx.Graph:
    graph = nx.Graph()
    graph.add_nodes_from(individuals)
    for a, b in edges:
        graph.add_edge(individuals[a], individuals[b])
    return graph


def _instance(
    individuals: list[Individual],
    required: list[tuple[int, int]],
    forbidden: list[tuple[int, int]],
) -> SandwichInstance:
    return SandwichInstance(
        frozenset(individuals),
        _graph(individuals, required),
        _graph(individuals, forbidden),
    )


def test_trio_instance_edges() -> None:
    connections = _connections(_trio())

    instance = connections.create_sandwich_instance()

    assert _vertices(instance) == {"m", "d", "p", "M{d,m}", "S{p}"}
    assert _edges(instance.required_graph) == {
        ("M{d,m}", "S{p}"),
        ("M{d,m}", "d"),
        ("M{d,m}", "m"),
        ("S{p}", "p"),
    }
    assert _edges(instance.forbidden_graph) == {("d", "m")}


def test_create_sandwich_instance_sets_ranks() -> None:
    connections = _connections(_trio())
    before = _ranks(connections)

    connections.create_sandwich_instance()

    assert set(before.values()) == {Individual.NO_RANK}
    assert _ranks(connections) == {"d": 0, "m": 0, "p": 1}


def test_mother_and_child_gets_a_generated_father() -> None:
    connections = _connections([
        _person("m", "2"),
        _person("p", "1", "m", "0"),
    ])

    instance = connections.create_sandwich_instance()

    assert len(instance.vertices) == 5
    assert len(_edges(instance.required_graph)) == 4
    assert _edges(instance.forbidden_graph) == {("m", "m.father")}


@pytest.mark.parametrize("add_missing_members", [True, False])
def test_family_of_one_person_has_no_connections(
    *, add_missing_members: bool,
) -> None:
    family = Family.from_persons([_person("a", "1")])

    connections = FamilyConnections.from_family(
        family, add_missing_members=add_missing_members)

    assert connections is None


def test_two_wives_instance_edges() -> None:
    connections = _connections(_wives(2))

    instance = connections.create_sandwich_instance()

    assert _vertices(instance) == {
        "h", "w1", "w2", "k1", "k2",
        "M{h,w1}", "M{h,w2}", "S{k1}", "S{k2}",
    }
    assert _edges(instance.required_graph) == {
        ("M{h,w1}", "h"), ("M{h,w1}", "w1"),
        ("M{h,w2}", "h"), ("M{h,w2}", "w2"),
        ("S{k1}", "k1"), ("S{k2}", "k2"),
        ("M{h,w1}", "S{k1}"), ("M{h,w2}", "S{k2}"),
    }
    assert _edges(instance.forbidden_graph) == {
        ("h", "w1"), ("h", "w2"), ("w1", "w2"), ("k1", "k2"),
        ("M{h,w1}", "w2"), ("M{h,w2}", "w1"),
        ("M{h,w1}", "S{k2}"), ("M{h,w2}", "S{k1}"),
        ("S{k1}", "k2"), ("S{k2}", "k1"),
    }


def test_three_wives_permits_the_multiple_partners_edges() -> None:
    connections = _connections(_wives(3))

    instance = connections.create_sandwich_instance()

    forbidden = _edges(instance.forbidden_graph)
    assert len(instance.vertices) == 13
    assert _edges(instance.required_graph) == {
        ("M{h,w1}", "h"), ("M{h,w1}", "w1"),
        ("M{h,w2}", "h"), ("M{h,w2}", "w2"),
        ("M{h,w3}", "h"), ("M{h,w3}", "w3"),
        ("S{k1}", "k1"), ("S{k2}", "k2"), ("S{k3}", "k3"),
        ("M{h,w1}", "S{k1}"), ("M{h,w2}", "S{k2}"),
        ("M{h,w3}", "S{k3}"),
    }
    assert forbidden == {
        ("w1", "w2"), ("w1", "w3"), ("w2", "w3"),
        ("k1", "k2"), ("k1", "k3"), ("k2", "k3"),
        ("M{h,w1}", "w2"), ("M{h,w1}", "w3"),
        ("M{h,w2}", "w1"), ("M{h,w2}", "w3"),
        ("M{h,w3}", "w1"), ("M{h,w3}", "w2"),
        ("M{h,w1}", "S{k2}"), ("M{h,w1}", "S{k3}"),
        ("M{h,w2}", "S{k1}"), ("M{h,w2}", "S{k3}"),
        ("M{h,w3}", "S{k1}"), ("M{h,w3}", "S{k2}"),
        ("S{k1}", "k2"), ("S{k1}", "k3"),
        ("S{k2}", "k1"), ("S{k2}", "k3"),
        ("S{k3}", "k1"), ("S{k3}", "k2"),
    }


def test_mating_unit_joins_only_its_own_sibship() -> None:
    connections = _connections(_wives(2))

    instance = connections.create_sandwich_instance()

    required = _edges(instance.required_graph)
    assert ("M{h,w1}", "S{k1}") in required
    assert ("M{h,w1}", "S{k2}") not in required


def test_three_generations_have_intergenerational_edges() -> None:
    connections = _connections([
        *_trio(),
        _person("pw", "2"),
        _person("c", "1", "pw", "p"),
    ])

    instance = connections.create_sandwich_instance()

    assert len(instance.vertices) == 9
    assert len(_edges(instance.required_graph)) == 8
    assert _edges(instance.forbidden_graph) == {
        ("d", "m"), ("p", "pw"),
        ("M{d,m}", "M{p,pw}"), ("M{d,m}", "S{c}"),
    }


def test_second_call_gives_the_same_instance() -> None:
    connections = _connections(_wives(3))
    first = connections.create_sandwich_instance()

    second = connections.create_sandwich_instance()

    assert _vertices(second) == _vertices(first)
    assert _edges(second.required_graph) == _edges(first.required_graph)
    assert _edges(second.forbidden_graph) == _edges(first.forbidden_graph)


def test_try_solve_of_one_vertex_returns_its_interval() -> None:
    individual = _individual("a")
    instance = _instance([individual], [], [])

    result = SandwichSolver.try_solve(instance)

    assert result is not None
    assert len(result) == 1
    assert isinstance(result[0], IntervalForVertex)
    assert result[0].vertex is individual


def test_try_solve_of_no_vertex_returns_none() -> None:
    instance = _instance([], [], [])

    assert SandwichSolver.try_solve(instance) is None


def test_edge_both_required_and_forbidden_has_no_solution() -> None:
    instance = _instance(
        [_individual("a"), _individual("b")], [(0, 1)], [(0, 1)])

    assert SandwichSolver.try_solve(instance) is None
    assert SandwichSolver.solve(instance) == []


def test_try_solve_of_two_free_vertices_gives_disjoint_intervals() -> None:
    instance = _instance([_individual("a"), _individual("b")], [], [])

    result = SandwichSolver.try_solve(instance)

    assert result is not None
    assert {_name(i.vertex) for i in result} == {"a", "b"}
    first, second = sorted(result, key=lambda i: i.left)
    assert first.right < second.left


def test_solve_without_required_edges_uses_try_solve() -> None:
    instance = _instance([_individual("a"), _individual("b")], [], [])

    result = SandwichSolver.solve(instance)

    assert result is not None
    assert {_name(i.vertex) for i in result} == {"a", "b"}


def test_try_solve_of_a_four_cycle_with_forbidden_diagonals() -> None:
    instance = _instance(
        [_individual(n) for n in "abcd"],
        [(0, 1), (1, 2), (2, 3), (3, 0)],
        [(0, 2), (1, 3)],
    )

    assert SandwichSolver.try_solve(instance) is None


def test_try_solve_of_the_trio_gives_five_intervals() -> None:
    instance = _connections(_trio()).create_sandwich_instance()

    result = SandwichSolver.try_solve(instance)

    assert result is not None
    assert {_name(i.vertex) for i in result} == _vertices(instance)


@pytest.mark.parametrize(
    "solver", [SandwichSolver.try_solve, SandwichSolver.solve],
    ids=["try_solve", "solve"],
)
def test_three_wives_has_a_realization(
    solver: Callable[[SandwichInstance], list[IntervalForVertex] | None],
) -> None:
    instance = _connections(_wives(3)).create_sandwich_instance()

    result = solver(instance)

    assert result is not None
    assert [(_name(i.vertex), i.left, i.right) for i in result] == [
        ("k1", 0.0, 2.5),
        ("S{k1}", 1.5, 5.5),
        ("h", 3.0, 16.0),
        ("M{h,w1}", 4.5, 7.0),
        ("w1", 6.0, 7.0),
        ("k2", 7.5, 10.0),
        ("S{k2}", 9.0, 11.5),
        ("M{h,w2}", 10.5, 13.0),
        ("w2", 12.0, 13.0),
        ("k3", 13.5, 17.5),
        ("M{h,w3}", 15.0, 19.0),
        ("S{k3}", 16.5, 17.5),
        ("w3", 18.0, 19.0),
    ]
    intervals = {i.vertex: i for i in result}
    assert set(intervals) == instance.vertices
    assert all(
        max(intervals[a].left, intervals[b].left)
        <= min(intervals[a].right, intervals[b].right)
        for a, b in instance.required_graph.edges()
    )
    assert all(
        intervals[a].right < intervals[b].left
        or intervals[b].right < intervals[a].left
        for a, b in instance.forbidden_graph.edges()
    )


class _StuckDeque(deque[Realization]):
    """A queue whose `pop` returns the last item and keeps it."""

    def pop(self, index: int = -1) -> Realization:
        return self[index]


def test_try_solve_bails_at_100000_iterations(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(gpf.pedigrees.pedigrees, "deque", _StuckDeque)
    monkeypatch.setattr(
        Realization, "can_extend", lambda _self, _vertex: False)
    instance = _instance([_individual("a"), _individual("b")], [], [])

    with caplog.at_level(logging.WARNING):
        result = SandwichSolver.try_solve(instance)

    assert result is None
    assert "bailing at 100000 iterations..." in caplog.text
