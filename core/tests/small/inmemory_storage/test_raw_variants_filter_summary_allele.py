# pylint: disable=C0114,C0116,W0621
from io import StringIO
from typing import Any

import pytest

from gpf.inmemory_storage.raw_variants import RawFamilyVariants
from gpf.pedigrees.family import Family
from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants.core import Allele
from gpf.variants.variant import SummaryAllele

from .test_raw_variants_filter_allele import PED1, make_allele
from .test_raw_variants_filter_gene_effects import (
    matched,
    set_old_matched_gene_effects,
)

EFFECT = "missense!g1:missense|g2:synonymous!tx1:g1:missense:p.X"
SUBSTITUTION = 1

filter_summary_allele = RawFamilyVariants.filter_summary_allele


class RecordingMatcher:
    """A variant type matcher that records its argument."""

    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[int] = []

    def __call__(self, a: int, b: int | None = None) -> bool:
        assert b is None
        self.calls.append(a)
        return self.result  # type: ignore[no-any-return]


@pytest.fixture
def trio() -> Family:
    families = FamiliesLoader(StringIO(PED1), ped_sep=",").load()
    return families["f1"]


def make_summary_allele(
    attributes: dict[str, Any] | None = None,
    effect: str | None = EFFECT,
) -> SummaryAllele:
    return SummaryAllele(
        "chr1", 10, "A", "T", summary_index=0, allele_index=1,
        attributes=attributes, effect=effect)


# arguments

def test_non_allele_raises_an_assertion() -> None:
    with pytest.raises(AssertionError):
        filter_summary_allele(object())  # type: ignore[arg-type]


def test_second_positional_argument_raises_a_type_error() -> None:
    # pylint: disable=too-many-function-args
    with pytest.raises(TypeError):
        filter_summary_allele(  # type: ignore[misc]
            make_summary_allele(), ["g1"])


def test_no_keyword_argument_accepts_the_allele() -> None:
    assert filter_summary_allele(make_summary_allele()) is True


def test_unknown_keyword_arguments_change_nothing() -> None:
    allele = make_summary_allele()

    assert filter_summary_allele(allele, foo=1, family_ids=[]) is True


# real_attr_filter and frequency_filter

@pytest.mark.parametrize("name", ["real_attr_filter", "frequency_filter"])
@pytest.mark.parametrize("attributes, expected", [
    ({"k": 1}, True),
    ({"k": 3}, False),
    ({}, False),
])
def test_range_filter_checks_the_attribute(
    name: str, attributes: dict[str, Any], *, expected: bool,
) -> None:
    allele = make_summary_allele(attributes)

    kwargs: dict[str, Any] = {name: [("k", (0, 2))]}

    result = filter_summary_allele(allele, **kwargs)

    assert result is expected


@pytest.mark.parametrize("name", ["real_attr_filter", "frequency_filter"])
def test_empty_range_filter_accepts_the_allele(name: str) -> None:
    allele = make_summary_allele({})

    kwargs: dict[str, Any] = {name: []}

    assert filter_summary_allele(allele, **kwargs) is True


# ultra_rare

@pytest.mark.parametrize("attributes, expected", [
    ({"af_allele_count": 0}, True),
    ({"af_allele_count": 1}, True),
    ({"af_allele_count": 2}, False),
    ({"af_allele_count": None}, True),
    ({}, False),
])
def test_ultra_rare_accepts_null_counts_and_counts_at_most_one(
    attributes: dict[str, Any], *, expected: bool,
) -> None:
    allele = make_summary_allele(attributes)

    assert filter_summary_allele(allele, ultra_rare=True) is expected


def test_ultra_rare_accepts_a_duplication_with_a_null_count() -> None:
    allele = SummaryAllele(
        "chr1", 10, None, end_position=100, allele_index=1,
        allele_type=Allele.Type.large_duplication,
        attributes={"af_allele_count": None})

    assert filter_summary_allele(allele, ultra_rare=True) is True


