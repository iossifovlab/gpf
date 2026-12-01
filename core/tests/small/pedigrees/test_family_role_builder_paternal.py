# pylint: disable=W0621,C0114,C0116,W0212,W0613
"""Pin the paternal step of FamilyRoleBuilder.build_roles."""
import io
import logging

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


def _role_changes(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage() for r in caplog.records
        if r.levelno == logging.INFO
        and r.getMessage().startswith("changing role for")
    ]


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


def test_proband_without_dad_gets_no_paternal_roles() -> None:
    family = _load_family([
        ("mgm", "0", "0", "F", "1"),
        ("mom", "mgm", "0", "F", "1"),
        ("prb", "mom", "0", "M", "2"),
    ])

    roles = _roles(family)

    assert roles == {
        "mgm": Role.maternal_grandmother,
        "mom": Role.mom,
        "prb": Role.prb,
    }


def test_proband_with_absent_dad_id_gets_no_paternal_roles() -> None:
    family = _load_family([
        ("mgm", "0", "0", "F", "1"),
        ("mom", "mgm", "0", "F", "1"),
        ("prb", "mom", "dadX", "M", "2"),
    ])

    roles = _roles(family)

    assert "dadX" not in family.persons
    assert family.persons["prb"].dad_id == "dadX"
    assert roles == {
        "mgm": Role.maternal_grandmother,
        "mom": Role.mom,
        "prb": Role.prb,
    }


def test_dad_without_parents_gets_no_paternal_roles() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles == {"dad": Role.dad, "mom": Role.mom, "prb": Role.prb}


