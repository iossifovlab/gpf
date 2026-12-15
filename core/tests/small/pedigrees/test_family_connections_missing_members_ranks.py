# pylint: disable=C0114,C0116
import pytest

from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.family import Family, Person
from gpf.pedigrees.pedigrees import FamilyConnections, Individual, MatingUnit
from gpf.variants.attributes import Role, Sex, Status


def _person(
    person_id: str, mom_id: str = "0", dad_id: str = "0", sex: str = "1",
) -> Person:
    return Person(
        person_id=person_id, family_id="f", mom_id=mom_id, dad_id=dad_id,
        sex=sex, status="1", role="prb",
    )


def _family(*persons: Person) -> Family:
    return Family.from_persons(list(persons))


def _ids(family: Family) -> list[str]:
    return [p.person_id for p in family.full_members]


def _added_ids(*persons: Person) -> list[str]:
    family = _family(*persons)
    before = len(family.full_members)

    FamilyConnections.add_missing_members(family)

    return _ids(family)[before:]


# add_missing_members


def test_founder_only_adds_no_member() -> None:
    assert _added_ids(_person("p")) == []


def test_full_trio_adds_no_member() -> None:
    added = _added_ids(
        _person("m", sex="2"), _person("d"), _person("c", "m", "d"))

    assert added == []


def test_children_without_mother_share_one_generated_mother() -> None:
    family = _family(
        _person("d"), _person("c1", dad_id="d"), _person("c2", dad_id="d"))

    FamilyConnections.add_missing_members(family)

    assert _ids(family)[3:] == ["d.mother"]
    assert family.persons["c1"].mom_id == "d.mother"
    assert family.persons["c2"].mom_id == "d.mother"


def test_generated_mother_of_father_is_female() -> None:
    family = _family(_person("d"), _person("c", dad_id="d"))

    FamilyConnections.add_missing_members(family)

    assert family.persons["d.mother"].sex == Sex.F


def test_children_without_father_share_one_generated_father() -> None:
    family = _family(
        _person("m", sex="2"),
        _person("c1", mom_id="m"), _person("c2", mom_id="m"))

    FamilyConnections.add_missing_members(family)

    assert _ids(family)[3:] == ["m.father"]
    assert family.persons["c1"].dad_id == "m.father"
    assert family.persons["c2"].dad_id == "m.father"
    assert family.persons["m.father"].sex == Sex.M


def test_absent_parents_are_added_mother_then_father() -> None:
    family = _family(_person("c1", "m", "d"))

    FamilyConnections.add_missing_members(family)

    assert _ids(family)[1:] == ["m", "d"]
    assert family.persons["m"].sex == Sex.F
    assert family.persons["d"].sex == Sex.M


def test_two_children_with_absent_parents_add_each_parent_once() -> None:
    added = _added_ids(_person("c1", "m", "d"), _person("c2", "m", "d"))

    assert added == ["m", "d"]


def test_member_with_same_mother_and_father_id_is_skipped() -> None:
    family = _family(_person("c", "x", "x"))

    FamilyConnections.add_missing_members(family)

    assert _ids(family) == ["c"]


def test_missing_father_comes_before_absent_mother() -> None:
    added = _added_ids(_person("c", mom_id="m"))

    assert added == ["m.father", "m"]


def test_new_members_keep_member_order() -> None:
    added = _added_ids(
        _person("c1", mom_id="m1"),
        _person("c2", dad_id="d2"),
        _person("c3", "m3", "d3"),
    )

    assert added == ["m1.father", "m1", "d2.mother", "d2", "m3", "d3"]


@pytest.mark.parametrize("person_id", ["m1.father", "m1", "d2.mother", "d2"])
def test_new_member_is_a_generated_founder(person_id: str) -> None:
    family = _family(_person("c1", mom_id="m1"), _person("c2", dad_id="d2"))

    FamilyConnections.add_missing_members(family)

    person = family.persons[person_id]
    assert person.generated is True
    assert person.missing is True
    assert person.member_index == -1
    assert person.role == Role.unknown
    assert person.status == Status.unspecified
    assert person.mom_id is None
    assert person.dad_id is None


