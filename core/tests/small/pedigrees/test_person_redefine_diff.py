# pylint: disable=protected-access,C0114,C0116,C1803
import math
from types import SimpleNamespace
from typing import Any

import pytest

from gpf.pedigrees.family import Person
from gpf.variants.attributes import Role, Sex, Status

_REQUIRED: dict[str, Any] = {
    "family_id": "f",
    "person_id": "p",
    "sex": "M",
    "status": "1",
}


def _person(**extra: Any) -> Person:
    return Person(**{**_REQUIRED, **extra})


def _base(**extra: Any) -> Person:
    return _person(**{"role": "prb", "mom_id": "m", "dad_id": "d", **extra})


# redefine: identity, sex, role and status


def test_redefine_without_role_gives_none_role_and_defaults() -> None:
    person = _person()

    assert person.role is None
    assert person._attributes["role"] is None
    assert person.sample_id == "p"
    assert person.fpid == ("f", "p")
    assert person.mom_id is None
    assert person.dad_id is None
    assert "mom_id" not in person._attributes


def test_redefine_role_name_gives_role() -> None:
    assert _person(role="prb").role == Role.prb


@pytest.mark.parametrize("role", [None, "xyz"])
def test_redefine_none_or_unknown_role_gives_unknown(role: Any) -> None:
    assert _person(role=role).role == Role.unknown


@pytest.mark.parametrize("sex,expected", [
    ("F", Sex.F),
    (Sex.F, Sex.F),
    ("2", Sex.F),
    ("female", Sex.F),
    ("1", Sex.M),
    ("0", Sex.U),
])
def test_redefine_sex_accepts_names_codes_and_enums(
    sex: Any, expected: Sex,
) -> None:
    person = _person(sex=sex)

    assert person.sex == expected
    assert person._attributes["sex"] == expected


def test_redefine_unknown_sex_raises() -> None:
    with pytest.raises(ValueError, match="unexpected sex name: xyz"):
        _person(sex="xyz")


def test_redefine_unknown_status_raises() -> None:
    with pytest.raises(ValueError, match="unexpected status type: xyz"):
        _person(status="xyz")


def test_redefine_stores_status_enum() -> None:
    person = _person()

    assert person.status == Status.unaffected
    assert person._attributes["status"] == Status.unaffected


@pytest.mark.parametrize("key", ["family_id", "person_id", "sex", "status"])
def test_redefine_missing_required_key_raises_key_error(key: str) -> None:
    attributes = dict(_REQUIRED)
    del attributes[key]

    with pytest.raises(KeyError, match=key):
        Person(**attributes)


def test_redefine_sample_id_given() -> None:
    assert _person(sample_id="s1").sample_id == "s1"


def test_redefine_sample_id_none_stays_none() -> None:
    assert _person(sample_id=None).sample_id is None


def test_redefine_does_not_store_default_sample_id() -> None:
    assert "sample_id" not in _person()._attributes


# redefine: parent IDs


@pytest.mark.parametrize("key", ["mom_id", "dad_id"])
def test_redefine_parent_id_zero_string_gives_none(key: str) -> None:
    person = _person(**{key: "0"})

    assert getattr(person, key) is None
    assert person._attributes[key] is None


@pytest.mark.parametrize("key", ["mom_id", "dad_id"])
def test_redefine_parent_id_string_stays(key: str) -> None:
    person = _person(**{key: "x1"})

    assert getattr(person, key) == "x1"
    assert person._attributes[key] == "x1"


def test_redefine_empty_parent_id_stays_empty() -> None:
    assert _person(mom_id="").mom_id == ""


def test_redefine_nan_parent_id_gives_none_and_keeps_nan_attribute() -> None:
    person = _person(mom_id=float("nan"))

    assert person.mom_id is None
    assert math.isnan(person._attributes["mom_id"])


@pytest.mark.parametrize("extra", [
    {"mom_id": 0},
    {"mom_id": 5},
    {"dad_id": 5},
])
def test_redefine_integer_parent_id_raises(extra: dict[str, Any]) -> None:
    with pytest.raises(AssertionError):
        _person(**extra)


# redefine: not_sequenced, generated and missing


