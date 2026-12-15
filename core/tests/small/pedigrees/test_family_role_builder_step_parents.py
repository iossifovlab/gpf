# pylint: disable=W0621,C0114,C0116,W0212,W0613
"""Pin the step parents and half siblings step of build_roles."""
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


def _family_with_parentless_preset_proband() -> Family:
    return Family.from_persons([
        _person("prb", "0", "0", "M", status="2", role="prb"),
        _person("other", "0", "0", "F"),
    ])


def test_preset_proband_without_parents_gets_no_step_roles() -> None:
    family = _family_with_parentless_preset_proband()

    FamilyRoleBuilder(family).build_roles()

    assert _roles(family) == {"prb": Role.prb, "other": Role.unknown}


def test_direct_call_on_proband_without_parents_changes_no_role() -> None:
    family = _family_with_parentless_preset_proband()
    builder = FamilyRoleBuilder(family)

    builder._assign_roles_step_parents_and_half_siblings(
        family.persons["prb"])

    assert _roles(family) == {"prb": Role.prb, "other": None}


def test_loader_finds_no_proband_without_parents() -> None:
    family = _load_family([
        ("prb", "0", "0", "M", "2"),
        ("other", "0", "0", "F", "1"),
    ])

    assert _roles(family) == {"prb": Role.unknown, "other": Role.unknown}


def test_proband_with_only_mom_gets_step_dad_and_half_sibling() -> None:
    family = _load_family([
        ("mom", "0", "0", "F", "1"),
        ("sd", "0", "0", "M", "1"),
        ("prb", "mom", "0", "M", "2"),
        ("hs", "mom", "sd", "F", "1"),
    ])

    roles = _roles(family)

    assert roles == {
        "mom": Role.mom,
        "sd": Role.step_dad,
        "prb": Role.prb,
        "hs": Role.maternal_half_sibling,
    }


def test_proband_with_only_dad_gets_step_mom_and_half_sibling() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("sm", "0", "0", "F", "1"),
        ("prb", "0", "dad", "M", "2"),
        ("hs", "sm", "dad", "F", "1"),
    ])

    roles = _roles(family)

    assert roles == {
        "dad": Role.dad,
        "sm": Role.step_mom,
        "prb": Role.prb,
        "hs": Role.paternal_half_sibling,
    }


def test_child_of_mom_without_dad_is_unknown() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
        ("hs", "mom", "0", "F", "1"),
    ])

    assert _roles(family)["hs"] == Role.unknown


def test_child_of_dad_without_mom_is_unknown() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
        ("hs", "0", "dad", "F", "1"),
    ])

    assert _roles(family)["hs"] == Role.unknown


@pytest.mark.parametrize("mom_id,dad_id", [
    ("mom", "dad"),
    ("mom", "0"),
    ("0", "dad"),
])
def test_identical_parent_ids_keep_sibling_role(
    mom_id: str, dad_id: str,
) -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", mom_id, dad_id, "M", "2"),
        ("sib", mom_id, dad_id, "F", "1"),
    ])

    assert family.persons["sib"].role == Role.sib


def test_absent_step_dad_record_keeps_maternal_half_sibling() -> None:
    rows = [
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
        ("hs", "mom", "sdX", "F", "1"),
    ]

    family = _load_family(rows)

    assert family.persons["hs"].role == Role.maternal_half_sibling
    assert "sdX" not in family.persons


def test_absent_step_mom_record_keeps_paternal_half_sibling() -> None:
    rows = [
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
        ("hs", "smX", "dad", "F", "1"),
    ]

    family = _load_family(rows)

    assert family.persons["hs"].role == Role.paternal_half_sibling
    assert "smX" not in family.persons


def test_step_parents_and_half_siblings_on_both_sides() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("sd", "0", "0", "M", "1"),
        ("sm", "0", "0", "F", "1"),
        ("mhs", "mom", "sd", "M", "1"),
        ("phs", "sm", "dad", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
        ("sib", "mom", "dad", "F", "1"),
    ])

    roles = _roles(family)

    assert roles == {
        "dad": Role.dad,
        "mom": Role.mom,
        "sd": Role.step_dad,
        "sm": Role.step_mom,
        "mhs": Role.maternal_half_sibling,
        "phs": Role.paternal_half_sibling,
        "prb": Role.prb,
        "sib": Role.sib,
    }


def test_absent_mom_id_of_proband_keeps_step_mom() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("sm", "0", "0", "F", "1"),
        ("prb", "momX", "dad", "M", "2"),
        ("hs", "sm", "dad", "F", "1"),
    ])

    roles = _roles(family)

    assert "momX" not in family.persons
    assert roles["sm"] == Role.step_mom
    assert roles["hs"] == Role.paternal_half_sibling


