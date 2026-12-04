# The tests call the private methods of BaseQueryBuilder (W0212), and
# pytest passes fixtures as arguments of the same name (W0621). The test
# names describe each test, so the tests carry no docstrings (C0114, C0116).
# pylint: disable=W0621,C0114,C0116,W0212
import pathlib
import re
import textwrap
from typing import Any

import pandas as pd
import pytest
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.genomic_resources.testing import setup_genome
from gain.utils.regions import Region

from gpf.parquet.partition_descriptor import PartitionDescriptor
from gpf.pedigrees.families_data import FamiliesData
from gpf.query_variants.sql.schema2.base_query_builder import (
    BaseQueryBuilder,
    Dialect,
    RealAttrFilterType,
)
from gpf.query_variants.sql.schema2.family_builder import FamilyQueryBuilder
from gpf.query_variants.sql.schema2.summary_builder import SummaryQueryBuilder
from gpf.variants.attributes import Role, Sex, Status

from .test_query_builders import (
    FAMILY_VARIANT_SCHEMA,
    NO_PARTITIONING_PROPERTIES,
    PEDIGREE_SCHEMA,
    SUMMARY_ALLELE_SCHEMA,
    _builder,
)

ALL_BINS = {"0", "1", "2", "3"}
RARE_BINS = {"0", "1", "2"}
ULTRA_RARE_BINS = {"0", "1"}


@pytest.fixture(scope="module")
def families() -> FamiliesData:
    resources_dir = pathlib.Path(__file__).parent / "resources"
    ped_df = pd.read_csv(resources_dir / "pedigree_table.csv")
    ped_df["role"] = pd.Series(
        [Role.from_name(v) for v in ped_df["role"]], index=ped_df.index)
    ped_df["sex"] = pd.Series(
        [Sex.from_name(v) for v in ped_df["sex"]], index=ped_df.index)
    ped_df["status"] = pd.Series(
        [Status.from_name(v) for v in ped_df["status"]], index=ped_df.index)
    return FamiliesData.from_pedigree_df(ped_df)


@pytest.fixture
def builder(families: FamiliesData) -> SummaryQueryBuilder:
    return _builder(Dialect(), families)


@pytest.fixture
def family_query_builder(families: FamiliesData) -> FamilyQueryBuilder:
    return FamilyQueryBuilder(
        dialect=Dialect(),
        db="db",
        family_variant_table="family_alleles",
        summary_allele_table="summary_alleles",
        pedigree_table="pedigree",
        family_variant_schema=FAMILY_VARIANT_SCHEMA,
        summary_allele_schema=SUMMARY_ALLELE_SCHEMA,
        table_properties=NO_PARTITIONING_PROPERTIES,
        pedigree_schema=PEDIGREE_SCHEMA,
        families=families,
        gene_models=None,
    )


@pytest.fixture(params=["family", "summary"])
def any_builder(
    request: pytest.FixtureRequest,
    family_query_builder: FamilyQueryBuilder,
    builder: SummaryQueryBuilder,
) -> BaseQueryBuilder:
    if request.param == "family":
        return family_query_builder
    return builder


def _bins(
    builder: BaseQueryBuilder, *,
    inheritance: str | list[str] | None = None,
    ultra_rare: bool | None = None,
    frequency_filter: RealAttrFilterType | None = None,
    rare_boundary: float = 5.0,
) -> set[str]:
    return builder._build_frequency_bin_heuristic_compute_bins(
        inheritance=inheritance,
        ultra_rare=ultra_rare,
        frequency_filter=frequency_filter,
        rare_boundary=rare_boundary,
    )


# _build_frequency_bin_heuristic_compute_bins


def test_bins_no_inheritance_no_filters_is_empty(
    builder: SummaryQueryBuilder,
) -> None:
    assert _bins(builder) == set()


def test_bins_no_inheritance_ultra_rare(
    builder: SummaryQueryBuilder,
) -> None:
    assert _bins(builder, ultra_rare=True) == ULTRA_RARE_BINS