@pytest.mark.parametrize("value", ["None", "0", "False"])
def test_redefine_not_sequenced_false_names_give_none(value: str) -> None:
    person = _person(not_sequenced=value)

    assert person._attributes["not_sequenced"] is None
    assert person.not_sequenced is None
    assert person.missing is False


@pytest.mark.parametrize("value", ["True", True, "no", "1", 1])
def test_redefine_not_sequenced_other_truthy_value_stays(value: Any) -> None:
    person = _person(not_sequenced=value)

    assert person._attributes["not_sequenced"] == value
    assert person.not_sequenced == value
    assert person.missing is True


def test_redefine_not_sequenced_nan_stays() -> None:
    person = _person(not_sequenced=float("nan"))

    assert math.isnan(person._attributes["not_sequenced"])
    assert math.isnan(person.not_sequenced)
    assert person.missing is True


@pytest.mark.parametrize("value", [False, 0, "", None])
def test_redefine_not_sequenced_falsy_value_stays(value: Any) -> None:
    person = _person(not_sequenced=value)

    assert person._attributes["not_sequenced"] is value
    assert person.missing is False


@pytest.mark.parametrize("value", [True, "True", "1", "yes", 1])
def test_redefine_generated_true_names_give_true(value: Any) -> None:
    person = _person(generated=value)

    assert person._attributes["generated"] is True
    assert person.generated is True
    assert person.not_sequenced is True
    assert person.missing is True


@pytest.mark.parametrize(
    "value", ["False", "0", "no", "true", "Yes", float("nan"), 2])
def test_redefine_generated_other_truthy_value_gives_false(
    value: Any,
) -> None:
    person = _person(generated=value)

    assert person._attributes["generated"] is False
    assert person.generated is False


@pytest.mark.parametrize("value", [0, "", None])
def test_redefine_generated_falsy_value_stays(value: Any) -> None:
    person = _person(generated=value)

    assert person._attributes["generated"] is value
    assert person.generated is value


@pytest.mark.parametrize("value", [True, "True", "1", "yes", 1])
def test_redefine_missing_true_names_give_true(value: Any) -> None:
    person = _person(missing=value)

    assert person._attributes["missing"] is True
    assert person.missing is True


@pytest.mark.parametrize(
    "value", ["False", "0", "no", "true", float("nan")])
def test_redefine_missing_other_truthy_value_gives_none(value: Any) -> None:
    person = _person(missing=value)

    assert person._attributes["missing"] is None
    assert person.missing is False


@pytest.mark.parametrize("value", [False, 0, ""])
def test_redefine_missing_falsy_value_stays(value: Any) -> None:
    person = _person(missing=value)

    assert person._attributes["missing"] is value
    assert person.missing is False


def test_redefine_without_flags_stores_no_generated_key() -> None:
    person = _person()

    assert "generated" not in person._attributes
    assert person.generated is False
    assert person.not_sequenced is False
    assert person.missing is False


# redefine: a second call


def test_redefine_second_call_keeps_attributes() -> None:
    person = _person(
        role="prb", mom_id="0", generated="no", missing="no",
        not_sequenced="0")
    before = dict(person._attributes)

    person.redefine()

    assert person._attributes == before


def test_redefine_second_call_without_role_gives_unknown() -> None:
    person = _person()

    person.redefine()

    assert person.role == Role.unknown
    assert person._attributes["role"] == Role.unknown


def test_redefine_second_call_reads_changed_attributes() -> None:
    person = _person()
    person.set_attr("sex", "F")
    person.set_attr("person_id", "p2")
    person.set_attr("mom_id", "0")
    person.set_attr("generated", "yes")

    person.redefine()

    assert person.sex == Sex.F
    assert person.person_id == "p2"
    assert person.sample_id == "p2"
    assert person.fpid == ("f", "p2")
    assert person.mom_id is None
    assert person.generated is True


def test_redefine_second_call_resets_assigned_parent_id() -> None:
    person = _person(mom_id="m")
    person.mom_id = "x"

    person.redefine()

    assert person.mom_id == "m"


# diff


def test_diff_equal_persons_give_empty_list() -> None:
    assert _base().diff(_base()) == []


def test_diff_person_with_itself_gives_empty_list() -> None:
    person = _base()

    assert person.diff(person) == []


