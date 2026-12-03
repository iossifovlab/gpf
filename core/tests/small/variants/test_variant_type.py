# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pytest

from gpf.variants.core import Allele


@pytest.mark.parametrize(
    "allele_type",
    [
        Allele.Type.small_insertion,
        Allele.Type.small_deletion,
        Allele.Type.tandem_repeat_del,
        Allele.Type.tandem_repeat_ins,
    ])
def test_is_indel(allele_type: Allele.Type) -> None:
    assert allele_type & Allele.Type.indel


_TANDEM_REPEAT_NAMES = {
    "tandem_repeat",
    "tandem_repeat_ins",
    "tandem_repeat_del",
}


@pytest.mark.parametrize(
    "allele_type", list(Allele.Type), ids=lambda t: t.name)
def test_is_tr_is_true_only_for_tandem_repeat_members(
    allele_type: Allele.Type,
) -> None:
    expected = allele_type.name in _TANDEM_REPEAT_NAMES

    result = Allele.Type.is_tr(allele_type)

    assert result is expected


def test_is_tr_returns_false_for_none() -> None:
    # `is_tr` is annotated `vt: Allele.Type`, but its body handles None.
    # The ignore lets the test pass None on purpose to pin that branch.
    assert Allele.Type.is_tr(None) is False  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "value",
    [64, 66, "tandem_repeat"],
    ids=["int-64", "int-66", "str"])
def test_is_tr_returns_false_for_values_that_are_not_members(
    value: object,
) -> None:
    # `is_tr` is annotated `vt: Allele.Type`, but its body rejects other
    # types. The ignore lets the test pass a non-member on purpose.
    assert Allele.Type.is_tr(value) is False  # type: ignore[arg-type]


def test_is_tr_can_be_called_on_a_member() -> None:
    member = Allele.Type.substitution

    result = member.is_tr(Allele.Type.tandem_repeat_del)

    assert result is True
