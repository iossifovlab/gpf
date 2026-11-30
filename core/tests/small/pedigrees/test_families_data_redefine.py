# pylint: disable=C0114,C0116
import logging
from typing import Any

import pytest

from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.family import Person
from gpf.variants.attributes import Role, Sex, Status

LOGGER_NAME = "gpf.pedigrees.families_data"


def _person(
    family_id: str, person_id: str, **overrides: Any,
) -> Person:
    attributes: dict[str, Any] = {
        "family_id": family_id,
        "person_id": person_id,
        "sex": Sex.M,
        "status": Status.unaffected,
        "role": Role.prb,
    }
    attributes.update(overrides)
    return Person(**attributes)


def _error(person: Person, stored: Person, earlier: list[Person]) -> str:
    return (
        f"multiple different definitions for person {person.person_id}: "
        f"{', '.join(person.diff(stored))}; {earlier}"
    )


def test_redefine_indexes_each_person_of_each_family() -> None:
    p1 = _person("f1", "p1")
    p2 = _person("f2", "p2")

    families = FamiliesData.from_family_persons({"f1": [p1], "f2": [p2]})

    assert list(families.keys()) == ["f1", "f2"]
    assert families.persons == {("f1", "p1"): p1, ("f2", "p2"): p2}
    assert dict(families.persons_by_person_id) == {"p1": [p1], "p2": [p2]}
    assert not families.broken_families


def test_redefine_drops_the_cached_ped_df_and_real_persons() -> None:
    p1 = _person("f1", "p1")
    p2 = _person("f1", "p2")
    families = FamiliesData.from_family_persons({"f1": [p1, p2]})
    assert list(families.ped_df["sex"]) == [Sex.M, Sex.M]
    assert list(families.real_persons) == [("f1", "p1"), ("f1", "p2")]
    p2.set_attr("sex", Sex.F)
    p2.set_attr("generated", value=True)

    families.redefine()

    assert list(families.ped_df["sex"]) == [Sex.M, Sex.F]
    assert list(families.real_persons) == [("f1", "p1")]


def test_redefine_keys_each_family_by_its_family_id() -> None:
    p1 = _person("f1", "p1")

    families = FamiliesData.from_family_persons({"x": [p1]})

    assert list(families.keys()) == ["f1"]
    assert families["f1"].persons == {"p1": p1}


@pytest.mark.parametrize(
    "missing_attr", ["generated", "not_sequenced", "missing"])
def test_redefine_marks_a_family_of_missing_members_as_broken(
    missing_attr: str,
) -> None:
    p1 = _person("f1", "p1", **{missing_attr: True})
    p2 = _person("f2", "p2")

    families = FamiliesData.from_family_persons({"f1": [p1], "f2": [p2]})

    assert list(families.broken_families) == ["f1"]
    assert families.broken_families["f1"] is families["f1"]
    assert families["f1"].persons == {"p1": p1}
    assert families.persons["f1", "p1"] is p1


def test_redefine_keeps_a_broken_family_after_it_gets_a_member() -> None:
    p1 = _person("f1", "p1", missing=True)
    families = FamiliesData.from_family_persons({"f1": [p1]})
    assert list(families.broken_families) == ["f1"]
    p1.set_attr("missing", value=False)

    families.redefine()

    assert len(families["f1"]) == 1
    assert list(families.broken_families) == ["f1"]


def test_close_resets_the_broken_families() -> None:
    p1 = _person("f1", "p1", missing=True)
    families = FamiliesData.from_family_persons({"f1": [p1]})

    families.close()

    assert not families.broken_families


def test_redefine_indexes_one_person_id_in_two_families(
    caplog: pytest.LogCaptureFixture,
) -> None:
    p_f1 = _person("f1", "p1")
    p_f2 = _person("f2", "p1", sex=Sex.F)

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        families = FamiliesData.from_family_persons(
            {"f1": [p_f1], "f2": [p_f2]})

    assert families.persons == {("f1", "p1"): p_f1, ("f2", "p1"): p_f2}
    assert families.persons_by_person_id["p1"] == [p_f1, p_f2]
    assert [(r.name, r.levelno) for r in caplog.records] == [
        (LOGGER_NAME, logging.WARNING),
    ]
    assert (
        f"person {p_f2} included in more than one family: {[p_f1]}\n"
        in caplog.text
    )


