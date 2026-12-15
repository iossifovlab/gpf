# pylint: disable=W0621,C0114,C0116,W0212,W0613
"""Pin the maternal step of FamilyRoleBuilder.build_roles."""
import io

import pytest

from gpf.pedigrees.family import Family, Person
from gpf.pedigrees.family_role_builder import FamilyRoleBuilder
from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants.attributes import Role


def _load_family(
    rows: list[tuple[str, str, str, str, str]],
) -> Family:
    """Load family f1 from rows of (personId, momId, dadId, sex, status).

    The pedigree has no role column, so the loader runs build_roles.
    """
    lines = ["familyId\tpersonId\tmomId\tdadId\tsex\tstatus"]
    lines.extend("\t".join(("f1", *row)) for row in rows)
    families = FamiliesLoader.load_pedigree_file(
        io.StringIO("\n".join(lines) + "\n"))
    return families["f1"]


def _roles(family: Family) -> dict[str, Role | None]:
    return {
        person_id: person.role
        for person_id, person in family.persons.items()
    }


def _person(
    person_id: str, mom_id: str, dad_id: str, sex: str, status: str = "1",
    role: str | None = None,
) -> Person:
    attributes = {
        "family_id": "f1",
        "person_id": person_id,
        "mom_id": mom_id,
        "dad_id": dad_id,
        "sex": sex,
        "status": status,
    }
    if role is not None:
        attributes["role"] = role
    return Person(**attributes)


