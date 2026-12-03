# pylint: disable=C0114,C0116
from typing import Any

import pytest
from lark.exceptions import VisitError

from gpf.inmemory_storage.raw_variants import RawFamilyVariants
from gpf.variants.variant import SummaryAllele, SummaryVariant

build = RawFamilyVariants.summary_variant_filter_function


def make_variant(
    *alt_attributes: dict[str, Any] | None,
    ref_attributes: dict[str, Any] | None = None,
) -> SummaryVariant:
    """Build a variant at chr1:10 with a reference and one or more alts."""
    if not alt_attributes:
        alt_attributes = (None,)
    ref = SummaryAllele(
        "chr1", 10, "A", None, summary_index=0, allele_index=0,
        attributes=ref_attributes)
    alts = [
        SummaryAllele(
            "chr1", 10, "A", "T", summary_index=0, allele_index=index,
            attributes=attributes)
        for index, attributes in enumerate(alt_attributes, start=1)
    ]
    return SummaryVariant([ref, *alts])


def matched_indexes(sv: SummaryVariant) -> list[int]:
    return [allele.allele_index for allele in sv.matched_alleles]


# no filter

def test_no_keyword_argument_returns_the_variant_with_the_alt() -> None:
    sv = make_variant()

    assert build()(sv) is sv
    assert matched_indexes(sv) == [1]


def test_none_variant_returns_none() -> None:
    assert build()(None) is None  # type: ignore[arg-type]


# seen

def test_second_call_with_the_same_variant_returns_none() -> None:
    filter_func = build()
    sv = make_variant()
    filter_func(sv)

    assert filter_func(sv) is None


def test_new_variant_with_the_same_svuid_returns_none() -> None:
    filter_func = build()
    filter_func(make_variant())

    assert filter_func(make_variant()) is None


def test_seen_of_the_caller_gets_the_svuid() -> None:
    seen: set[str] = set()
    sv = make_variant()

    build(seen=seen)(sv)

    assert seen == {sv.svuid}
    assert build(seen=seen)(make_variant()) is None


def test_variant_rejected_by_an_allele_filter_stays_seen() -> None:
    seen: set[str] = set()
    filter_func = build(seen=seen, real_attr_filter=[("k", (0, 1))])

    assert filter_func(make_variant({"k": 5}, ref_attributes={"k": 5})) \
        is None
    assert filter_func(make_variant({"k": 0}, ref_attributes={"k": 0})) \
        is None


def test_variant_rejected_by_a_region_stays_seen() -> None:
    seen: set[str] = set()
    sv = make_variant()

    assert build(seen=seen, regions=[])(sv) is None
    assert seen == {sv.svuid}


# reference allele

def test_return_reference_matches_the_reference_too() -> None:
    sv = make_variant()

    assert build(return_reference=True)(sv) is sv
    assert matched_indexes(sv) == [0, 1]


# summary variant filters

def test_empty_regions_reject_the_variant() -> None:
    assert build(regions=[])(make_variant()) is None


def test_rejecting_filter_returns_none() -> None:
    sv = make_variant()

    assert build(filter=lambda _v: False)(sv) is None
    assert sv.matched_alleles == []


def test_raising_filter_passes_its_error_on() -> None:
    def raising(_v: SummaryVariant) -> bool:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        build(filter=raising)(make_variant())


# allele filters

def test_no_matched_allele_returns_none() -> None:
    sv = make_variant({"k": 5}, ref_attributes={"k": 5})

    assert build(real_attr_filter=[("k", (0, 1))])(sv) is None
    assert sv.matched_alleles == []


def test_only_the_reference_matches_without_return_reference() -> None:
    sv = make_variant({"k": 9}, ref_attributes={"k": 0})

    assert build(real_attr_filter=[("k", (0, 1))])(sv) is None


def test_only_the_reference_matches_with_return_reference() -> None:
    sv = make_variant({"k": 9}, ref_attributes={"k": 0})

    result = build(
        real_attr_filter=[("k", (0, 1))], return_reference=True)(sv)

    assert result is sv
    assert matched_indexes(sv) == [0]


def test_missing_attribute_with_return_reference_returns_none() -> None:
    sv = make_variant()

    result = build(
        real_attr_filter=[("k", (0, 1))], return_reference=True)(sv)

    assert result is None


def test_each_matched_alt_index_is_kept() -> None:
    sv = make_variant({"k": 0}, {"k": 9}, {"k": 1})

    assert build(real_attr_filter=[("k", (0, 1))])(sv) is sv
    assert matched_indexes(sv) == [1, 3]


# variant_type

@pytest.mark.parametrize("variant_type, matches", [
    ("sub", True),
    ("del", False),
])
def test_variant_type_matches_the_allele_type(
    variant_type: str, *, matches: bool,
) -> None:
    sv = make_variant()

    result = build(variant_type=variant_type)(sv)

    assert (result is sv) is matches


def test_variant_type_is_restored_after_each_variant() -> None:
    filter_func = build(variant_type="sub")
    first = make_variant()
    second = SummaryVariant([
        SummaryAllele("chr1", 20, "A", None, allele_index=0),
        SummaryAllele("chr1", 20, "A", "T", allele_index=1),
    ])

    assert filter_func(first) is first
    assert filter_func(second) is second


def test_bogus_variant_type_raises_after_the_svuid_is_seen() -> None:
    seen: set[str] = set()
    sv = make_variant()

    with pytest.raises(VisitError):
        build(seen=seen, variant_type="bogus")(sv)
    assert seen == {sv.svuid}


# unknown keyword arguments

def test_unknown_keyword_arguments_change_nothing() -> None:
    sv = make_variant()

    assert build(family_ids=["f9"], foo=1)(sv) is sv
    assert matched_indexes(sv) == [1]