def test_second_call_adds_nothing() -> None:
    family = _family(
        _person("c1", mom_id="m1"),
        _person("c2", dad_id="d2"),
        _person("c3", "m3", "d3"),
    )
    FamilyConnections.add_missing_members(family)
    first = _ids(family)

    FamilyConnections.add_missing_members(family)

    assert _ids(family) == first


@pytest.mark.parametrize(
    ("mom_id", "dad_id", "parent_field", "expected_id"),
    [("0", "d", "mom_id", "d.mother"),
     ("m", "0", "dad_id", "m.father")],
)
def test_new_parent_id_agrees_with_attributes(
    mom_id: str, dad_id: str, parent_field: str, expected_id: str,
) -> None:
    child = _person("c", mom_id, dad_id)
    family = _family(child)

    FamilyConnections.add_missing_members(family)

    assert getattr(child, parent_field) == expected_id
    assert child.get_attr(parent_field) == expected_id
    # Read the stored attributes directly to verify attribute-based copies.
    copied = Person(**child._attributes)  # pylint: disable=protected-access
    assert getattr(copied, parent_field) == expected_id
    assert child.to_json()[parent_field] == expected_id
    pedigree = FamiliesData.from_families({"f": family}).ped_df
    assert pedigree.set_index("person_id").loc["c", parent_field] == expected_id


@pytest.mark.parametrize(
    ("parent_field", "generated_id"),
    [("mom_id", "p.mother"), ("dad_id", "p.father")],
)
def test_real_member_with_generated_id_is_preserved(
    parent_field: str, generated_id: str,
) -> None:
    parent = _person("p")
    real_member = _person(generated_id, sex="2")
    real_member.set_attr("phenotype", "original")
    parents = {"mom_id": "p", "dad_id": "p"}
    parents[parent_field] = "0"
    child = _person("c", **parents)
    family = _family(parent, real_member, child)
    original_attributes = real_member.to_json()
    parent_attributes = parent.to_json()

    FamilyConnections.add_missing_members(family)

    assert family.persons[generated_id] is real_member
    assert real_member.to_json() == original_attributes
    assert family.persons["p"] is parent
    assert parent.to_json() == parent_attributes
    assert family.persons["c"] is child
    new_parent_id = getattr(child, parent_field)
    assert new_parent_id not in {"p", generated_id, "c"}
    assert family.persons[new_parent_id].generated is True
    first_members = family.full_members

    FamilyConnections.add_missing_members(family)

    assert family.full_members == first_members
    assert len(family.full_members) == 4


@pytest.mark.parametrize("parent_field", ["mom_id", "dad_id"])
def test_shared_missing_parent_avoids_existing_generated_people(
    parent_field: str,
) -> None:
    parents = {"mom_id": "p", "dad_id": "p"}
    parents[parent_field] = "0"
    generated_id = {"mom_id": "p.mother", "dad_id": "p.father"}[parent_field]
    existing = _person(generated_id)
    existing.set_attr("generated", value=True)
    suffixed = _person(f"{generated_id}.1")
    child1 = _person("c1", **parents)
    child2 = _person("c2", **parents)
    family = _family(_person("p"), existing, suffixed, child1, child2)

    FamilyConnections.add_missing_members(family)
    first_ids = _ids(family)
    FamilyConnections.add_missing_members(family)

    new_parent_id = getattr(child1, parent_field)
    assert new_parent_id not in {
        "p", generated_id, suffixed.person_id, "c1", "c2"}
    assert getattr(child2, parent_field) == new_parent_id
    assert family.persons[generated_id] is existing
    assert family.persons[suffixed.person_id] is suffixed
    assert family.persons[new_parent_id].generated is True
    assert len(family.full_members) == 6
    assert _ids(family) == first_ids