@pytest.mark.parametrize("extra,message", [
    ({"family_id": "g"}, "    family_id: f != g"),
    ({"person_id": "q"}, "    person_id: p != q"),
    ({"mom_id": "m2"}, "       mom_id: m != m2"),
    ({"dad_id": "d2"}, "       dad_id: d != d2"),
    ({"sex": "F"}, "          sex: M != F"),
    ({"role": "sib"}, "         role: prb != sib"),
    ({"status": "2"}, "       status: unaffected != affected"),
    ({"not_sequenced": True}, " not_sequenced: False != True"),
])
def test_diff_one_changed_field_gives_one_message(
    extra: dict[str, Any], message: str,
) -> None:
    assert _base().diff(_base(**extra)) == [
        f"Person(p (f); prb; M, unaffected){message}"]


def test_diff_generated_gives_generated_and_not_sequenced() -> None:
    assert _base().diff(_base(generated=True)) == [
        "Person(p (f); prb; M, unaffected)     generated: False != True",
        "Person(p (f); prb; M, unaffected) not_sequenced: False != True",
    ]


def test_diff_all_fields_give_nine_messages_in_order() -> None:
    other = _person(
        family_id="g", person_id="q", mom_id="m2", dad_id="d2", sex="F",
        role="sib", status="2", generated=True)

    result = _base().diff(other)

    prefix = "Person(p (f); prb; M, unaffected)"
    assert result == [
        f"{prefix}    family_id: f != g",
        f"{prefix}    person_id: p != q",
        f"{prefix}       mom_id: m != m2",
        f"{prefix}       dad_id: d != d2",
        f"{prefix}          sex: M != F",
        f"{prefix}         role: prb != sib",
        f"{prefix}       status: unaffected != affected",
        f"{prefix}     generated: False != True",
        f"{prefix} not_sequenced: False != True",
    ]


def test_diff_zero_mom_id_equals_none_mom_id() -> None:
    assert _base(mom_id="0").diff(_base(mom_id=None)) == []


def test_diff_absent_role_against_none_role() -> None:
    assert _person().diff(_person(role=None)) == [
        "Person(p (f); None; M, unaffected)         role: None != unknown"]


def test_diff_not_sequenced_string_true_against_bool_true() -> None:
    left = _base(not_sequenced="True")
    right = _base(not_sequenced=True)

    assert left.diff(right) == [
        "Person([N] p (f); prb; M, unaffected) not_sequenced: True != True"]
    assert left != right


def test_diff_not_sequenced_zero_against_absent() -> None:
    assert _base(not_sequenced="0").diff(_base()) == [
        "Person(p (f); prb; M, unaffected) not_sequenced: None != False"]


def test_diff_prefix_is_repr_of_self_and_order_matters() -> None:
    generated = _base(generated=True)
    plain = _base()

    assert generated.diff(plain) == [
        f"{generated!r}     generated: True != False",
        f"{generated!r} not_sequenced: True != False",
    ]
    assert plain.diff(generated) == [
        f"{plain!r}     generated: False != True",
        f"{plain!r} not_sequenced: False != True",
    ]
    assert repr(generated).startswith("Person([G] ")


def test_diff_ignores_sample_id() -> None:
    left = _base(sample_id="s1")
    right = _base(sample_id="s2")

    assert left.diff(right) == []
    assert left == right


@pytest.mark.parametrize("other", [None, "p"])
def test_diff_with_non_person_raises_attribute_error(other: Any) -> None:
    with pytest.raises(AttributeError):
        _base().diff(other)


def _namespace(**overrides: Any) -> SimpleNamespace:
    fields: dict[str, Any] = {
        "family_id": "f",
        "person_id": "p",
        "mom_id": "m",
        "dad_id": "d",
        "sex": Sex.M,
        "role": Role.prb,
        "status": Status.unaffected,
        "generated": False,
        "not_sequenced": False,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def test_diff_with_duck_typed_enum_fields_gives_empty_list() -> None:
    assert _base().diff(_namespace()) == []


def test_diff_with_duck_typed_string_fields_gives_three_messages() -> None:
    other = _namespace(sex="M", role="prb", status="unaffected")

    assert _base().diff(other) == [
        "Person(p (f); prb; M, unaffected)          sex: M != M",
        "Person(p (f); prb; M, unaffected)         role: prb != prb",
        (
            "Person(p (f); prb; M, unaffected)       status: unaffected != "
            "unaffected"
        ),
    ]
