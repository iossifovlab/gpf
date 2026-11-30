# pylint: disable=C0114,C0116,W0621,protected-access
import logging
from io import StringIO
from typing import Any

import numpy as np
import pytest
from gain.utils.regions import Region
from lark.exceptions import VisitError

from gpf.inmemory_storage.raw_variants import RawFamilyVariants
from gpf.pedigrees.family import Family
from gpf.pedigrees.loader import FamiliesLoader
from gpf.utils.variant_utils import GenotypeType
from gpf.variants.family_variant import FamilyAllele, FamilyVariant
from gpf.variants.variant import SummaryAllele, SummaryVariant

LOGGER = "gpf.inmemory_storage.raw_variants"

# Members in column order: d1 (dad), m1 (mom), p1 (prb).
PED1 = """
familyId,    personId,    dadId,    momId,    sex,   status,    role
f1,          d1,          0,        0,        1,     1,         dad
f1,          m1,          0,        0,        2,     1,         mom
f1,          p1,          d1,       m1,       1,     2,         prb
"""

# p1 carries a de novo alt allele, the parents are reference.
DENOVO_IN_PRB = np.array([[0, 0, 0], [0, 0, 1]], dtype=GenotypeType)
# Nobody carries the alt allele.
ALL_REFERENCE = np.array([[0, 0, 0], [0, 0, 0]], dtype=GenotypeType)
# The genotype of each member is unknown.
ALL_UNKNOWN = np.array([[-1, -1, -1], [-1, -1, -1]], dtype=GenotypeType)

EFFECT_G1_MISSENSE = "missense!g1:missense!tx1:g1:missense:p.X"


@pytest.fixture
def trio() -> Family:
    families = FamiliesLoader(StringIO(PED1), ped_sep=",").load()
    return families["f1"]


def make_variant(
    family: Family,
    genotype: np.ndarray = DENOVO_IN_PRB, *,
    chrom: str = "chr1",
    position: int = 10,
    effect: str | None = None,
) -> FamilyVariant:
    summary_variant = SummaryVariant([
        SummaryAllele(
            chrom, position, "A", None,
            summary_index=0, allele_index=0),
        SummaryAllele(
            chrom, position, "A", "T",
            summary_index=0, allele_index=1, effect=effect),
    ])
    return FamilyVariant(
        summary_variant, family, genotype=genotype, best_state=None)


def run_filter(v: FamilyVariant | None, **kwargs: Any) -> Any:
    filter_func = RawFamilyVariants.family_variant_filter_function(**kwargs)
    return filter_func(v)  # type: ignore[arg-type]


def matched_indexes(v: FamilyVariant) -> list[int]:
    return [a.allele_index for a in v.matched_alleles]


# outer part

def test_default_filter_returns_the_same_variant(trio: Family) -> None:
    v = make_variant(trio)

    assert run_filter(v) is v


def test_default_filter_matches_only_the_alt_allele(trio: Family) -> None:
    v = make_variant(trio)

    run_filter(v)

    assert matched_indexes(v) == [1]


def test_return_reference_matches_the_reference_allele(
    trio: Family,
) -> None:
    v = make_variant(trio)

    run_filter(v, return_reference=True)

    assert matched_indexes(v) == [0, 1]


def test_return_reference_of_none_skips_the_reference_allele(
    trio: Family,
) -> None:
    v = make_variant(trio)

    run_filter(v, return_reference=None)

    assert matched_indexes(v) == [1]


@pytest.mark.parametrize("name", [
    "inheritance", "variant_type", "roles", "sexes", "affected_statuses",
])
def test_invalid_query_raises_from_the_outer_function(name: str) -> None:
    kwargs: dict[str, Any] = {name: "no_such_value_xyz"}

    with pytest.raises(VisitError):
        RawFamilyVariants.family_variant_filter_function(**kwargs)


# seen

def test_none_variant_returns_none() -> None:
    assert run_filter(None) is None


def test_second_call_with_the_same_variant_returns_none(
    trio: Family,
) -> None:
    v = make_variant(trio)
    filter_func = RawFamilyVariants.family_variant_filter_function()

    assert filter_func(v) is v
    assert filter_func(v) is None


