# pylint: disable=C0116
"""Pin the output of ``VariantDesc.combine`` for each of its arms."""
import pytest

from gpf.variants.core import Allele
from gpf.variants.variant import VariantDesc, vcf2cshl


def test_empty_input_has_no_descriptions() -> None:
    result = VariantDesc.combine([])

    assert result == []


@pytest.mark.parametrize(
    "variant_type,position,tr_ref,tr_unit,tr_alt,expected",
    [
        (Allele.Type.tandem_repeat_ins, 10, 3, "A", 5, ["TR(3xA->4,5)"]),
        (Allele.Type.tandem_repeat_ins, 11, 3, "A", 5,
         ["TR(3xA->4)", "TR(3xA->5)"]),
        (Allele.Type.tandem_repeat_ins, 10, 4, "A", 5,
         ["TR(3xA->4)", "TR(4xA->5)"]),
        (Allele.Type.tandem_repeat_ins, 10, 3, "C", 5,
         ["TR(3xA->4)", "TR(3xC->5)"]),
        (Allele.Type.tandem_repeat_del, 10, 3, "A", 2,
         ["TR(3xA->4)", "TR(3xA->2)"]),
    ],
)
def test_tandem_repeats_group_only_with_shared_details(
    variant_type: Allele.Type, position: int, tr_ref: int, tr_unit: str,
    tr_alt: int, expected: list[str],
) -> None:
    descs = [
        VariantDesc(
            Allele.Type.tandem_repeat_ins, 10,
            tr_ref=3, tr_unit="A", tr_alt=4),
        VariantDesc(
            variant_type, position, tr_ref=tr_ref, tr_unit=tr_unit,
            tr_alt=tr_alt),
    ]

    result = VariantDesc.combine(descs)

    assert result == expected


@pytest.mark.parametrize("alternate_count,expected", [
    (5, "TR(3xA->5)"),
    (None, "TR(3xA->?)"),
    (0, "TR(3xA->0)"),
])
def test_tandem_repeat_group_preserves_known_alternate_counts(
    alternate_count: int | None, expected: str,
) -> None:
    descs = [
        VariantDesc(
            Allele.Type.tandem_repeat, 10,
            tr_ref=3, tr_unit="A", tr_alt=None),
        VariantDesc(
            Allele.Type.tandem_repeat, 10,
            tr_ref=3, tr_unit="A", tr_alt=alternate_count),
    ]

    result = VariantDesc.combine(descs)

    assert result == [expected]


def test_single_tandem_repeat() -> None:
    descs = [
        VariantDesc(
            Allele.Type.tandem_repeat, 10,
            tr_ref=3, tr_unit="A", tr_alt=4),
    ]

    assert VariantDesc.combine(descs) == ["TR(3xA->4)"]


@pytest.mark.parametrize("position,ref,expected", [
    (10, "A", ["sub(A->C,T)"]),
    (10, "G", ["sub(A->C)", "sub(G->T)"]),
    (11, "A", ["sub(A->C)", "sub(A->T)"]),
])
def test_substitutions_group_only_with_shared_position_and_reference(
    position: int, ref: str, expected: list[str],
) -> None:
    descs = [
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="C"),
        VariantDesc(Allele.Type.substitution, position, ref=ref, alt="T"),
    ]

    result = VariantDesc.combine(descs)

    assert result == expected


def test_substitutions_stay_separate_when_only_a_subset_matches() -> None:
    descs = [
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="C"),
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="T"),
        VariantDesc(Allele.Type.substitution, 11, ref="A", alt="G"),
    ]

    result = VariantDesc.combine(descs)

    assert result == ["sub(A->C)", "sub(A->T)", "sub(A->G)"]


def test_same_type_drops_none_alt() -> None:
    descs = [
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt=None),
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="T"),
    ]

    assert VariantDesc.combine(descs) == ["sub(A->T)"]


def test_insertions_of_different_lengths_at_same_position_group() -> None:
    descs = [vcf2cshl(42, "A", "AC"), vcf2cshl(42, "A", "ACG")]

    result = VariantDesc.combine(descs)

    assert result == ["ins(C,CG)"]


def test_insertions_at_different_positions_stay_separate() -> None:
    descs = [vcf2cshl(42, "A", "AC"), vcf2cshl(43, "A", "ACG")]

    result = VariantDesc.combine(descs)

    assert result == ["ins(C)", "ins(CG)"]


def test_deletions_with_different_lengths_stay_separate() -> None:
    descs = [
        VariantDesc(Allele.Type.small_deletion, 10, length=2),
        VariantDesc(Allele.Type.small_deletion, 10, length=5),
    ]

    result = VariantDesc.combine(descs)

    assert result == ["del(2)", "del(5)"]


def test_complex_alleles_with_different_alternate_lengths_group() -> None:
    descs = [vcf2cshl(42, "AC", "G"), vcf2cshl(42, "AC", "GTT")]

    result = VariantDesc.combine(descs)

    assert result == ["comp(AC->G,GTT)"]


def test_complex_alleles_at_different_positions_stay_separate() -> None:
    descs = [
        VariantDesc(Allele.Type.complex, 10, ref="AC", alt="GT"),
        VariantDesc(Allele.Type.complex, 99, ref="CC", alt="TT"),
    ]

    result = VariantDesc.combine(descs)

    assert result == ["comp(AC->GT)", "comp(CC->TT)"]


def test_duplications_with_different_end_positions_stay_separate() -> None:
    descs = [
        VariantDesc(Allele.Type.large_duplication, 10, end_position=110),
        VariantDesc(Allele.Type.large_duplication, 10, end_position=210),
    ]

    result = VariantDesc.combine(descs)

    assert result == ["CNV+", "CNV+"]


def test_mixed_substitution_and_insertion_stay_separate() -> None:
    descs = [
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="C"),
        VariantDesc(Allele.Type.small_insertion, 10, alt="AC"),
    ]

    assert VariantDesc.combine(descs) == ["sub(A->C)", "ins(AC)"]


@pytest.mark.parametrize("repeat_first,expected", [
    (True, ["TR(3xA->5)", "sub(A->C)"]),
    (False, ["sub(A->C)", "TR(3xA->5)"]),
])
def test_mixed_group_keeps_full_repeat_description_in_input_order(
    repeat_first: bool, expected: list[str],
) -> None:
    repeat = VariantDesc(
        Allele.Type.tandem_repeat_ins, 10,
        tr_ref=3, tr_unit="A", tr_alt=5, alt="AA")
    substitution = VariantDesc(Allele.Type.substitution, 10, ref="A", alt="C")
    descs = [repeat, substitution] if repeat_first else [substitution, repeat]

    result = VariantDesc.combine(descs)

    assert result == expected


@pytest.mark.parametrize("descs,expected", [
    ([VariantDesc(Allele.Type.position, 10)], ["position"]),
    ([
        VariantDesc(Allele.Type.position, 10),
        VariantDesc(Allele.Type.substitution, 10, ref="A", alt="C"),
    ], ["position", "sub(A->C)"]),
])
def test_position_description_is_preserved(
    descs: list[VariantDesc], expected: list[str],
) -> None:
    result = VariantDesc.combine(descs)

    assert result == expected
