# pylint: disable=C0114,C0116
from typing import Any

import pytest
from lark.exceptions import VisitError
from pytest_mock import MockerFixture

from gpf.inmemory_storage.raw_variants import RawFamilyVariants
from gpf.query_variants.attribute_queries import QUERY_PARSER
from gpf.variants.variant import SummaryAllele, SummaryVariant

build = RawFamilyVariants.summary_variant_filter_function


def make_variant(
    *alt_attributes: dict[str, Any] | None,
    ref_attributes: dict[str, Any] | None = None,
    position: int = 10,
    reference: str = "A",
    alternative: str = "T",
) -> SummaryVariant:
    """Build a variant on chr1 with a reference and one or more alts."""
    if not alt_attributes:
        alt_attributes = (None,)
    ref = SummaryAllele(
        "chr1", position, reference, None, summary_index=0, allele_index=0,
        attributes=ref_attributes)
    alts = [
        SummaryAllele(
            "chr1", position, reference, alternative,
            summary_index=0, allele_index=index, attributes=attributes)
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


def test_allele_filter_override_receives_default_variant_type() -> None:
    class InspectingRawFamilyVariants(RawFamilyVariants):
        @classmethod
        def filter_summary_allele(
            cls, allele: SummaryAllele, **kwargs: Any,
        ) -> bool:
            assert kwargs["variant_type"] is None
            return super().filter_summary_allele(allele, **kwargs)

    sv = make_variant()

    result = InspectingRawFamilyVariants.summary_variant_filter_function()(sv)

    assert result is sv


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


def test_variant_type_builds_one_matcher_per_query(
    mocker: MockerFixture,
) -> None:
    parse_query = mocker.spy(QUERY_PARSER, "parse")
    first_query = build(variant_type="sub")
    first_substitution = make_variant(position=10)
    deletion = make_variant(position=20, reference="AT", alternative="A")
    second_substitution = make_variant(position=30)
    variants = [first_substitution, deletion, second_substitution]

    results = [first_query(variant) for variant in variants]

    assert results == [first_substitution, None, second_substitution]
    assert [matched_indexes(variant) for variant in variants] == [[1], [], [1]]
    parse_query.assert_called_once_with("sub")

    next_substitution = make_variant()
    second_result = build(variant_type="sub")(next_substitution)

    assert second_result is next_substitution
    assert matched_indexes(next_substitution) == [1]
    assert parse_query.call_count == 2
    parse_query.assert_called_with("sub")


def test_invalid_variant_type_is_deferred_until_a_candidate_passes() -> None:
    seen: set[str] = set()
    rejected = make_variant()
    accepted = make_variant(position=20)
    filter_func = build(
        seen=seen, variant_type="bogus", filter=lambda v: v is accepted)

    assert filter_func(rejected) is None
    assert seen == {rejected.svuid}
    with pytest.raises(VisitError):
        filter_func(accepted)
    assert seen == {rejected.svuid, accepted.svuid}
    assert filter_func(accepted) is None


# unknown keyword arguments

def test_unknown_keyword_arguments_change_nothing() -> None:
    sv = make_variant()

    assert build(family_ids=["f9"], foo=1)(sv) is sv
    assert matched_indexes(sv) == [1]
