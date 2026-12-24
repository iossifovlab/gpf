# pylint: disable=C0114,C0116,W0621,protected-access
from io import StringIO
from typing import Any

import numpy as np
import pytest
from box import Box

from gpf.gene_profile.generate_gene_profile import (
    _check_variant_genomic_scores,
)
from gpf.pedigrees.family import Family
from gpf.pedigrees.loader import FamiliesLoader
from gpf.utils.variant_utils import GenotypeType
from gpf.variants.family_variant import FamilyVariant
from gpf.variants.variant import SummaryAllele, SummaryVariant

PED1 = """
# SIMPLE TRIO
familyId,    personId,    dadId,    momId,    sex,   status,    role
f1,          d1,          0,        0,        1,     1,         dad
f1,          m1,          0,        0,        2,     1,         mom
f1,          p1,          d1,       m1,       1,     2,         prb
"""


@pytest.fixture
def sample_family() -> Family:
    families_loader = FamiliesLoader(StringIO(PED1), ped_sep=",")
    return families_loader.load()["f1"]


def _variant(
    family: Family,
    *alt_attributes: dict[str, Any],
) -> FamilyVariant:
    alleles = [
        SummaryAllele("chr1", 10, "A", None, summary_index=0, allele_index=0),
    ]
    alts = "TC"
    for index, attributes in enumerate(alt_attributes, 1):
        alleles.append(SummaryAllele(
            "chr1", 10, "A", alts[index - 1],
            summary_index=0, allele_index=index,
            attributes=attributes,
        ))
    # p1 carries the first alt allele, m1 carries the second one.
    second = 2 if len(alt_attributes) > 1 else 0
    genotype = np.array([[0, 0, 0], [0, second, 1]], dtype=GenotypeType)
    return FamilyVariant(
        SummaryVariant(alleles), family, genotype=genotype, best_state=None)


def _statistic(*genomic_scores: dict[str, Any]) -> Box:
    return Box({"id": "stat", "genomic_scores": list(genomic_scores)})


def test_missing_score_returns_false(sample_family: Family) -> None:
    v = _variant(sample_family, {"other": 0.5})

    assert not _check_variant_genomic_scores(
        v, _statistic({"name": "score_one"}))


def test_none_score_returns_false(sample_family: Family) -> None:
    v = _variant(sample_family, {"score_one": None})

    assert not _check_variant_genomic_scores(
        v, _statistic({"name": "score_one"}))


@pytest.mark.parametrize("bounds", [
    {"max": 1.0},
    {"min": 0.0},
    {},
])
def test_zero_score_value_counts_when_in_range(
    sample_family: Family, bounds: dict[str, float],
) -> None:
    v = _variant(sample_family, {"score_one": 0.0})

    assert _check_variant_genomic_scores(
        v, _statistic({"name": "score_one", **bounds}))


def test_score_without_bounds_needs_only_a_value(
    sample_family: Family,
) -> None:
    v = _variant(sample_family, {"score_one": 0.5})

    assert _check_variant_genomic_scores(
        v, _statistic({"name": "score_one"}))


@pytest.mark.parametrize("value, expected", [
    (0.19, False),
    (0.2, True),
    (0.5, True),
    (0.8, True),
    (0.81, False),
])
def test_min_and_max_bounds_are_inclusive(
    sample_family: Family, value: float, *, expected: bool,
) -> None:
    v = _variant(sample_family, {"score_one": value})

    assert _check_variant_genomic_scores(
        v, _statistic({"name": "score_one", "min": 0.2, "max": 0.8}),
    ) is expected


@pytest.mark.parametrize("value, expected", [
    (0.19, False),
    (0.2, True),
    (5.0, True),
])
def test_only_min_bound(
    sample_family: Family, value: float, *, expected: bool,
) -> None:
    v = _variant(sample_family, {"score_one": value})

    assert _check_variant_genomic_scores(
        v, _statistic({"name": "score_one", "min": 0.2}),
    ) is expected


@pytest.mark.parametrize("value, expected", [
    (-5.0, True),
    (0.8, True),
    (0.81, False),
])
def test_only_max_bound(
    sample_family: Family, value: float, *, expected: bool,
) -> None:
    v = _variant(sample_family, {"score_one": value})

    assert _check_variant_genomic_scores(
        v, _statistic({"name": "score_one", "max": 0.8}),
    ) is expected


def test_one_alt_allele_in_bounds_is_enough(
    sample_family: Family,
) -> None:
    v = _variant(
        sample_family, {"score_one": 0.1}, {"score_one": 0.7})

    assert _check_variant_genomic_scores(
        v, _statistic({"name": "score_one", "min": 0.5}))


def test_each_score_entry_must_pass(sample_family: Family) -> None:
    v = _variant(sample_family, {"score_one": 0.5, "score_two": 0.5})

    assert not _check_variant_genomic_scores(
        v, _statistic(
            {"name": "score_one", "min": 0.1},
            {"name": "score_two", "min": 0.9},
        ))


def test_all_score_entries_pass(sample_family: Family) -> None:
    v = _variant(sample_family, {"score_one": 0.5, "score_two": 0.5})

    assert _check_variant_genomic_scores(
        v, _statistic(
            {"name": "score_one", "min": 0.1},
            {"name": "score_two", "max": 0.9},
        ))


def test_empty_genomic_scores_returns_true(sample_family: Family) -> None:
    v = _variant(sample_family, {"score_one": 0.5})

    assert _check_variant_genomic_scores(v, _statistic())