def test_dad_with_only_a_mom_sets_grandmother_and_aunt() -> None:
    family = _load_family([
        ("pgm", "0", "0", "F", "1"),
        ("dad", "pgm", "0", "M", "1"),
        ("aunt", "pgm", "0", "F", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["pgm"] == Role.paternal_grandmother
    assert roles["aunt"] == Role.paternal_aunt
    assert roles["dad"] == Role.dad
    assert Role.paternal_grandfather not in roles.values()


def test_dad_with_only_a_dad_sets_grandfather() -> None:
    family = _load_family([
        ("pgf", "0", "0", "M", "1"),
        ("dad", "0", "pgf", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["pgf"] == Role.paternal_grandfather
    assert roles["dad"] == Role.dad
    assert Role.paternal_grandmother not in roles.values()


def test_absent_paternal_grandfather_id_gets_no_role() -> None:
    family = _load_family([
        ("pgm", "0", "0", "F", "1"),
        ("dad", "pgm", "pgfX", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert "pgfX" not in family.persons
    assert family.persons["dad"].dad_id == "pgfX"
    assert roles["pgm"] == Role.paternal_grandmother
    assert Role.paternal_grandfather not in roles.values()


def test_absent_paternal_grandmother_id_gets_no_role() -> None:
    family = _load_family([
        ("pgf", "0", "0", "M", "1"),
        ("dad", "pgmX", "pgf", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert "pgmX" not in family.persons
    assert family.persons["dad"].mom_id == "pgmX"
    assert roles["pgf"] == Role.paternal_grandfather
    assert Role.paternal_grandmother not in roles.values()


def test_paternal_uncle_and_aunt_by_sex() -> None:
    family = _load_family([
        ("pgf", "0", "0", "M", "1"),
        ("pgm", "0", "0", "F", "1"),
        ("dad", "pgm", "pgf", "M", "1"),
        ("uncle", "pgm", "pgf", "M", "1"),
        ("aunt", "pgm", "pgf", "F", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["pgf"] == Role.paternal_grandfather
    assert roles["pgm"] == Role.paternal_grandmother
    assert roles["uncle"] == Role.paternal_uncle
    assert roles["aunt"] == Role.paternal_aunt


def test_sibling_of_dad_with_unspecified_sex_gets_no_uncle_or_aunt_role(
) -> None:
    family = _load_family([
        ("pgf", "0", "0", "M", "1"),
        ("pgm", "0", "0", "F", "1"),
        ("dad", "pgm", "pgf", "M", "1"),
        ("sib0", "pgm", "pgf", "0", "1"),
        ("cousin", "sib0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["sib0"] == Role.unknown
    assert roles["cousin"] == Role.paternal_cousin


def test_children_of_all_matings_of_uncle_are_cousins_and_mates_unknown(
) -> None:
    family = _load_family([
        ("pgf", "0", "0", "M", "1"),
        ("pgm", "0", "0", "F", "1"),
        ("dad", "pgm", "pgf", "M", "1"),
        ("uncle", "pgm", "pgf", "M", "1"),
        ("wife1", "0", "0", "F", "1"),
        ("wife2", "0", "0", "F", "1"),
        ("c1", "wife1", "uncle", "M", "1"),
        ("c2", "wife2", "uncle", "F", "1"),
        ("c3", "0", "uncle", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["uncle"] == Role.paternal_uncle
    assert roles["c1"] == Role.paternal_cousin
    assert roles["c2"] == Role.paternal_cousin
    assert roles["c3"] == Role.paternal_cousin
    assert roles["wife1"] == Role.unknown
    assert roles["wife2"] == Role.unknown


def test_mom_sister_of_dad_gets_maternal_grandparents(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rows = [
        ("pgf", "0", "0", "M", "1"),
        ("pgm", "0", "0", "F", "1"),
        ("dad", "pgm", "pgf", "M", "1"),
        ("mom", "pgm", "pgf", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
        ("sib", "mom", "dad", "F", "1"),
    ]
    with caplog.at_level(
            logging.INFO, logger="gpf.pedigrees.family_role_builder"):
        family = _load_family(rows)

    roles = _roles(family)

    assert roles == {
        "pgf": Role.maternal_grandfather,
        "pgm": Role.maternal_grandmother,
        "dad": Role.dad,
        "mom": Role.mom,
        "prb": Role.prb,
        "sib": Role.sib,
    }
    changes = _role_changes(caplog)
    assert any(
        "from paternal_grandfather to maternal_grandfather" in m
        for m in changes)
    assert any(
        "from paternal_grandmother to maternal_grandmother" in m
        for m in changes)


def _family_with_preset_aunt_role(aunt_role: str | None) -> Family:
    return Family.from_persons([
        _person("pgf", "0", "0", "M"),
        _person("pgm", "0", "0", "F"),
        _person("dad", "pgm", "pgf", "M"),
        _person("aunt", "pgm", "pgf", "F", role=aunt_role),
        _person("cousin", "aunt", "0", "M"),
        _person("mom", "0", "0", "F"),
        _person("prb", "mom", "dad", "M", status="2"),
    ])


def test_grandparents_child_with_known_role_is_skipped_with_children(
) -> None:
    family = _family_with_preset_aunt_role("sib")

    FamilyRoleBuilder(family).build_roles()

    assert family.persons["aunt"].role == Role.sib
    assert family.persons["cousin"].role == Role.unknown


@pytest.mark.parametrize("aunt_role", ["unknown", None])
def test_grandparents_child_with_unknown_or_no_role_becomes_aunt(
    aunt_role: str | None,
) -> None:
    family = _family_with_preset_aunt_role(aunt_role)

    FamilyRoleBuilder(family).build_roles()

    assert family.persons["aunt"].role == Role.paternal_aunt
    assert family.persons["cousin"].role == Role.paternal_cousin


def test_cousin_with_preset_role_becomes_paternal_cousin() -> None:
    family = Family.from_persons([
        _person("pgf", "0", "0", "M"),
        _person("pgm", "0", "0", "F"),
        _person("dad", "pgm", "pgf", "M"),
        _person("uncle", "pgm", "pgf", "M"),
        _person("cousin", "0", "uncle", "F", role="sib"),
        _person("mom", "0", "0", "F"),
        _person("prb", "mom", "dad", "M", status="2"),
    ])

    FamilyRoleBuilder(family).build_roles()

    assert family.persons["uncle"].role == Role.paternal_uncle
    assert family.persons["cousin"].role == Role.paternal_cousin


def test_direct_call_before_parents_step_gives_dad_uncle_and_prb_cousin(
) -> None:
    family = Family.from_persons([
        _person("pgf", "0", "0", "M"),
        _person("pgm", "0", "0", "F"),
        _person("dad", "pgm", "pgf", "M"),
        _person("mom", "0", "0", "F"),
        _person("prb", "mom", "dad", "M", status="2"),
    ])
    builder = FamilyRoleBuilder(family)

    builder._assign_roles_paternal(family.persons["prb"])

    assert _roles(family) == {
        "pgf": Role.paternal_grandfather,
        "pgm": Role.paternal_grandmother,
        "dad": Role.paternal_uncle,
        "mom": None,
        "prb": Role.paternal_cousin,
    }
