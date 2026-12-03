# pylint: disable=C0116
"""Pin the output of ``VariantDesc.combine`` for each of its arms."""
import pytest

from gpf.variants.core import Allele
from gpf.variants.variant import VariantDesc


def test_empty_list_raises_index_error() -> None:
    with pytest.raises(IndexError):
        VariantDesc.combine([])


def test_tandem_repeats_give_one_tr_string() -> None:
    descs = [
        VariantDesc(
            Allele.Type.tandem_repeat_ins, 10,
            tr_ref=3, tr_unit="CA", tr_alt=4),
        VariantDesc(
            Allele.Type.tandem_repeat_del, 10,
            tr_ref=9, tr_unit="GG", tr_alt=2),
    ]

    assert VariantDesc.combine(descs) == ["TR(3xCA->4,2)"]


def test_tandem_repeat_alt_none_prints_as_none() -> None:
    descs = [
        VariantDesc(
            Allele.Type.tandem_repeat, 10,
            tr_ref=3, tr_unit="A", tr_alt=None),
        VariantDesc(
            Allele.Type.tandem_repeat, 10,
            tr_ref=3, tr_unit="A", tr_alt=5),
    ]

    assert VariantDesc.combine(descs) == ["TR(3xA->None,5)"]


def test_single_tandem_repeat() -> None:
    descs = [
        VariantDesc(
            Allele.Type.tandem_repeat, 10,
            tr_ref=3, tr_unit="A", tr_alt=4),
    ]

    assert VariantDesc.combine(descs) == ["TR(3xA->4)"]


def test_same_type_keeps_first_ref_and_joins_alts() -> None:
    descs = [
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="C"),
        VariantDesc(Allele.Type.substitution, 10, ref="G", alt="T"),
    ]

    assert VariantDesc.combine(descs) == ["sub(A->C,T)"]


def test_same_type_drops_none_alt() -> None:
    descs = [
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt=None),
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="T"),
    ]

    assert VariantDesc.combine(descs) == ["sub(A->T)"]


def test_same_type_keeps_last_length() -> None:
    descs = [
        VariantDesc(Allele.Type.small_deletion, 10, length=2),
        VariantDesc(Allele.Type.small_deletion, 10, length=5),
    ]

    assert VariantDesc.combine(descs) == ["del(5)"]


def test_same_type_complex_at_different_positions() -> None:
    descs = [
        VariantDesc(Allele.Type.complex, 10, ref="AC", alt="GT"),
        VariantDesc(Allele.Type.complex, 99, ref="CC", alt="TT"),
    ]

    assert VariantDesc.combine(descs) == ["comp(AC->GT,TT)"]


def test_same_type_large_duplication() -> None:
    descs = [
        VariantDesc(Allele.Type.large_duplication, 10, length=100),
        VariantDesc(Allele.Type.large_duplication, 10, length=200),
    ]

    assert VariantDesc.combine(descs) == ["CNV+"]


def test_mixed_types_give_short_form_of_each() -> None:
    descs = [
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="C"),
        VariantDesc(Allele.Type.small_insertion, 10, alt="AC"),
    ]

    assert VariantDesc.combine(descs) == ["sub(A->C)", "ins(AC)"]


def test_mixed_group_with_tandem_repeat_drops_tr_fields() -> None:
    descs = [
        VariantDesc(
            Allele.Type.tandem_repeat_ins, 10,
            tr_ref=3, tr_unit="A", tr_alt=5, alt="AA"),
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="C"),
    ]

    assert VariantDesc.combine(descs) == ["ins(AA)", "sub(A->C)"]


@pytest.mark.parametrize("descs", [
    [VariantDesc(Allele.Type.position, 10)],
    [
        VariantDesc(Allele.Type.position, 10),
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="C"),
    ],
])
def test_position_description_raises_value_error(
    descs: list[VariantDesc],
) -> None:
    with pytest.raises(
            ValueError, match=r"unexpected variant type: Type\.position"):
        VariantDesc.combine(descs)
