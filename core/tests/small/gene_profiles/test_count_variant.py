# pylint: disable=C0114,C0116,W0621
from io import StringIO
from typing import Any

import numpy as np
import pytest
import pytest_mock
from box import Box

from gpf.gene_profile.generate_gene_profile import count_variant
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

MISSENSE_G1 = "missense!g1:missense!tx1:g1:missense:1/2"

PERSON_IDS = {
    "affected": {"p1"},
    "unaffected": {"d1", "m1"},
}


@pytest.fixture
def sample_family() -> Family:
    families_loader = FamiliesLoader(StringIO(PED1), ped_sep=",")
    return families_loader.load()["f1"]


def _variant(
    family: Family,
    genotype: list[list[int]],
    *alt_attributes: dict[str, Any],
    effect: str = MISSENSE_G1,
) -> FamilyVariant:
    alleles = [
        SummaryAllele("chr1", 10, "A", None, summary_index=0, allele_index=0),
    ]
    for index, attributes in enumerate(alt_attributes, 1):
        alleles.append(SummaryAllele(
            "chr1", 10, "A", "TC"[index - 1],
            summary_index=0, allele_index=index,
            attributes=attributes, effect=effect,
        ))
    return FamilyVariant(
        SummaryVariant(alleles), family,
        genotype=np.array(genotype, dtype=GenotypeType),
        best_state=None,
    )


def _proband_variant(
    family: Family,
    attributes: dict[str, Any] | None = None,
    effect: str = MISSENSE_G1,
) -> FamilyVariant:
    return _variant(
        family, [[0, 0, 0], [0, 0, 1]],
        attributes if attributes is not None else {"af_allele_freq": 0.5},
        effect=effect,
    )


def _config(*statistics: dict[str, Any]) -> Box:
    return Box({
        "datasets": {
            "ds": {
                "statistics": list(statistics),
                "person_sets": [
                    {"set_name": "affected", "collection_name": "status"},
                    {"set_name": "unaffected", "collection_name": "status"},
                ],
            },
        },
    })


def _counts(config: Box, genes: tuple[str, ...] = ("g1",)) -> dict[str, Any]:
    stat_ids = [s.id for s in config.datasets.ds.statistics]
    return {
        gene: {
            set_name: {stat_id: set() for stat_id in stat_ids}
            for set_name in PERSON_IDS
        }
        for gene in genes
    }


def _count(
    v: FamilyVariant,
    config: Box,
    variant_counts: dict[str, Any],
    *,
    denovo_flag: bool,
) -> None:
    count_variant(
        v, "ds", variant_counts, config, PERSON_IDS,
        denovo_flag=denovo_flag,
    )


def _counted(variant_counts: dict[str, Any]) -> set[tuple[str, str, str]]:
    return {
        (gene, set_name, stat_id)
        for gene, by_set in variant_counts.items()
        for set_name, by_stat in by_set.items()
        for stat_id, fvuids in by_stat.items()
        if fvuids
    }


def test_counts_variant_only_for_person_set_of_carrier(
    sample_family: Family,
) -> None:
    v = _proband_variant(sample_family)
    config = _config({"id": "dn", "category": "denovo"})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=True)

    assert variant_counts["g1"]["affected"]["dn"] == {v.fvuid}
    assert variant_counts["g1"]["unaffected"]["dn"] == set()


def test_members_come_from_every_alt_allele(sample_family: Family) -> None:
    v = _variant(
        sample_family, [[0, 0, 0], [0, 2, 1]],
        {"af_allele_freq": 0.5}, {"af_allele_freq": 0.5},
    )
    config = _config({"id": "dn", "category": "denovo"})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=True)

    assert _counted(variant_counts) == {
        ("g1", "affected", "dn"), ("g1", "unaffected", "dn"),
    }


@pytest.mark.parametrize("denovo_flag, expected", [
    (True, {"dn", "other"}),
    (False, {"rare", "other"}),
])
def test_category_check_follows_denovo_flag(
    sample_family: Family, *, denovo_flag: bool, expected: set[str],
) -> None:
    v = _proband_variant(sample_family)
    config = _config(
        {"id": "dn", "category": "denovo"},
        {"id": "rare", "category": "rare"},
        {"id": "other", "category": "other"},
    )
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=denovo_flag)

    assert {
        stat_id for _, _, stat_id in _counted(variant_counts)
    } == expected


@pytest.mark.parametrize("score, expected", [
    (0.7, {("g1", "affected", "scored")}),
    (0.3, set()),
])
def test_genomic_scores_check(
    sample_family: Family, score: float, expected: set[Any],
) -> None:
    v = _proband_variant(sample_family, {"score_one": score})
    config = _config({
        "id": "scored", "category": "denovo",
        "genomic_scores": [{"name": "score_one", "min": 0.5}],
    })
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=True)

    assert _counted(variant_counts) == expected


@pytest.mark.parametrize("attributes, expected", [
    ({"af_allele_freq": 1.0}, {("g1", "affected", "rare")}),
    ({"af_allele_freq": 0.5}, {("g1", "affected", "rare")}),
    ({"af_allele_freq": 1.5}, set()),
    ({}, set()),
])
def test_rare_frequency_check(
    sample_family: Family,
    attributes: dict[str, Any],
    expected: set[Any],
) -> None:
    v = _proband_variant(sample_family, attributes)
    config = _config({"id": "rare", "category": "rare"})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=False)

    assert _counted(variant_counts) == expected