def test_redefine_accepts_two_equal_definitions_of_one_fpid(
    caplog: pytest.LogCaptureFixture,
) -> None:
    p_a = _person("f1", "p1")
    p_b = _person("f1", "p1")

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        families = FamiliesData.from_family_persons({"a": [p_a], "b": [p_b]})

    assert list(families.keys()) == ["f1"]
    assert families["f1"].persons["p1"] is p_b
    assert families.persons == {("f1", "p1"): p_a}
    assert families.persons_by_person_id["p1"] == [p_a, p_b]
    assert len(caplog.records) == 1
    assert (
        f"person {p_b} included in more than one family: {[p_a]}\n"
        in caplog.text
    )


def test_redefine_replaces_a_missing_stored_person() -> None:
    p_a = _person("f1", "p1", generated=True)
    p_b = _person("f1", "p1")

    families = FamiliesData.from_family_persons({"a": [p_a], "b": [p_b]})

    assert families.persons == {("f1", "p1"): p_b}
    assert families.persons_by_person_id["p1"] == [p_a, p_b]
    assert families["f1"].persons["p1"] is p_b
    assert list(families.broken_families) == ["f1"]
    assert families.broken_families["f1"].persons["p1"] is p_a


def test_redefine_keeps_the_stored_person_over_a_missing_one() -> None:
    p_a = _person("f1", "p1")
    p_b = _person("f1", "p1", sex=Sex.F, not_sequenced=True)

    families = FamiliesData.from_family_persons({"a": [p_a], "b": [p_b]})

    assert families.persons == {("f1", "p1"): p_a}
    assert families.persons_by_person_id["p1"] == [p_a, p_b]
    assert families["f1"].persons["p1"] is p_b


def test_redefine_raises_on_two_different_definitions_of_one_fpid() -> None:
    p_a = _person("f1", "p1")
    p_b = _person("f1", "p1", sex=Sex.F)
    expected = (
        "multiple different definitions for person p1: "
        f"{p_b}          sex: {Sex.F} != {Sex.M}; {[p_a]}"
    )

    with pytest.raises(AttributeError) as excinfo:
        FamiliesData.from_family_persons({"a": [p_a], "b": [p_b]})

    assert str(excinfo.value) == expected


def test_redefine_rebuilds_the_indexes_before_it_raises() -> None:
    p_a = _person("f1", "p1")
    p_b = _person("f2", "p1", sex=Sex.F)
    families = FamiliesData.from_family_persons({"f1": [p_a], "f2": [p_b]})
    p_b.set_attr("family_id", "f1")
    p_b.redefine()

    with pytest.raises(AttributeError):
        families.redefine()

    assert list(families.keys()) == ["f1", "f2"]
    assert families.persons == {("f1", "p1"): p_a}
    assert families.persons_by_person_id["p1"] == [p_a, p_b]


def test_redefine_joins_the_messages_of_all_errors() -> None:
    p_a1 = _person("f1", "p1")
    p_a2 = _person("f1", "p2")
    p_b1 = _person("f1", "p1", sex=Sex.F)
    p_b2 = _person("f1", "p2", status=Status.affected)
    p_c1 = _person("f1", "p1", role=Role.sib)
    expected = "; ".join([
        _error(p_b1, p_a1, [p_a1]),
        _error(p_b2, p_a2, [p_a2]),
        _error(p_c1, p_a1, [p_a1, p_b1]),
    ])

    with pytest.raises(AttributeError) as excinfo:
        FamiliesData.from_family_persons({
            "a": [p_a1, p_a2], "b": [p_b1, p_b2], "c": [p_c1]})

    assert str(excinfo.value) == expected