def test_rejected_variant_stays_seen(trio: Family) -> None:
    unknown = make_variant(trio, ALL_UNKNOWN)
    reference = make_variant(trio, ALL_REFERENCE)
    assert unknown.fvuid == reference.fvuid
    filter_func = RawFamilyVariants.family_variant_filter_function(
        return_reference=True)

    assert filter_func(unknown) is None
    assert filter_func(reference) is None


def test_reference_variant_alone_passes_the_seen_check(
    trio: Family,
) -> None:
    reference = make_variant(trio, ALL_REFERENCE)

    assert run_filter(reference, return_reference=True) is reference


def test_each_call_of_the_outer_function_has_a_new_seen_set(
    trio: Family,
) -> None:
    v = make_variant(trio)

    assert run_filter(v) is v
    assert run_filter(v) is v


# unknown

def test_unknown_variant_is_rejected_with_an_error_log(
    trio: Family, caplog: pytest.LogCaptureFixture,
) -> None:
    v = make_variant(trio, ALL_UNKNOWN)

    with caplog.at_level(logging.INFO, logger=LOGGER):
        result = run_filter(v)

    assert result is None
    assert [r.levelno for r in caplog.records] == [logging.ERROR]
    assert caplog.records[0].message.startswith(
        "unknown variants selected but not requested")


def test_return_unknown_lets_the_unknown_variant_through(
    trio: Family,
) -> None:
    v = make_variant(trio, ALL_UNKNOWN)

    assert run_filter(v, return_unknown=True, return_reference=True) is v
    assert matched_indexes(v) == [0]


def test_unknown_variant_keeps_only_the_reference_allele(
    trio: Family, caplog: pytest.LogCaptureFixture,
) -> None:
    v = make_variant(trio, ALL_UNKNOWN)

    with caplog.at_level(logging.INFO, logger=LOGGER):
        result = run_filter(v, return_unknown=True)

    assert result is None
    assert [r.levelno for r in caplog.records] == [logging.INFO]
    assert caplog.records[0].message.startswith(
        "no matched alleles for family variant")


# filter_family_variant

def test_region_that_misses_rejects_with_an_info_log(
    trio: Family, caplog: pytest.LogCaptureFixture,
) -> None:
    v = make_variant(trio)

    with caplog.at_level(logging.INFO, logger=LOGGER):
        result = run_filter(v, regions=[Region("chr2", 1, 100)])

    assert result is None
    assert [r.levelno for r in caplog.records] == [logging.INFO]
    assert caplog.records[0].message.startswith(
        "family variants selected but not requested")


def test_region_that_hits_accepts(trio: Family) -> None:
    v = make_variant(trio)

    assert run_filter(
        v, regions=[Region("chr2", 1, 10), Region("chr1", 1, 200)]) is v


def test_empty_regions_reject_each_variant(trio: Family) -> None:
    assert run_filter(make_variant(trio), regions=[]) is None


def test_empty_family_ids_reject_each_variant(trio: Family) -> None:
    assert run_filter(make_variant(trio), family_ids=[]) is None


def test_family_ids_of_the_family_accept(trio: Family) -> None:
    v = make_variant(trio)

    assert run_filter(v, family_ids=["f1"]) is v
    assert run_filter(v, family_ids=["f2"]) is None


# matchers

@pytest.mark.parametrize("inheritance, accepted", [
    ("denovo", True),
    ("mendelian", False),
    (["denovo"], True),
    (["denovo", "mendelian"], False),
    ([], True),
])
def test_inheritance_matchers(
    trio: Family, inheritance: Any, *, accepted: bool,
) -> None:
    v = make_variant(trio)

    assert (run_filter(v, inheritance=inheritance) is v) is accepted


@pytest.mark.parametrize("variant_type, accepted", [
    ("sub", True),
    ("del", False),
])
def test_variant_type_matcher(
    trio: Family, variant_type: str, *, accepted: bool,
) -> None:
    v = make_variant(trio)

    assert (run_filter(v, variant_type=variant_type) is v) is accepted


@pytest.mark.parametrize("roles, accepted", [
    ("prb", True),
    ("dad", False),
])
def test_roles_matcher(trio: Family, roles: str, *, accepted: bool) -> None:
    v = make_variant(trio)

    assert (run_filter(v, roles=roles) is v) is accepted


