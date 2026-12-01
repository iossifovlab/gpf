# Pytest passes fixtures as arguments of the same name (W0621). The test
# names describe each test, so the tests carry no docstrings (C0114, C0116).
# pylint: disable=W0621,C0114,C0116
from typing import Any, cast

import pytest
from gain.genomic_resources.gene_models.gene_models import GeneModels
from gain.genomic_resources.reference_genome import ReferenceGenome

from gpf.parquet.partition_descriptor import PartitionDescriptor
from gpf.pedigrees.families_data import FamiliesData
from gpf.query_variants.sql.schema2.sql_query_builder import (
    Db2Layout,
    QueryHeuristics,
    SqlQueryBuilder,
)

from .test_sql_query_builder import (
    FAMILY_VARIANT_SCHEMA,
    PEDIGREE_SCHEMA,
    SUMMARY_ALLELE_SCHEMA,
)


class StubGenome:
    """Reference genome stub that knows only the chromosome lengths."""

    def get_all_chrom_lengths(self) -> list[tuple[str, int]]:
        return [("chr1", 25), ("chr2", 15), ("chr3", 30)]


DESCRIPTORS: dict[str, dict[str, Any] | None] = {
    "full": {
        "region_bin": {
            "chromosomes": ["chr1", "chr2"],
            "region_length": 10,
            "integer_region_bins": True,
        },
        "frequency_bin": {"rare_boundary": 5},
        "coding_bin": {"coding_effect_types": ["frame-shift"]},
        "family_bin": {"family_bin_size": 10},
    },
    "strreg": {
        "region_bin": {
            "chromosomes": ["chr1"],
            "region_length": 10,
        },
    },
    "noreg": {
        "frequency_bin": {"rare_boundary": 5},
        "coding_bin": {"coding_effect_types": ["frame-shift"]},
    },
    "none": None,
}


def make_builder(name: str) -> SqlQueryBuilder:
    config = DESCRIPTORS[name]
    descriptor = (
        None if config is None else PartitionDescriptor.parse_dict(config)
    )
    return SqlQueryBuilder.build(
        Db2Layout(
            db=None,
            study="study",
            pedigree="pedigree_table",
            summary="summary_table",
            family="family_table",
            meta="meta_table",
        ),
        pedigree_schema=PEDIGREE_SCHEMA,
        summary_schema=SUMMARY_ALLELE_SCHEMA,
        family_schema=FAMILY_VARIANT_SCHEMA,
        partition_descriptor=descriptor,
        families=cast(FamiliesData, object()),
        gene_models=cast(GeneModels, object()),
        reference_genome=cast(ReferenceGenome, StubGenome()),
    )


@pytest.fixture
def full() -> SqlQueryBuilder:
    return make_builder("full")


@pytest.fixture
def strreg() -> SqlQueryBuilder:
    return make_builder("strreg")


def batch_count(name: str, heuristics: QueryHeuristics) -> int:
    return len(make_builder(name).calc_batched_heuristics(heuristics))


# the region bins of the partitions


def test_full_descriptor_has_eight_integer_region_bins(
    full: SqlQueryBuilder,
) -> None:
    bins = full.all_region_bins()

    assert len(bins) == 8
    assert {"0", "1", "2", "10000"} <= set(bins)


def test_string_region_bins_keep_their_quotes(
    strreg: SqlQueryBuilder,
) -> None:
    heuristics = QueryHeuristics([], ["1"], ["2"], [])

    batches = strreg.calc_batched_heuristics(heuristics)

    region_bins = sorted(b.region_bins[0] for b in batches)
    assert region_bins == sorted(strreg.all_region_bins())
    assert len(region_bins) == 6
    assert {"'chr1_0'", "'chr1_1'", "'chr1_2'", "'other_0'"} <= set(
        region_bins)


# a single batch is the input object


@pytest.mark.parametrize("name", ["full", "strreg", "noreg", "none"])
def test_region_bins_give_the_input_object(name: str) -> None:
    heuristics = QueryHeuristics(["5"], ["1"], ["2"], [])

    batches = make_builder(name).calc_batched_heuristics(heuristics)

    assert len(batches) == 1
    assert batches[0] is heuristics


@pytest.mark.parametrize(
    "heuristics",
    [
        QueryHeuristics(["5"], [], [], []),
        QueryHeuristics(["5"], ["0", "1"], ["2", "3"], []),
        QueryHeuristics(["5"], [], ["1", "2", "3"], ["1"]),
    ],
)
def test_region_bins_give_one_batch_whatever_the_other_bins(
    full: SqlQueryBuilder, heuristics: QueryHeuristics,
) -> None:
    batches = full.calc_batched_heuristics(heuristics)

    assert batches == [heuristics]
    assert batches[0] is heuristics


# rare coding


def test_rare_coding_without_family_bins_splits_by_region_bin(
    full: SqlQueryBuilder,
) -> None:
    heuristics = QueryHeuristics([], ["1"], ["2"], [])

    batches = full.calc_batched_heuristics(heuristics)

    assert sorted(b.region_bins[0] for b in batches) == sorted(
        full.all_region_bins())
    assert len(batches) == 8
    for batch in batches:
        assert len(batch.region_bins) == 1
        assert batch.coding_bins == ["1"]
        assert batch.frequency_bins == ["2"]
        assert batch.family_bins == []


