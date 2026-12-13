# pylint: disable=C0116
"""Order variants by natural chromosome name, then position."""
import operator
from collections.abc import Callable
from typing import Any

import pytest

from gpf.pedigrees.family import Family
from gpf.variants.family_variant import FamilyVariant
from gpf.variants.variant import SummaryVariant, SummaryVariantFactory


def make_variant(
    chrom: str, position: int, alternative: str = "C",
) -> SummaryVariant:
    return SummaryVariantFactory.summary_variant_from_records([{
        "chrom": chrom,
        "position": position,
        "reference": "A",
        "alternative": alternative,
        "summary_index": 0,
        "allele_index": 1,
    }])


def make_family_variant(
    chrom: str, position: int, alternative: str = "C",
) -> FamilyVariant:
    return FamilyVariant(
        make_variant(chrom, position, alternative), Family("f"),
    )


@pytest.mark.parametrize("make", [make_variant, make_family_variant])
def test_smaller_position_on_same_chromosome_is_less(
    make: Callable[[str, int], SummaryVariant],
) -> None:
    first = make("1", 5)
    second = make("1", 10)

    assert (first < second) is True
    assert (first > second) is False


@pytest.mark.parametrize("make", [make_variant, make_family_variant])
def test_larger_position_on_same_chromosome_is_greater(
    make: Callable[[str, int], SummaryVariant],
) -> None:
    first = make("1", 10)
    second = make("1", 5)

    assert (first > second) is True
    assert (first < second) is False


def test_equal_positions_are_neither_less_nor_greater() -> None:
    first = make_variant("1", 5, alternative="C")
    second = make_variant("1", 5, alternative="G")

    assert (first < second) is False
    assert (first > second) is False
    assert (first == second) is False


@pytest.mark.parametrize("make", [make_variant, make_family_variant])
@pytest.mark.parametrize("first_locus,second_locus", [
    (("1", 20), ("2", 10)),
    (("chr2", 900), ("chr10", 10)),
    (("2", 900), ("10", 10)),
    (("10", 900), ("X", 10)),
    (("chr02", 900), ("chr2", 10)),
    (("Chr2", 900), ("chr2", 10)),
    (("chr2part9", 900), ("chr2part10", 10)),
    (("chr10", 900), ("chr٢", 10)),
])
def test_chromosomes_use_natural_order_before_position(
    first_locus: tuple[str, int], second_locus: tuple[str, int],
    make: Callable[[str, int], SummaryVariant],
) -> None:
    first = make(*first_locus)
    second = make(*second_locus)

    assert (first < second) is True
    assert (first > second) is False
    assert (second > first) is True
    assert (second < first) is False


@pytest.mark.parametrize("other", [5, "x", None])
def test_unrelated_types_use_python_comparison_protocol(other: Any) -> None:
    variant = make_variant("1", 5)

    assert variant.__lt__(other) is NotImplemented
    assert variant.__gt__(other) is NotImplemented
    with pytest.raises(TypeError):
        operator.lt(variant, other)
    with pytest.raises(TypeError):
        operator.gt(variant, other)
    with pytest.raises(TypeError):
        operator.lt(other, variant)
    with pytest.raises(TypeError):
        operator.gt(other, variant)


@pytest.mark.parametrize("make", [make_variant, make_family_variant])
def test_sorted_uses_natural_chromosomes_then_positions(
    make: Callable[[str, int], SummaryVariant],
) -> None:
    variants = [
        make("chr10", 10),
        make("chr2", 900),
        make("X", 1),
        make("10", 1),
        make("2", 9),
        make("chr02", 999),
        make("2", 3),
    ]

    result = [(v.chromosome, v.position) for v in sorted(variants)]

    assert result == [
        ("2", 3), ("2", 9), ("10", 1), ("X", 1),
        ("chr02", 999), ("chr2", 900), ("chr10", 10),
    ]


def test_chromosome_assignment_updates_summary_and_family_order() -> None:
    summary = make_variant("chr2", 900)
    family = FamilyVariant(summary, Family("f"))
    other = make_variant("chr10", 10)
    assert summary < other
    assert family < other
    assert other > summary
    assert other > family

    summary.chrom = "chr11"

    assert summary > other
    assert family > other
    assert other < summary
    assert other < family
    assert not summary < other
    assert not family < other