def test_proband_without_mom_gets_no_maternal_roles() -> None:
    family = _load_family([
        ("pgf", "0", "0", "M", "1"),
        ("pgm", "0", "0", "F", "1"),
        ("dad", "pgm", "pgf", "M", "1"),
        ("prb", "0", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles == {
        "pgf": Role.paternal_grandfather,
        "pgm": Role.paternal_grandmother,
        "dad": Role.dad,
        "prb": Role.prb,
    }


def test_proband_with_absent_mom_id_gets_no_maternal_roles() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("prb", "momX", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert "momX" not in family.persons
    assert family.persons["prb"].mom_id == "momX"
    assert roles == {"dad": Role.dad, "prb": Role.prb}


def test_mom_without_parents_gets_no_maternal_roles() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles == {"dad": Role.dad, "mom": Role.mom, "prb": Role.prb}


def test_mom_with_only_a_mom_sets_grandmother_and_aunt() -> None:
    family = _load_family([
        ("mgm", "0", "0", "F", "1"),
        ("mom", "mgm", "0", "F", "1"),
        ("aunt", "mgm", "0", "F", "1"),
        ("dad", "0", "0", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["mgm"] == Role.maternal_grandmother
    assert roles["aunt"] == Role.maternal_aunt
    assert roles["mom"] == Role.mom
    assert Role.maternal_grandfather not in roles.values()


def test_mom_with_only_a_dad_sets_grandfather() -> None:
    family = _load_family([
        ("mgf", "0", "0", "M", "1"),
        ("mom", "0", "mgf", "F", "1"),
        ("dad", "0", "0", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["mgf"] == Role.maternal_grandfather
    assert roles["mom"] == Role.mom
    assert Role.maternal_grandmother not in roles.values()


def test_absent_maternal_grandfather_id_gets_no_role() -> None:
    family = _load_family([
        ("mgm", "0", "0", "F", "1"),
        ("mom", "mgm", "mgfX", "F", "1"),
        ("dad", "0", "0", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert "mgfX" not in family.persons
    assert family.persons["mom"].dad_id == "mgfX"
    assert roles["mgm"] == Role.maternal_grandmother
    assert Role.maternal_grandfather not in roles.values()


def test_absent_maternal_grandmother_id_gets_no_role() -> None:
    family = _load_family([
        ("mgf", "0", "0", "M", "1"),
        ("mom", "mgmX", "mgf", "F", "1"),
        ("dad", "0", "0", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert "mgmX" not in family.persons
    assert family.persons["mom"].mom_id == "mgmX"
    assert roles["mgf"] == Role.maternal_grandfather
    assert Role.maternal_grandmother not in roles.values()


def test_maternal_uncle_and_aunt_by_sex() -> None:
    family = _load_family([
        ("mgf", "0", "0", "M", "1"),
        ("mgm", "0", "0", "F", "1"),
        ("mom", "mgm", "mgf", "F", "1"),
        ("uncle", "mgm", "mgf", "M", "1"),
        ("aunt", "mgm", "mgf", "F", "1"),
        ("dad", "0", "0", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["mgf"] == Role.maternal_grandfather
    assert roles["mgm"] == Role.maternal_grandmother
    assert roles["uncle"] == Role.maternal_uncle
    assert roles["aunt"] == Role.maternal_aunt


def test_sibling_of_mom_with_unspecified_sex_gets_no_uncle_or_aunt_role(
) -> None:
    family = _load_family([
        ("mgf", "0", "0", "M", "1"),
        ("mgm", "0", "0", "F", "1"),
        ("mom", "mgm", "mgf", "F", "1"),
        ("sib0", "mgm", "mgf", "0", "1"),
        ("cousin", "sib0", "0", "M", "1"),
        ("dad", "0", "0", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["sib0"] == Role.unknown
    assert roles["cousin"] == Role.maternal_cousin


def test_children_of_all_matings_of_uncle_are_cousins_and_mates_unknown(
) -> None:
    family = _load_family([
        ("mgf", "0", "0", "M", "1"),
        ("mgm", "0", "0", "F", "1"),
        ("mom", "mgm", "mgf", "F", "1"),
        ("uncle", "mgm", "mgf", "M", "1"),
        ("wife1", "0", "0", "F", "1"),
        ("wife2", "0", "0", "F", "1"),
        ("c1", "wife1", "uncle", "M", "1"),
        ("c2", "wife2", "uncle", "F", "1"),
        ("c3", "0", "uncle", "M", "1"),
        ("dad", "0", "0", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["uncle"] == Role.maternal_uncle
    assert roles["c1"] == Role.maternal_cousin
    assert roles["c2"] == Role.maternal_cousin
    assert roles["c3"] == Role.maternal_cousin
    assert roles["wife1"] == Role.unknown
    assert roles["wife2"] == Role.unknown


@pytest.mark.parametrize(
    ("relative_sex", "relative_role"),
    [("M", Role.paternal_uncle), ("F", Role.paternal_aunt)],
)
def test_shared_ancestors_give_paternal_roles_to_extended_family(
    relative_sex: str, relative_role: Role,
) -> None:
    family = _load_family([
        ("gf", "0", "0", "M", "1"),
        ("gm", "0", "0", "F", "1"),
        ("dad", "gm", "gf", "M", "1"),
        ("mom", "gm", "gf", "F", "1"),
        ("relative", "gm", "gf", relative_sex, "1"),
        ("cousin", "relative", "0", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
        ("sib", "mom", "dad", "F", "1"),
    ])

    roles = _roles(family)

    assert roles == {
        "gf": Role.paternal_grandfather,
        "gm": Role.paternal_grandmother,
        "dad": Role.dad,
        "mom": Role.mom,
        "relative": relative_role,
        "cousin": Role.paternal_cousin,
        "prb": Role.prb,
        "sib": Role.sib,
    }


def test_double_first_cousin_gets_paternal_role() -> None:
    family = _load_family([
        ("pgf", "0", "0", "M", "1"),
        ("pgm", "0", "0", "F", "1"),
        ("mgf", "0", "0", "M", "1"),
        ("mgm", "0", "0", "F", "1"),
        ("dad", "pgm", "pgf", "M", "1"),
        ("uncle", "pgm", "pgf", "M", "1"),
        ("mom", "mgm", "mgf", "F", "1"),
        ("aunt", "mgm", "mgf", "F", "1"),
        ("cc", "aunt", "uncle", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["cc"] == Role.paternal_cousin
    assert roles["uncle"] == Role.paternal_uncle
    assert roles["aunt"] == Role.maternal_aunt


def test_maternal_links_override_supplied_paternal_roles() -> None:
    family = Family.from_persons([
        _person("mgf", "0", "0", "M", role="paternal_grandfather"),
        _person("mgm", "0", "0", "F", role="paternal_grandmother"),
        _person("mom", "mgm", "mgf", "F"),
        _person("aunt", "mgm", "mgf", "F"),
        _person("cousin", "aunt", "0", "M", role="paternal_cousin"),
        _person("dad", "0", "0", "M"),
        _person("prb", "mom", "dad", "M", status="2"),
    ])

    FamilyRoleBuilder(family).build_roles()

    assert _roles(family) == {
        "mgf": Role.maternal_grandfather,
        "mgm": Role.maternal_grandmother,
        "mom": Role.mom,
        "aunt": Role.maternal_aunt,
        "cousin": Role.maternal_cousin,
        "dad": Role.dad,
        "prb": Role.prb,
    }


def test_dad_who_is_also_maternal_cousin_keeps_parent_role() -> None:
    family = _load_family([
        ("mgf", "0", "0", "M", "1"),
        ("mgm", "0", "0", "F", "1"),
        ("mom", "mgm", "mgf", "F", "1"),
        ("uncle", "mgm", "mgf", "M", "1"),
        ("dad", "0", "uncle", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["dad"] == Role.dad


def _family_with_preset_aunt_role(aunt_role: str | None) -> Family:
    return Family.from_persons([
        _person("mgf", "0", "0", "M"),
        _person("mgm", "0", "0", "F"),
        _person("mom", "mgm", "mgf", "F"),
        _person("aunt", "mgm", "mgf", "F", role=aunt_role),
        _person("cousin", "aunt", "0", "M"),
        _person("dad", "0", "0", "M"),
        _person("prb", "mom", "dad", "M", status="2"),
    ])


def test_preset_aunt_role_is_preserved_while_child_becomes_cousin(
) -> None:
    family = _family_with_preset_aunt_role("sib")

    FamilyRoleBuilder(family).build_roles()

    assert family.persons["aunt"].role == Role.sib
    assert family.persons["cousin"].role == Role.maternal_cousin


@pytest.mark.parametrize("aunt_role", ["unknown", None])
def test_grandparents_child_with_unknown_or_no_role_becomes_aunt(
    aunt_role: str | None,
) -> None:
    family = _family_with_preset_aunt_role(aunt_role)

    FamilyRoleBuilder(family).build_roles()

    assert family.persons["aunt"].role == Role.maternal_aunt
    assert family.persons["cousin"].role == Role.maternal_cousin


def test_maternal_traversal_preserves_direct_family_roles(
) -> None:
    family = Family.from_persons([
        _person("mgf", "0", "0", "M"),
        _person("mgm", "0", "0", "F"),
        _person("mom", "mgm", "mgf", "F"),
        _person("dad", "0", "0", "M"),
        _person("prb", "mom", "dad", "M", status="2"),
        _person("sib", "mom", "dad", "F"),
    ])

    FamilyRoleBuilder(family).build_roles()

    assert _roles(family) == {
        "mgf": Role.maternal_grandfather,
        "mgm": Role.maternal_grandmother,
        "mom": Role.mom,
        "dad": Role.dad,
        "prb": Role.prb,
        "sib": Role.sib,
    }