@pytest.mark.parametrize(
    ("name", "expected"),
    [("full", 8), ("strreg", 6), ("noreg", 0), ("none", 0)],
)
def test_rare_coding_without_family_bins_count(
    name: str, expected: int,
) -> None:
    assert batch_count(name, QueryHeuristics([], ["1"], ["2"], [])) == \
        expected


@pytest.mark.parametrize("name", ["full", "strreg", "noreg", "none"])
def test_rare_coding_with_family_bins_gives_the_input_object(
    name: str,
) -> None:
    heuristics = QueryHeuristics([], ["1"], ["2"], ["3"])

    batches = make_builder(name).calc_batched_heuristics(heuristics)

    assert len(batches) == 1
    assert batches[0] is heuristics


@pytest.mark.parametrize(
    ("name", "expected"),
    [("full", 8), ("strreg", 6), ("noreg", 0), ("none", 0)],
)
def test_rare_coding_check_runs_before_the_single_batch_checks(
    name: str, expected: int,
) -> None:
    heuristics = QueryHeuristics([], ["0", "1"], ["2", "3"], [])

    assert batch_count(name, heuristics) == expected


# single batch checks


@pytest.mark.parametrize(
    "heuristics",
    [
        QueryHeuristics([], ["1"], ["1"], []),
        QueryHeuristics([], ["1"], ["0", "1"], []),
        QueryHeuristics([], ["0"], ["0"], []),
        QueryHeuristics([], [], ["0"], []),
        QueryHeuristics([], ["1"], ["1"], ["1"]),
    ],
)
def test_single_batch_cases_give_the_input_object(
    full: SqlQueryBuilder, heuristics: QueryHeuristics,
) -> None:
    batches = full.calc_batched_heuristics(heuristics)

    assert len(batches) == 1
    assert batches[0] is heuristics


@pytest.mark.parametrize(
    "heuristics",
    [
        QueryHeuristics([], ["0"], ["1"], []),
        QueryHeuristics([], ["1"], [], []),
        QueryHeuristics([], [], ["0", "1"], []),
        QueryHeuristics([], [], [], ["1"]),
        QueryHeuristics([], ["0"], ["3"], ["1"]),
        QueryHeuristics([], ["1"], ["3"], []),
        QueryHeuristics([], ["0"], ["2"], []),
        QueryHeuristics([], [], ["2"], []),
    ],
)
def test_split_cases(
    full: SqlQueryBuilder, heuristics: QueryHeuristics,
) -> None:
    batches = full.calc_batched_heuristics(heuristics)

    assert len(batches) == 8
    for batch in batches:
        assert batch.coding_bins == heuristics.coding_bins
        assert batch.frequency_bins == heuristics.frequency_bins
        assert batch.family_bins == heuristics.family_bins


def test_family_bins_do_not_stop_a_split_outside_rare_coding(
    full: SqlQueryBuilder,
) -> None:
    heuristics = QueryHeuristics([], ["0"], ["1"], ["4"])

    assert len(full.calc_batched_heuristics(heuristics)) == 8


def test_integer_bins_never_match_the_string_bins(
    full: SqlQueryBuilder,
) -> None:
    heuristics = QueryHeuristics(
        [], cast(list[str], [1]), cast(list[str], [2]), [])

    batches = full.calc_batched_heuristics(heuristics)

    assert len(batches) == 1
    assert batches[0] is heuristics


# the partition check


@pytest.mark.parametrize(
    ("name", "expected"),
    [("full", 8), ("strreg", 6), ("noreg", 1), ("none", 1)],
)
def test_empty_heuristics(name: str, expected: int) -> None:
    assert batch_count(name, QueryHeuristics([], [], [], [])) == expected


@pytest.mark.parametrize("name", ["noreg", "none"])
def test_no_region_bins_in_the_partition_gives_the_input_object(
    name: str,
) -> None:
    heuristics = QueryHeuristics([], [], [], [])

    batches = make_builder(name).calc_batched_heuristics(heuristics)

    assert batches[0] is heuristics


# the callers


RARE_CODING_QUERY: dict[str, Any] = {
    "effect_types": ["frame-shift"],
    "frequency_filter": [("af_allele_freq", (None, 1.0))],
}


def test_rare_coding_heuristics_of_the_noreg_partition() -> None:
    builder = make_builder("noreg")

    heuristics = builder.calc_heuristics(**RARE_CODING_QUERY)

    assert heuristics == QueryHeuristics([], ["1"], ["0", "1", "2"], [])


def test_summary_query_on_noreg_partition_builds_no_sql() -> None:
    builder = make_builder("noreg")

    queries = builder.build_summary_variants_query(**RARE_CODING_QUERY)

    assert len(queries) == 0


def test_family_query_on_noreg_partition_builds_no_sql() -> None:
    builder = make_builder("noreg")

    queries = builder.build_family_variants_query(**RARE_CODING_QUERY)

    assert len(queries) == 0


def test_summary_query_on_full_partition_builds_one_sql_per_bin(
    full: SqlQueryBuilder,
) -> None:
    queries = full.build_summary_variants_query(**RARE_CODING_QUERY)

    assert len(queries) == 8