# add_ranks


def _ranks(connections: FamilyConnections) -> dict[str, int]:
    return {
        person_id: individual.rank
        for person_id, individual in connections.id_to_individual.items()
    }


def _with_one_mating_unit(
    family: Family, individuals: dict[str, Individual],
) -> tuple[FamilyConnections, MatingUnit]:
    mating_unit = MatingUnit(Individual(), Individual())
    connections = FamilyConnections(
        family, individuals, {"m,d": mating_unit})
    return connections, mating_unit


def _trio_child_first() -> FamilyConnections:
    connections = FamilyConnections.from_family(_family(
        _person("c", "m", "d"), _person("m", sex="2"), _person("d")))
    assert connections is not None
    return connections


def test_without_mating_unit_every_individual_gets_rank_zero() -> None:
    family = _family(_person("a"), _person("b"))
    individuals = {
        "a": Individual(member=family.persons["a"]),
        "b": Individual(member=family.persons["b"], rank=7),
    }
    connections = FamilyConnections(family, individuals, {})

    connections.add_ranks()

    assert _ranks(connections) == {"a": 0, "b": 0}


def test_without_mating_unit_and_individual_add_ranks_does_nothing() -> None:
    connections = FamilyConnections(_family(_person("a")), {}, {})

    connections.add_ranks()

    assert _ranks(connections) == {}


def test_family_without_member_keeps_every_rank() -> None:
    individuals = {"x": Individual(), "y": Individual()}
    connections, mating_unit = _with_one_mating_unit(Family("f"), individuals)

    connections.add_ranks()

    assert _ranks(connections) == {
        "x": Individual.NO_RANK, "y": Individual.NO_RANK}
    assert mating_unit.mother.rank == Individual.NO_RANK
    assert mating_unit.father.rank == Individual.NO_RANK


def test_without_individual_in_a_mating_unit_first_individual_ranks() -> None:
    family = _family(_person("x"), _person("y"))
    individuals = {
        "x": Individual(member=family.persons["x"]),
        "y": Individual(member=family.persons["y"]),
    }
    connections, mating_unit = _with_one_mating_unit(family, individuals)

    connections.add_ranks()

    assert _ranks(connections) == {"x": 0, "y": -Individual.NO_RANK}
    assert mating_unit.mother.rank == Individual.NO_RANK
    assert mating_unit.father.rank == Individual.NO_RANK


def test_mating_unit_with_members_and_no_individual_raises() -> None:
    connections, _ = _with_one_mating_unit(_family(_person("x")), {})

    with pytest.raises(StopIteration):
        connections.add_ranks()


def test_trio_child_ranks_below_parents() -> None:
    connections = _trio_child_first()

    connections.add_ranks()

    assert _ranks(connections) == {"c": 1, "m": 0, "d": 0}


def test_second_call_keeps_trio_ranks() -> None:
    connections = _trio_child_first()
    connections.add_ranks()
    first_ranks = _ranks(connections)
    assert first_ranks == {"c": 1, "m": 0, "d": 0}

    connections.add_ranks()

    assert _ranks(connections) == first_ranks


def test_second_call_keeps_three_generation_ranks() -> None:
    connections = FamilyConnections.from_family(_family(
        _person("gm", sex="2"), _person("gd"),
        _person("m", "gm", "gd", sex="2"), _person("d"),
        _person("c", "m", "d"),
    ))
    assert connections is not None

    connections.add_ranks()
    first_ranks = _ranks(connections)
    assert first_ranks == {"gm": 0, "gd": 0, "m": 1, "d": 1, "c": 2}

    connections.add_ranks()

    assert _ranks(connections) == first_ranks


def test_preset_rank_is_recalculated_from_connections() -> None:
    connections = _trio_child_first()
    connections.id_to_individual["c"].rank = 5

    connections.add_ranks()

    assert _ranks(connections) == {"c": 1, "m": 0, "d": 0}
