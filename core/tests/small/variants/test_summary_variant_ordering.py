# pylint: disable=C0116
"""Pin ``SummaryVariant.__lt__`` and ``SummaryVariant.__gt__``.

The two methods do not define an order. The tests pin the odd results
as they are: the chromosomes compare as strings, variants on different
chromosomes can be neither smaller nor greater, and an object that is
not a ``SummaryVariant`` gives ``False``.
"""
import operator
from typing import Any

import pytest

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


def test_smaller_position_on_same_chromosome_is_less() -> None:
    first = make_variant("1", 5)
    second = make_variant("1", 10)

    assert (first < second) is True
    assert (first > second) is False


def test_larger_position_on_same_chromosome_is_greater() -> None:
    first = make_variant("1", 10)
    second = make_variant("1", 5)

    assert (first > second) is True
    assert (first < second) is False


def test_equal_positions_are_neither_less_nor_greater() -> None:
    first = make_variant("1", 5, alternative="C")
    second = make_variant("1", 5, alternative="G")

    assert (first < second) is False
    assert (first > second) is False
    assert (first == second) is False


@pytest.mark.parametrize("first_locus,second_locus", [
    (("2", 5), ("1", 10)),
    (("1", 20), ("2", 10)),
])
def test_different_chromosomes_can_be_neither_less_nor_greater(
    first_locus: tuple[str, int], second_locus: tuple[str, int],
) -> None:
    first = make_variant(*first_locus)
    second = make_variant(*second_locus)

    assert (first < second) is False
    assert (first > second) is False


def test_chromosomes_compare_as_strings() -> None:
    chrom_10 = make_variant("10", 5)
    chrom_2 = make_variant("2", 10)

    assert (chrom_10 < chrom_2) is True
    assert (chrom_2 > chrom_10) is True


@pytest.mark.parametrize("other", [5, "x", None])
def test_object_that_is_not_a_variant_gives_false(other: Any) -> None:
    variant = make_variant("1", 5)

    assert operator.lt(variant, other) is False
    assert operator.gt(variant, other) is False


@pytest.mark.parametrize("other", [5, "x", None])
def test_variant_on_the_right_gives_false_and_no_type_error(
    other: Any,
) -> None:
    variant = make_variant("1", 5)

    assert operator.lt(other, variant) is False
    assert operator.gt(other, variant) is False


def test_sorted_does_not_give_the_genomic_order() -> None:
    # The exact result of ``sorted`` depends on the CPython version:
    # 3.12 gives 2:1, 1:3, 1:9 and 3.13 gives 1:3, 2:1, 1:9, because
    # 2:1 and 1:9 are neither smaller nor greater. Pin only what holds
    # in every version.
    variants = [
        make_variant("2", 1),
        make_variant("1", 9),
        make_variant("1", 3),
    ]

    result = [(v.chromosome, v.position) for v in sorted(variants)]

    assert sorted(result) == [("1", 3), ("1", 9), ("2", 1)]
    assert result != [("1", 3), ("1", 9), ("2", 1)]
    assert result.index(("1", 3)) < result.index(("1", 9))