@pytest.mark.parametrize("ultra_rare", [False, None, 0])
def test_falsy_ultra_rare_skips_the_check(ultra_rare: Any) -> None:
    allele = make_summary_allele({"af_allele_count": 5})

    assert filter_summary_allele(allele, ultra_rare=ultra_rare) is True


# order of the checks

@pytest.mark.parametrize("kwargs", [
    {"real_attr_filter": [("k", (0, 1))]},
    {"frequency_filter": [("k", (0, 1))]},
    {"ultra_rare": True},
])
def test_failed_attribute_check_returns_before_the_gene_check(
    kwargs: dict[str, Any],
) -> None:
    allele = make_summary_allele({"k": 5, "af_allele_count": 5})
    old = set_old_matched_gene_effects(allele)
    matcher = RecordingMatcher(result=True)

    result = filter_summary_allele(
        allele, genes=["g1"], variant_type=matcher, **kwargs)

    assert result is False
    assert matched(allele) == old
    assert not matcher.calls


# gene check

def test_passed_gene_check_sets_matched_gene_effects() -> None:
    allele = make_summary_allele()

    assert filter_summary_allele(allele, genes=["g1"]) is True
    assert matched(allele) == ["g1:missense"]


def test_no_gene_filter_keeps_old_matched_gene_effects() -> None:
    allele = make_summary_allele()
    old = set_old_matched_gene_effects(allele)

    assert filter_summary_allele(allele) is True
    assert matched(allele) == old


def test_family_allele_without_gene_filter_keeps_old_matched_gene_effects(
    trio: Family,
) -> None:
    allele = make_allele(trio, effect=EFFECT)
    old = set_old_matched_gene_effects(allele)

    assert filter_summary_allele(allele) is True
    assert matched(allele) == old


def test_genes_reject_an_allele_without_effects() -> None:
    allele = make_summary_allele(effect=None)

    assert filter_summary_allele(allele, genes=["g1"]) is False


@pytest.mark.parametrize("effect_types, expected", [
    (["missense"], True),
    (["x"], False),
])
def test_effect_types_check_the_effects(
    effect_types: list[str], *, expected: bool,
) -> None:
    allele = make_summary_allele()

    result = filter_summary_allele(allele, effect_types=effect_types)

    assert result is expected


@pytest.mark.parametrize("genes, effect_types", [
    ([], None),
    (None, []),
])
def test_empty_gene_filter_list_rejects_the_allele(
    genes: list[str] | None, effect_types: list[str] | None,
) -> None:
    allele = make_summary_allele()

    result = filter_summary_allele(
        allele, genes=genes, effect_types=effect_types)

    assert result is False


def test_failed_gene_check_returns_before_variant_type() -> None:
    allele = make_summary_allele()
    matcher = RecordingMatcher(result=True)

    result = filter_summary_allele(
        allele, genes=["g3"], variant_type=matcher)

    assert result is False
    assert not matcher.calls


# variant_type

def test_variant_type_gets_the_allele_type_value() -> None:
    allele = make_summary_allele()
    matcher = RecordingMatcher(result=True)

    assert filter_summary_allele(allele, variant_type=matcher) is True
    assert matcher.calls == [SUBSTITUTION]


@pytest.mark.parametrize("value", ["x", 0, False])
def test_variant_type_result_is_returned_as_it_is(value: Any) -> None:
    allele = make_summary_allele()

    result = filter_summary_allele(
        allele, variant_type=RecordingMatcher(result=value))

    assert result is value


def test_variant_type_none_is_skipped() -> None:
    assert filter_summary_allele(
        make_summary_allele(), variant_type=None) is True


def test_passed_gene_check_and_rejecting_variant_type_rejects() -> None:
    allele = make_summary_allele()
    matcher = RecordingMatcher(result=False)

    result = filter_summary_allele(
        allele, genes=["g1"], effect_types=["missense"],
        variant_type=matcher)

    assert result is False
    assert matcher.calls == [SUBSTITUTION]
    assert matched(allele) == ["g1:missense"]