@pytest.mark.parametrize("sexes, accepted", [
    ("male", True),
    ("M", True),
    ("female", False),
])
def test_sexes_matcher(trio: Family, sexes: str, *, accepted: bool) -> None:
    v = make_variant(trio)

    assert (run_filter(v, sexes=sexes) is v) is accepted


@pytest.mark.parametrize("statuses, accepted", [
    ("affected", True),
    ("unaffected", False),
])
def test_affected_statuses_matcher(
    trio: Family, statuses: str, *, accepted: bool,
) -> None:
    v = make_variant(trio)

    assert (run_filter(v, affected_statuses=statuses) is v) is accepted


@pytest.mark.parametrize("person_ids, accepted", [
    (["p1"], True),
    (["d1", "m1"], False),
])
def test_person_ids_reach_filter_allele(
    trio: Family, person_ids: list[str], *, accepted: bool,
) -> None:
    v = make_variant(trio)

    assert (run_filter(v, person_ids=person_ids) is v) is accepted


@pytest.mark.parametrize("kwargs, accepted", [
    ({"real_attr_filter": [("score", (None, None))]}, False),
    ({"frequency_filter": [("af", (None, 1.0))]}, False),
    ({"ultra_rare": True}, False),
    ({"ultra_rare": False}, True),
])
def test_attribute_filters_reach_filter_allele(
    trio: Family, kwargs: dict[str, Any], *, accepted: bool,
) -> None:
    v = make_variant(trio)

    assert (run_filter(v, **kwargs) is v) is accepted


# matched alleles

def test_no_matched_allele_returns_none_with_an_info_log(
    trio: Family, caplog: pytest.LogCaptureFixture,
) -> None:
    v = make_variant(trio)

    with caplog.at_level(logging.INFO, logger=LOGGER):
        result = run_filter(v, roles="dad")

    assert result is None
    assert [r.levelno for r in caplog.records] == [logging.INFO]
    assert caplog.records[0].message.startswith(
        "no matched alleles for family variant")


def test_genes_filter_sets_matched_gene_effects(trio: Family) -> None:
    v = make_variant(trio, effect=EFFECT_G1_MISSENSE)

    result = run_filter(v, genes=["g1"], effect_types=["missense"])

    assert result is v
    allele = v.alleles[1]
    assert isinstance(allele, FamilyAllele)
    assert [ge.symbol for ge in allele.matched_gene_effects] == ["g1"]


def test_genes_filter_of_another_gene_rejects(trio: Family) -> None:
    v = make_variant(trio, effect=EFFECT_G1_MISSENSE)

    assert run_filter(v, genes=["g2"]) is None


def test_no_gene_filter_sets_empty_matched_gene_effects(
    trio: Family,
) -> None:
    v = make_variant(trio, effect=EFFECT_G1_MISSENSE)
    allele = v.alleles[1]
    assert isinstance(allele, FamilyAllele)
    allele.matched_gene_effects = ["sentinel"]

    run_filter(v)

    assert allele.matched_gene_effects == []


def test_matched_alleles_replace_the_old_ones(trio: Family) -> None:
    v = make_variant(trio)
    v.set_matched_alleles([0])

    run_filter(v)

    assert matched_indexes(v) == [1]


def test_variant_without_an_alt_carrier_has_no_alt_allele(
    trio: Family,
) -> None:
    v = make_variant(trio, ALL_REFERENCE)

    assert run_filter(v) is None


def test_variant_without_an_alt_carrier_matches_the_reference(
    trio: Family,
) -> None:
    v = make_variant(trio, ALL_REFERENCE)

    assert run_filter(v, return_reference=True) is v
    assert matched_indexes(v) == [0]


# exceptions

def test_exception_inside_returns_none_with_a_warning(
    trio: Family, caplog: pytest.LogCaptureFixture,
) -> None:
    region = Region("chr1", 1, 30)
    region._start = 30
    region._stop = 1
    v = make_variant(trio)

    with caplog.at_level(logging.INFO, logger=LOGGER):
        result = run_filter(v, regions=[region])

    assert result is None
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    assert caplog.records[0].message.startswith("unexpected error")
    assert caplog.records[0].exc_info is not None