def test_rare_frequency_check_needs_one_alt_allele(
    sample_family: Family,
) -> None:
    v = _variant(
        sample_family, [[0, 0, 0], [0, 2, 1]],
        {"af_allele_freq": 3.0}, {"af_allele_freq": 0.5},
    )
    config = _config({"id": "rare", "category": "rare"})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=False)

    assert _counted(variant_counts) == {
        ("g1", "affected", "rare"), ("g1", "unaffected", "rare"),
    }


def test_rare_threshold_is_read_at_each_call(
    sample_family: Family,
    mocker: pytest_mock.MockFixture,
) -> None:
    mocker.patch(
        "gpf.gene_profile.generate_gene_profile.RARE_FREQUENCY_THRESHOLD",
        0.1,
    )
    v = _proband_variant(sample_family, {"af_allele_freq": 0.5})
    config = _config({"id": "rare", "category": "rare"})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=False)

    assert _counted(variant_counts) == set()


def test_frequency_check_runs_only_for_rare_category(
    sample_family: Family,
) -> None:
    v = _proband_variant(sample_family, {})
    config = _config({"id": "dn", "category": "denovo"})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=True)

    assert _counted(variant_counts) == {("g1", "affected", "dn")}


@pytest.mark.parametrize("variant_types, expected", [
    (["sub"], {("g1", "affected", "vt")}),
    (["ins", "substitution"], {("g1", "affected", "vt")}),
    (["del"], set()),
])
def test_variant_types_check(
    sample_family: Family, variant_types: list[str], expected: set[Any],
) -> None:
    v = _proband_variant(sample_family)
    config = _config({
        "id": "vt", "category": "denovo", "variant_types": variant_types,
    })
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=True)

    assert _counted(variant_counts) == expected


@pytest.mark.parametrize("statistic", [
    {},
    # The roles check fails, but the variant types check runs first.
    {"roles": ["dad"]},
])
def test_unknown_variant_type_raises(
    sample_family: Family, statistic: dict[str, Any],
) -> None:
    v = _proband_variant(sample_family)
    config = _config({
        "id": "vt", "category": "denovo", "variant_types": ["bogus"],
        **statistic,
    })
    variant_counts = _counts(config)

    with pytest.raises(ValueError, match="unexpected variant type: bogus"):
        _count(v, config, variant_counts, denovo_flag=True)


@pytest.mark.parametrize("freq, statistic", [
    # The rare check fails.
    (2.0, {"category": "rare"}),
    # The rare check passes. The genomic scores check fails, because
    # the variant has no score_one.
    (0.5, {"category": "rare", "genomic_scores": [{"name": "score_one"}]}),
])
def test_unknown_variant_type_does_not_raise_after_failed_check(
    sample_family: Family, freq: float, statistic: dict[str, Any],
) -> None:
    v = _proband_variant(sample_family, {"af_allele_freq": freq})
    config = _config({"id": "vt", "variant_types": ["bogus"], **statistic})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=False)

    assert _counted(variant_counts) == set()


def test_unknown_variant_type_does_not_raise_without_members(
    sample_family: Family,
) -> None:
    v = _proband_variant(sample_family)
    config = _config({
        "id": "vt", "category": "denovo", "variant_types": ["bogus"],
    })
    variant_counts = _counts(config)

    count_variant(
        v, "ds", variant_counts, config,
        {"affected": set(), "unaffected": {"d1"}},
        denovo_flag=True,
    )

    assert _counted(variant_counts) == set()


@pytest.mark.parametrize("roles, expected", [
    (["prb"], {("g1", "affected", "roles")}),
    (["dad", "proband"], {("g1", "affected", "roles")}),
    (["dad"], set()),
    (["no_such_role"], set()),
])
def test_roles_check(
    sample_family: Family, roles: list[str], expected: set[Any],
) -> None:
    v = _proband_variant(sample_family)
    config = _config({"id": "roles", "category": "denovo", "roles": roles})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=True)

    assert _counted(variant_counts) == expected


def test_roles_check_reads_only_first_alt_allele(
    sample_family: Family,
) -> None:
    v = _variant(
        sample_family, [[0, 0, 0], [0, 1, 2]],
        {"af_allele_freq": 0.5}, {"af_allele_freq": 0.5},
    )
    config = _config({"id": "roles", "category": "denovo", "roles": ["prb"]})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=True)

    assert _counted(variant_counts) == set()


@pytest.mark.parametrize("effects, expected", [
    (["missense"], {("g1", "affected", "eff")}),
    (["LGDs"], set()),
    ([], {("g1", "affected", "eff")}),
])
def test_effects_check(
    sample_family: Family, effects: list[str], expected: set[Any],
) -> None:
    v = _proband_variant(sample_family)
    config = _config({"id": "eff", "category": "denovo", "effects": effects})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=True)

    assert _counted(variant_counts) == expected


def test_second_count_of_same_variant_changes_nothing(
    sample_family: Family,
) -> None:
    v = _proband_variant(sample_family)
    config = _config({"id": "dn", "category": "denovo"})
    variant_counts = _counts(config)

    _count(v, config, variant_counts, denovo_flag=True)
    _count(v, config, variant_counts, denovo_flag=True)

    assert variant_counts["g1"]["affected"]["dn"] == {v.fvuid}


def test_gene_missing_from_variant_counts_is_skipped(
    sample_family: Family,
) -> None:
    v = _proband_variant(sample_family)
    config = _config({"id": "dn", "category": "denovo"})
    variant_counts = _counts(config, genes=("g2",))

    _count(v, config, variant_counts, denovo_flag=True)

    assert _counted(variant_counts) == set()