@pytest.mark.parametrize("inheritance", ["denovo", ["denovo"]])
def test_bins_denovo_inheritance_scans_only_bin_zero(
    builder: SummaryQueryBuilder,
    inheritance: str | list[str],
) -> None:
    assert _bins(builder, inheritance=inheritance) == {"0"}


def test_bins_denovo_inheritance_ultra_rare_scans_only_bin_zero(
    builder: SummaryQueryBuilder,
) -> None:
    assert _bins(builder, inheritance="denovo", ultra_rare=True) == {"0"}


def test_bins_denovo_inheritance_with_frequency_filter_ignores_filter(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, inheritance="denovo",
        frequency_filter=[("af_allele_freq", (None, 10.0))])

    assert result == {"0"}


@pytest.mark.parametrize(
    "inheritance", ["mendelian", "omission", "unknown"])
def test_bins_inheritance_that_refuses_zero_is_empty(
    builder: SummaryQueryBuilder,
    inheritance: str,
) -> None:
    # The Mendelian check gives each matcher the value 0, so the
    # inheritance `mendelian` alone does not enter the check.
    assert _bins(builder, inheritance=inheritance) == set()
    assert _bins(builder, inheritance=inheritance, ultra_rare=True) == set()


@pytest.mark.parametrize("inheritance", ["not denovo", ["not mendelian"]])
def test_bins_inheritance_that_accepts_zero_scans_all_bins(
    builder: SummaryQueryBuilder,
    inheritance: str | list[str],
) -> None:
    assert _bins(builder, inheritance=inheritance) == ALL_BINS


