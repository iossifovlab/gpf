# pylint: disable=C0114,C0116
from typing import Any

import pytest
from gain.utils.regions import Region

from gpf.inmemory_storage.raw_variants import RawFamilyVariants
from gpf.variants.variant import SummaryAllele, SummaryVariant


class RecordingFilter:
    """A filter callable that records its arguments."""

    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[SummaryVariant] = []

    def __call__(self, v: SummaryVariant) -> Any:
        self.calls.append(v)
        return self.result


def make_variant() -> SummaryVariant:
    ref = SummaryAllele(
        "chr1", 10, "A", None, summary_index=0, allele_index=0)
    alt = SummaryAllele(
        "chr1", 10, "A", "T", summary_index=0, allele_index=1)
    return SummaryVariant([ref, alt])


HIT = Region("chr1", 5, 15)
MISS = Region("chr2", 5, 15)


def test_no_keyword_argument_accepts_the_variant() -> None:
    assert RawFamilyVariants.filter_summary_variant(make_variant()) is True


def test_regions_none_skips_the_region_check() -> None:
    assert RawFamilyVariants.filter_summary_variant(
        make_variant(), regions=None) is True


def test_empty_regions_rejects_the_variant() -> None:
    assert RawFamilyVariants.filter_summary_variant(
        make_variant(), regions=[]) is False


def test_region_that_hits_accepts_the_variant() -> None:
    assert RawFamilyVariants.filter_summary_variant(
        make_variant(), regions=[HIT]) is True


def test_region_that_misses_rejects_the_variant() -> None:
    assert RawFamilyVariants.filter_summary_variant(
        make_variant(), regions=[MISS]) is False


@pytest.mark.parametrize(("result", "expected"), [
    (0, False),
    (None, False),
    ("", False),
    ("x", True),
    (1, True),
    (True, True),
])
def test_filter_result_counts_by_truth_value(
    result: Any, expected: bool,
) -> None:
    assert RawFamilyVariants.filter_summary_variant(
        make_variant(), filter=RecordingFilter(result)) is expected


def test_filter_gets_the_summary_variant_object() -> None:
    v = make_variant()
    recording = RecordingFilter(result=True)

    RawFamilyVariants.filter_summary_variant(v, filter=recording)

    assert len(recording.calls) == 1
    assert recording.calls[0] is v


def test_region_miss_returns_before_the_filter_call() -> None:
    recording = RecordingFilter(result=True)

    result = RawFamilyVariants.filter_summary_variant(
        make_variant(), regions=[MISS], filter=recording)

    assert result is False
    assert not recording.calls


def test_region_hit_calls_the_filter_with_the_variant() -> None:
    v = make_variant()
    recording = RecordingFilter(result=False)

    result = RawFamilyVariants.filter_summary_variant(
        v, regions=[HIT], filter=recording)

    assert result is False
    assert len(recording.calls) == 1
    assert recording.calls[0] is v


def test_filter_none_raises_type_error() -> None:
    with pytest.raises(TypeError, match="'NoneType' object is not callable"):
        RawFamilyVariants.filter_summary_variant(make_variant(), filter=None)


@pytest.mark.parametrize("kwargs", [
    {"family_ids": []},
    {"genes": ["g1"]},
    {"real_attr_filter": [("k", (0, 1))]},
])
def test_other_keyword_arguments_are_ignored(kwargs: dict[str, Any]) -> None:
    assert RawFamilyVariants.filter_summary_variant(
        make_variant(), **kwargs) is True