def test_absent_dad_id_of_proband_keeps_step_dad() -> None:
    family = _load_family([
        ("mom", "0", "0", "F", "1"),
        ("sd", "0", "0", "M", "1"),
        ("prb", "mom", "dadX", "M", "2"),
        ("hs", "mom", "sd", "F", "1"),
    ])

    roles = _roles(family)

    assert "dadX" not in family.persons
    assert roles["sd"] == Role.step_dad
    assert roles["hs"] == Role.maternal_half_sibling


def test_dad_with_unspecified_sex_gets_step_mom_and_half_sibling() -> None:
    family = _load_family([
        ("dad", "0", "0", "0", "1"),
        ("mom", "0", "0", "F", "1"),
        ("sm", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
        ("hs", "sm", "dad", "F", "1"),
    ])

    roles = _roles(family)

    assert roles["dad"] == Role.dad
    assert roles["sm"] == Role.step_mom
    assert roles["hs"] == Role.paternal_half_sibling


def test_mom_with_male_sex_gets_step_dad_and_half_sibling() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "M", "1"),
        ("sd", "0", "0", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
        ("hs", "mom", "sd", "F", "1"),
    ])

    roles = _roles(family)

    assert roles["mom"] == Role.mom
    assert roles["sd"] == Role.step_dad
    assert roles["hs"] == Role.maternal_half_sibling


def test_uncle_with_child_of_mom_changes_to_step_dad(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rows = [
        ("pgf", "0", "0", "M", "1"),
        ("pgm", "0", "0", "F", "1"),
        ("dad", "pgm", "pgf", "M", "1"),
        ("uncle", "pgm", "pgf", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
        ("hs", "mom", "uncle", "F", "1"),
    ]
    with caplog.at_level(
            logging.INFO, logger="gpf.pedigrees.family_role_builder"):
        family = _load_family(rows)

    roles = _roles(family)

    assert roles["uncle"] == Role.step_dad
    assert roles["hs"] == Role.maternal_half_sibling
    changes = _role_changes(caplog)
    assert any(
        "from paternal_uncle to step_dad" in m for m in changes)
    assert any(
        "from paternal_cousin to maternal_half_sibling" in m
        for m in changes)


def test_step_dad_and_half_sibling_with_preset_role_are_overwritten(
) -> None:
    family = Family.from_persons([
        _person("dad", "0", "0", "M"),
        _person("mom", "0", "0", "F"),
        _person("sd", "0", "0", "M", role="sib"),
        _person("hs", "mom", "sd", "F", role="sib"),
        _person("prb", "mom", "dad", "M", status="2"),
    ])

    FamilyRoleBuilder(family).build_roles()

    assert family.persons["sd"].role == Role.step_dad
    assert family.persons["hs"].role == Role.maternal_half_sibling


def test_two_step_dads_with_three_children() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("sd1", "0", "0", "M", "1"),
        ("sd2", "0", "0", "M", "1"),
        ("hs1", "mom", "sd1", "F", "1"),
        ("hs2", "mom", "sd1", "M", "1"),
        ("hs3", "mom", "sd2", "M", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["sd1"] == Role.step_dad
    assert roles["sd2"] == Role.step_dad
    assert roles["hs1"] == Role.maternal_half_sibling
    assert roles["hs2"] == Role.maternal_half_sibling
    assert roles["hs3"] == Role.maternal_half_sibling


def test_person_on_both_sides_ends_with_role_of_dad_side() -> None:
    family = _load_family([
        ("dad", "0", "0", "M", "1"),
        ("mom", "0", "0", "F", "1"),
        ("sm", "0", "0", "F", "1"),
        ("x", "sm", "dad", "M", "1"),
        ("hs", "mom", "x", "F", "1"),
        ("prb", "mom", "dad", "M", "2"),
    ])

    roles = _roles(family)

    assert roles["x"] == Role.paternal_half_sibling
    assert roles["sm"] == Role.step_mom
    assert roles["hs"] == Role.maternal_half_sibling


def test_direct_call_sets_only_step_dad_and_half_sibling() -> None:
    family = Family.from_persons([
        _person("dad", "0", "0", "M"),
        _person("mom", "0", "0", "F"),
        _person("sd", "0", "0", "M"),
        _person("hs", "mom", "sd", "F"),
        _person("prb", "mom", "dad", "M", status="2"),
    ])
    builder = FamilyRoleBuilder(family)

    builder._assign_roles_step_parents_and_half_siblings(
        family.persons["prb"])

    assert _roles(family) == {
        "dad": None,
        "mom": None,
        "sd": Role.step_dad,
        "hs": Role.maternal_half_sibling,
        "prb": None,
    }