def test_bins_inheritance_that_accepts_zero_ultra_rare(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(builder, inheritance="not denovo", ultra_rare=True)

    assert result == ULTRA_RARE_BINS


def test_bins_ultra_rare_wins_over_frequency_filter(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, ultra_rare=True,
        frequency_filter=[("af_allele_freq", (None, 10.0))])

    assert result == ULTRA_RARE_BINS


def test_bins_frequency_filter_end_below_boundary_scans_rare_bins(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, frequency_filter=[("af_allele_freq", (None, 1.0))])

    assert result == RARE_BINS


def test_bins_frequency_filter_end_at_boundary_scans_all_bins(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, frequency_filter=[("af_allele_freq", (None, 5.0))])

    assert result == ALL_BINS


def test_bins_frequency_filter_begin_at_boundary_scans_all_bins(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, frequency_filter=[("af_allele_freq", (5.0, None))])

    assert result == ALL_BINS


def test_bins_frequency_filter_begin_below_boundary_adds_nothing(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, frequency_filter=[("af_allele_freq", (1.0, None))])

    assert result == set()


def test_bins_frequency_filter_without_bounds_adds_nothing(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, frequency_filter=[("af_allele_freq", (None, None))])

    assert result == set()


def test_bins_frequency_filter_end_zero_counts_as_no_end(
    builder: SummaryQueryBuilder,
) -> None:
    # `if end and ...` treats an end of 0.0 like None. With a boundary of
    # 0.0 the end then reaches the `end >= rare_boundary` check.
    frequency_filter: RealAttrFilterType = [("af_allele_freq", (None, 0.0))]

    assert _bins(builder, frequency_filter=frequency_filter) == set()
    assert _bins(
        builder, frequency_filter=frequency_filter,
        rare_boundary=0.0) == ALL_BINS


def test_bins_frequency_filter_begin_zero_counts_as_no_begin(
    builder: SummaryQueryBuilder,
) -> None:
    # `if begin and ...` treats a begin of 0.0 like None, so a begin of 0.0
    # at a boundary of 0.0 adds nothing.
    result = _bins(
        builder, frequency_filter=[("af_allele_freq", (0.0, None))],
        rare_boundary=0.0)

    assert result == set()


def test_bins_filter_of_other_attribute_is_not_a_frequency_filter(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, frequency_filter=[("af_parents_freq", (None, 1.0))])

    assert result == set()


def test_bins_filter_of_other_attribute_falls_back_to_inheritance(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, inheritance="not denovo",
        frequency_filter=[("af_parents_freq", (None, 1.0))])

    assert result == ALL_BINS


def test_bins_frequency_filter_wins_over_inheritance_fallback(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, inheritance="not denovo",
        frequency_filter=[("af_allele_freq", (1.0, None))])

    assert result == set()


def test_bins_frequency_filter_reads_only_af_allele_freq_entries(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, frequency_filter=[
            ("af_parents_freq", (10.0, None)),
            ("af_allele_freq", (None, 1.0)),
        ])

    assert result == RARE_BINS


def test_bins_frequency_filter_unites_bins_of_each_entry(
    builder: SummaryQueryBuilder,
) -> None:
    result = _bins(
        builder, frequency_filter=[
            ("af_allele_freq", (None, 1.0)),
            ("af_allele_freq", (10.0, None)),
        ])

    assert result == ALL_BINS


# _build_real_attr_where


def test_real_attr_where_unknown_attribute_is_false(
    any_builder: BaseQueryBuilder,
) -> None:
    result = any_builder._build_real_attr_where([("no_such", (1.0, 2.0))])

    assert result == "false"


def test_real_attr_where_no_bounds_is_not_null(
    any_builder: BaseQueryBuilder,
) -> None:
    result = any_builder._build_real_attr_where(
        [("af_allele_freq", (None, None))])

    assert result == "(sa.af_allele_freq is not null)"


def test_real_attr_where_no_bounds_frequency_gives_no_fragment(
    any_builder: BaseQueryBuilder,
) -> None:
    result = any_builder._build_real_attr_where(
        [("af_allele_freq", (None, None))], is_frequency=True)

    assert result == ""


def test_real_attr_where_right_bound_only(
    any_builder: BaseQueryBuilder,
) -> None:
    result = any_builder._build_real_attr_where(
        [("af_allele_freq", (None, 0.5))])

    assert result == "(sa.af_allele_freq <= 0.5)"


def test_real_attr_where_right_bound_only_frequency_accepts_null(
    any_builder: BaseQueryBuilder,
) -> None:
    result = any_builder._build_real_attr_where(
        [("af_allele_freq", (None, 0.5))], is_frequency=True)

    assert result == (
        "(sa.af_allele_freq <= 0.5 or sa.af_allele_freq is null)")


@pytest.mark.parametrize("is_frequency", [False, True])
def test_real_attr_where_left_bound_only(
    any_builder: BaseQueryBuilder,
    *,
    is_frequency: bool,
) -> None:
    result = any_builder._build_real_attr_where(
        [("af_allele_freq", (0.1, None))], is_frequency=is_frequency)

    assert result == "(sa.af_allele_freq >= 0.1)"


@pytest.mark.parametrize("is_frequency", [False, True])
def test_real_attr_where_both_bounds(
    any_builder: BaseQueryBuilder,
    *,
    is_frequency: bool,
) -> None:
    result = any_builder._build_real_attr_where(
        [("af_allele_freq", (0.1, 0.5))], is_frequency=is_frequency)

    assert result == (
        "(sa.af_allele_freq >= 0.1 AND sa.af_allele_freq <= 0.5)")


def test_real_attr_where_int_attribute(
    any_builder: BaseQueryBuilder,
) -> None:
    result = any_builder._build_real_attr_where(
        [("af_allele_count", (1, 3))])

    assert result == "(sa.af_allele_count >= 1 AND sa.af_allele_count <= 3)"


def test_real_attr_where_joins_fragments_with_and(
    any_builder: BaseQueryBuilder,
) -> None:
    result = any_builder._build_real_attr_where([
        ("no_such", (1.0, 2.0)),
        ("af_allele_freq", (0.1, None)),
    ])

    assert result == "false AND (sa.af_allele_freq >= 0.1)"


def test_real_attr_where_empty_filter_is_empty(
    any_builder: BaseQueryBuilder,
) -> None:
    assert any_builder._build_real_attr_where([]) == ""


@pytest.mark.parametrize("bound", [True, "1", [1]])
def test_real_attr_where_refuses_bound_that_is_not_a_number(
    any_builder: BaseQueryBuilder,
    bound: Any,
) -> None:
    with pytest.raises(ValueError, match="invalid range bound"):
        any_builder._build_real_attr_where(
            [("af_allele_freq", (bound, None))])
    with pytest.raises(ValueError, match="invalid range bound"):
        any_builder._build_real_attr_where(
            [("af_allele_freq", (None, bound))])


# _build_region_bin_heuristic

REGION_BIN_CONFIG = {
    "region_bin": {"chromosomes": "chr1,chr2", "region_length": 100},
}
INTEGER_REGION_BIN_CONFIG = {
    "region_bin": {
        **REGION_BIN_CONFIG["region_bin"], "integer_region_bins": True},
}


@pytest.fixture(scope="module")
def region_genome(
    tmp_path_factory: pytest.TempPathFactory,
) -> ReferenceGenome:
    root_path = tmp_path_factory.mktemp("region_genome")
    return setup_genome(
        root_path / "genome.fa",
        textwrap.dedent(f"""
            >chr1
            {250 * "ACGT"}
            >chr2
            {125 * "ACGT"}
            >chrX
            {75 * "ACGT"}
            """),
    )


def _summary_region_builder(
    families: FamiliesData,
    partition_config: dict[str, Any],
    genome: ReferenceGenome | None,
    *,
    region_bin_column: bool = True,
) -> SummaryQueryBuilder:
    schema = dict(SUMMARY_ALLELE_SCHEMA)
    if region_bin_column:
        schema["region_bin"] = "string"
    result = SummaryQueryBuilder(
        dialect=Dialect(),
        db="db",
        summary_allele_table="summary_alleles",
        pedigree_table="pedigree",
        summary_allele_schema=schema,
        partition_config=partition_config,
        pedigree_schema=PEDIGREE_SCHEMA,
        families=families,
        gene_models=None,
    )
    result.reference_genome = genome
    return result


@pytest.fixture
def region_builder(
    families: FamiliesData,
    region_genome: ReferenceGenome,
) -> SummaryQueryBuilder:
    return _summary_region_builder(families, REGION_BIN_CONFIG, region_genome)


@pytest.fixture
def integer_region_builder(
    families: FamiliesData,
    region_genome: ReferenceGenome,
) -> SummaryQueryBuilder:
    return _summary_region_builder(
        families, INTEGER_REGION_BIN_CONFIG, region_genome)


def _in_lists(clause: str) -> dict[str, list[str]]:
    """Map each column of the clause to the sorted bins of its list."""
    result = {}
    for part in clause.split(" AND "):
        match = re.fullmatch(r"(\S+) IN \((.*)\)", part)
        assert match is not None, part
        result[match.group(1)] = sorted(match.group(2).split(","))
    return result


def test_region_bins_region_over_three_bins(
    region_builder: SummaryQueryBuilder,
) -> None:
    clause = region_builder._build_region_bin_heuristic(
        [Region("chr1", 50, 250)])

    assert _in_lists(clause) == {
        "sa.region_bin": ["'chr1_0'", "'chr1_1'", "'chr1_2'"],
    }


@pytest.mark.parametrize("regions", [None, []])
def test_region_bins_no_regions_is_empty(
    region_builder: SummaryQueryBuilder,
    regions: list[Region] | None,
) -> None:
    assert region_builder._build_region_bin_heuristic(regions) == ""


def test_region_bins_config_without_region_bins_is_empty(
    families: FamiliesData,
    region_genome: ReferenceGenome,
) -> None:
    builder = _summary_region_builder(
        families, NO_PARTITIONING_PROPERTIES, region_genome)

    assert builder._build_region_bin_heuristic(
        [Region("chr1", 1, 10)]) == ""


def test_region_bins_flat_dict_of_partition_descriptor_is_empty(
    families: FamiliesData,
    region_genome: ReferenceGenome,
) -> None:
    # SqlSchema2Variants passes this flat dict. parse_dict reads region
    # bins only from the nested form, so the heuristic adds nothing.
    flat_config = PartitionDescriptor.parse_dict(REGION_BIN_CONFIG).to_dict()
    builder = _summary_region_builder(families, flat_config, region_genome)

    assert builder._build_region_bin_heuristic(
        [Region("chr1", 50, 250)]) == ""


def test_region_bins_integer_bins_are_not_quoted(
    integer_region_builder: SummaryQueryBuilder,
) -> None:
    clause = integer_region_builder._build_region_bin_heuristic(
        [Region("chr1", 50, 250)])

    assert _in_lists(clause) == {"sa.region_bin": ["0", "1", "2"]}


def test_region_bins_other_chromosome_is_other_bin(
    region_builder: SummaryQueryBuilder,
) -> None:
    clause = region_builder._build_region_bin_heuristic(
        [Region("chrX", 10, 20)])

    assert clause == "sa.region_bin IN ('other_0')"


def test_region_bins_other_chromosome_integer_bin(
    integer_region_builder: SummaryQueryBuilder,
) -> None:
    clause = integer_region_builder._build_region_bin_heuristic(
        [Region("chrX", 10, 20)])

    assert clause == "sa.region_bin IN (10000000)"


def test_region_bins_region_without_start_and_stop_is_whole_chromosome(
    region_builder: SummaryQueryBuilder,
) -> None:
    clause = region_builder._build_region_bin_heuristic([Region("chr2")])

    assert _in_lists(clause) == {
        "sa.region_bin": [f"'chr2_{index}'" for index in range(5)],
    }


def test_region_bins_regions_that_share_a_bin_list_it_once(
    region_builder: SummaryQueryBuilder,
) -> None:
    clause = region_builder._build_region_bin_heuristic(
        [Region("chr1", 1, 50), Region("chr1", 60, 120)])

    assert _in_lists(clause) == {"sa.region_bin": ["'chr1_0'", "'chr1_1'"]}


def test_region_bins_one_position_region_is_one_bin(
    region_builder: SummaryQueryBuilder,
) -> None:
    clause = region_builder._build_region_bin_heuristic(
        [Region("chr1", 150, 150)])

    assert clause == "sa.region_bin IN ('chr1_1')"


def test_region_bins_stop_past_chromosome_end_is_clipped(
    region_builder: SummaryQueryBuilder,
) -> None:
    clause = region_builder._build_region_bin_heuristic(
        [Region("chr2", 450, 9999)])

    assert clause == "sa.region_bin IN ('chr2_4')"


def test_region_bins_builder_without_region_bin_column_is_empty(
    families: FamiliesData,
    region_genome: ReferenceGenome,
) -> None:
    builder = _summary_region_builder(
        families, REGION_BIN_CONFIG, region_genome,
        region_bin_column=False)

    assert builder._build_region_bin_heuristic(
        [Region("chr1", 1, 10)]) == ""


def test_region_bins_family_builder_filters_both_tables(
    families: FamiliesData,
    region_genome: ReferenceGenome,
) -> None:
    builder = FamilyQueryBuilder(
        dialect=Dialect(),
        db="db",
        family_variant_table="family_alleles",
        summary_allele_table="summary_alleles",
        pedigree_table="pedigree",
        family_variant_schema={
            **FAMILY_VARIANT_SCHEMA, "region_bin": "string"},
        summary_allele_schema={
            **SUMMARY_ALLELE_SCHEMA, "region_bin": "string"},
        table_properties=REGION_BIN_CONFIG,
        pedigree_schema=PEDIGREE_SCHEMA,
        families=families,
        gene_models=None,
    )
    builder.reference_genome = region_genome

    clause = builder._build_region_bin_heuristic([Region("chr1", 1, 10)])

    assert clause == \
        "fa.region_bin IN ('chr1_0') AND sa.region_bin IN ('chr1_0')"


def test_region_bins_chromosome_missing_from_genome_raises_key_error(
    region_builder: SummaryQueryBuilder,
) -> None:
    # Pinned odd behavior: #1513 tracks the fix.
    with pytest.raises(KeyError, match="chr7"):
        region_builder._build_region_bin_heuristic([Region("chr7", 1, 10)])


def test_region_bins_without_reference_genome_raises_assertion_error(
    families: FamiliesData,
) -> None:
    # Pinned odd behavior: #1513 tracks the fix.
    builder = _summary_region_builder(families, REGION_BIN_CONFIG, None)

    with pytest.raises(AssertionError):
        builder._build_region_bin_heuristic([Region("chr1", 1, 10)])
