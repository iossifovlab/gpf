# pylint: disable=C0114,C0116,protected-access
from types import SimpleNamespace
from typing import Any

import pytest
from gain.utils.regions import Region

from gpf.inmemory_storage.raw_variants import RawFamilyVariants
from gpf.variants.variant import SummaryAllele, SummaryVariant


def make_variant(
    chrom: str = "chr1", position: int = 10, end_position: int = 20,
) -> SummaryVariant:
    """Build a deletion that covers [position, end_position]."""
    length = end_position - position + 1
    reference = "A" * length
    ref_allele = SummaryAllele(
        chrom, position, reference, None,
        summary_index=0, allele_index=0)
    alt_allele = SummaryAllele(
        chrom, position, reference, "A",
        summary_index=0, allele_index=1, end_position=end_position)
    return SummaryVariant([ref_allele, alt_allele])


def filter_regions(v: Any, regions: list[Region]) -> bool:
    return RawFamilyVariants.filter_regions(v, regions)


def test_variant_spans_position_to_end_position() -> None:
    v = make_variant()

    assert (v.position, v.end_position) == (10, 20)


def test_empty_region_list_rejects_the_variant() -> None:
    assert filter_regions(make_variant(), []) is False


def test_region_on_another_chromosome_is_skipped() -> None:
    assert filter_regions(make_variant(), [Region("chr2")]) is False


def test_chromosome_check_compares_the_strings_exactly() -> None:
    assert filter_regions(make_variant(), [Region("1")]) is False


def test_region_without_bounds_accepts_the_chromosome() -> None:
    assert filter_regions(make_variant(), [Region("chr1")]) is True


@pytest.mark.parametrize("stop, expected", [
    (9, False),
    (10, True),
    (15, True),
])
def test_region_with_only_stop_compares_the_position(
    stop: int, *, expected: bool,
) -> None:
    region = Region("chr1", None, stop)

    assert filter_regions(make_variant(), [region]) is expected


@pytest.mark.parametrize("start, expected", [
    (21, False),
    (20, True),
    (15, True),
    (1, True),
])
def test_region_with_only_start_compares_the_end_position(
    start: int, *, expected: bool,
) -> None:
    region = Region("chr1", start, None)

    assert filter_regions(make_variant(), [region]) is expected


@pytest.mark.parametrize("start, stop, expected", [
    (1, 9, False),
    (21, 30, False),
    (1, 10, True),
    (10, 10, True),
    (5, 12, True),
    (15, 25, True),
    (20, 30, True),
    (12, 18, True),
    (10, 20, True),
    (1, 100, True),
])
def test_region_with_both_bounds_overlaps_inclusively(
    start: int, stop: int, *, expected: bool,
) -> None:
    region = Region("chr1", start, stop)

    assert filter_regions(make_variant(), [region]) is expected


def test_region_inside_a_single_position_variant() -> None:
    v = make_variant(position=10, end_position=10)

    assert filter_regions(v, [Region("chr1", 10, 10)]) is True
    assert filter_regions(v, [Region("chr1", 11, 12)]) is False


def test_regions_after_a_non_matching_region_are_checked() -> None:
    regions = [
        Region("chr2", 1, 100),
        Region("chr1", 1, 5),
        Region("chr1", None, 5),
        Region("chr1", 25, None),
        Region("chr1", 18, 30),
    ]

    assert filter_regions(make_variant(), regions) is True


def test_no_matching_region_falls_through_to_false() -> None:
    regions = [
        Region("chr2", 1, 100),
        Region("chr1", 1, 5),
        Region("chr1", None, 5),
        Region("chr1", 25, None),
    ]

    assert filter_regions(make_variant(), regions) is False


def test_missing_end_position_uses_the_position() -> None:
    v = SimpleNamespace(chromosome="chr1", position=10, end_position=None)

    assert filter_regions(v, [Region("chr1", 11, None)]) is False
    assert filter_regions(v, [Region("chr1", 10, None)]) is True
    assert filter_regions(v, [Region("chr1", 11, 20)]) is False


def test_missing_position_raises_an_assertion() -> None:
    v = SimpleNamespace(chromosome="chr1", position=None, end_position=None)

    with pytest.raises(AssertionError):
        filter_regions(v, [Region("chr1")])


def test_region_with_start_after_stop_raises_an_assertion() -> None:
    region = Region("chr1", 1, 30)
    region._start = 30
    region._stop = 1

    with pytest.raises(AssertionError):
        filter_regions(make_variant(), [region])
