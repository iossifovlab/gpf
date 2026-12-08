# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pytest
from gain.genomic_resources.gene_models.gene_models import GeneModels
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.utils.regions import Region
from sqlglot import diff, exp, parse_one
from sqlglot.diff import Keep
from sqlglot.executor import execute
from sqlglot.expressions import replace_placeholders
from sqlglot.schema import Schema, ensure_schema

from gpf.parquet.partition_descriptor import PartitionDescriptor
from gpf.pedigrees.families_data import FamiliesData
from gpf.query_variants.sql.schema2.sql_query_builder import (
    Db2Layout,
    QueryHeuristics,
    RealAttrFilterType,
    SqlQueryBuilder,
)

FAMILY_VARIANT_SCHEMA = {
    "bucket_index": "int",
    "summary_index": "int",
    "allele_index": "int",
    "sj_index": "int",
    "family_index": "int",
    "family_id": "string",
    "is_denovo": "tinyint",
    "allele_in_sexes": "tinyint",
    "allele_in_statuses": "tinyint",
    "allele_in_roles": "int",
    "inheritance_in_members": "smallint",
    "allele_in_members": "array<string>",
    "family_variant_data": "string",
    "region_bin": "string",
    "frequency_bin": "int",
    "coding_bin": "int",
    "family_bin": "int",
}

SUMMARY_ALLELE_SCHEMA = {
    "bucket_index": "int",
    "summary_index": "int",
    "allele_index": "int",
    "sj_index": "int",
    "chromosome": "string",
    "position": "int",
    "end_position": "int",
    "effect_gene": "array<struct<effect_gene_symbols:string,"
    "effect_types:string>>",
    "variant_type": "tinyint",
    "transmission_type": "tinyint",
    "reference": "string",
    "af_allele_count": "int",
    "af_allele_freq": "float",
    "af_parents_called": "int",
    "af_parents_freq": "float",
    "summary_variant_data": "string",
    "region_bin": "string",
    "frequency_bin": "int",
    "coding_bin": "int",
}

PEDIGREE_SCHEMA = {
    "family_id": "string",
    "person_id": "string",
    "dad_id": "string",
    "mom_id": "string",
    "sex": "tinyint",
    "status": "tinyint",
    "role": "int",
    "sample_id": "string",
    "generated": "boolean",
    "layout": "string",
    "not_sequenced": "boolean",
    "tag_multiplex_family": "string",
    "tag_simplex_family": "string",
    "tag_quad_family": "string",
    "tag_family_type": "string",
    "tag_affected_prb_family": "string",
    "tag_affected_mom_family": "string",
    "tag_missing_dad_family": "string",
    "tag_control_family": "string",
    "tags": "string",
    "tag_missing_mom_family": "string",
    "tag_affected_dad_family": "string",
    "tag_nuclear_family": "string",
    "tag_trio_family": "string",
    "tag_affected_sib_family": "string",
    "tag_family_type_full": "string",
    "member_index": "string",
    "tag_male_prb_family": "string",
    "tag_female_prb_family": "string",
}


@pytest.fixture
def sql_schema() -> Schema:
    return ensure_schema(
        {
            "summary_table": SUMMARY_ALLELE_SCHEMA,
            "family_table": FAMILY_VARIANT_SCHEMA,
            "pedigree_table": PEDIGREE_SCHEMA,
        },
    )


def test_family_query_rejects_a_nonnumeric_real_attribute_bound(
    sql_builder: SqlQueryBuilder,
) -> None:
    with pytest.raises(ValueError, match="bound"):
        sql_builder.build_family_variants_query(
            real_attr_filter=[("af_allele_freq", ("invalid", 1.0))],
        )


@pytest.mark.parametrize("query_kind", ["family", "summary"])
def test_single_query_keeps_the_requested_sql_limit(
    sql_builder: SqlQueryBuilder,
    query_kind: str,
) -> None:
    limit = 100
    build_query = (
        sql_builder.build_family_variants_query if query_kind == "family"
        else sql_builder.build_summary_variants_query
    )

    sql, = build_query(limit=limit)

    clause = parse_one(sql, read="duckdb").args["limit"]
    assert clause.expression.this == str(limit)


@pytest.fixture
def sql_builder(
    sql_schema: Schema,
    t4c8_genes: GeneModels,
    t4c8_genome: ReferenceGenome,
    t4c8_families_1: FamiliesData,
) -> SqlQueryBuilder:
    db_layout = Db2Layout(
        db="test_db",
        study="test_study",
        pedigree="pedigree_table",
        summary="summary_table",
        family="family_table",
        meta="meta_table",

    )
    return SqlQueryBuilder(
        db_layout=db_layout,
        schema=sql_schema,
        gene_models=t4c8_genes,
        reference_genome=t4c8_genome,
        partition_descriptor=None,
        families=t4c8_families_1,
    )


@pytest.fixture
def sql_builder_with_descriptor(
    sql_schema: Schema,
    t4c8_genes: GeneModels,
    t4c8_genome: ReferenceGenome,
    t4c8_families_1: FamiliesData,
) -> SqlQueryBuilder:
    db_layout = Db2Layout(
        db="test_db",
        study="test_study",
        pedigree="pedigree_table",
        summary="summary_table",
        family="family_table",
        meta="meta_table",

    )

    partition_descriptor = PartitionDescriptor.parse_dict({
        "region_bin": {
            "chromosomes": ["chr1", "chr2"],
            "region_length": 10,
            "integer_region_bins": True,
        },
        "frequency_bin": {
            "rare_boundary": 5,
        },
        "coding_bin": {"coding_effect_types": ["frame-shift"]},
        "family_bin": {
            "family_bin_size": 10,
        },
    })
    return SqlQueryBuilder(
        db_layout=db_layout,
        schema=sql_schema,
        gene_models=t4c8_genes,
        reference_genome=t4c8_genome,
        partition_descriptor=partition_descriptor,
        families=t4c8_families_1,
    )


def sql_equal(
    q1: exp.Expression,
    q2: exp.Expression,
) -> bool:
    edit = diff(q1, q2)
    return sum(
        0 if isinstance(e, Keep) else 1
        for e in edit
    ) == 0


def test_summary_replace_table(sql_builder: SqlQueryBuilder) -> None:
    assert sql_builder is not None
    query = sql_builder.summary_base()
    q = exp.replace_tables(
        query,
        {"summary_table": "summary2"},
    )
    assert q.sql(pretty=False) == (
        "SELECT * FROM summary2 AS sa /* summary_table */"
    )


def test_region_bins_condition(sql_builder: SqlQueryBuilder) -> None:
    rb = sql_builder.region_bins(
        "sa", ["'chr1_0'", "'chr1_1'"],
    )
    assert rb.sql(pretty=False) == "sa.region_bin IN ('chr1_0', 'chr1_1')"


def test_integer_region_bins_use_numeric_literals(
    sql_builder_with_descriptor: SqlQueryBuilder,
) -> None:
    sql, = sql_builder_with_descriptor.build_summary_variants_query(
        regions=[Region("chr1", 1, 25)])

    bins, = parse_one(sql, read="duckdb").find_all(exp.In)
    assert bins.this == exp.column("region_bin", table="sa")
    assert {literal.sql() for literal in bins.expressions} == {"0", "1", "2"}


def test_regions_condition(sql_builder: SqlQueryBuilder) -> None:
    regs = sql_builder.regions(
        [Region("chr1", 1, 10)],
    )
    assert regs.sql(pretty=False) == (
        ":chromosome = 'chr1' "
        "AND NOT (COALESCE(:end_position, :position) < 1 "
        "OR :position > 10)"
    )
    assert replace_placeholders(
        regs,
        chromosome=exp.to_column("fa.chromosome"),
        position=exp.to_column("fa.position"),
        end_position=exp.to_column("fa.end_position"),
    ).sql(pretty=False) == (
        "fa.chromosome = 'chr1' "
        "AND NOT (COALESCE(fa.end_position, fa.position) < 1 "
        "OR fa.position > 10)"
    )


def test_real_attr_filter_simple(sql_builder: SqlQueryBuilder) -> None:
    raf = sql_builder._real_attr_filter(
        "attr1",
        (None, 1.0),
        is_frequency=False,
    )
    assert raf.sql() == "sa.attr1 <= 1.0"

    raf = sql_builder._real_attr_filter(
        "attr1",
        (None, 1.0),
        is_frequency=True,
    )
    assert raf.sql() == "sa.attr1 <= 1.0 OR sa.attr1 IS NULL"


@pytest.mark.parametrize(
    "regions,expected", [
        (None, 3),
        ([Region("chr1", 10, 20)], 1),
        ([Region("chr1", 12, 20)], 1),
        ([Region("chr1", 5, 12)], 1),
        ([Region("chr1", 49, 51)], 1),
        ([Region("chr1", 50, 51)], 1),
        ([Region("chr1", 49, 50)], 1),
        ([Region("chr1", 10, 30)], 2),
        ([Region("chr1", 10, 30), Region("chr1", 40, 50)], 3),
    ],
)
def test_summary_variants_regions_query(
    sql_builder: SqlQueryBuilder,
    regions: list[Region],
    expected: int,
) -> None:
    tables = {
        "summary_table": [
            {"bucket_index": 1, "summary_index": 1, "allele_index": 1,
             "summary_variant_data": "data1",
             "chromosome": "chr1", "position": 11, "end_position": 13},
            {"bucket_index": 1, "summary_index": 2, "allele_index": 1,
             "summary_variant_data": "data1",
             "chromosome": "chr1", "position": 30, "end_position": 33},
            {"bucket_index": 1, "summary_index": 3, "allele_index": 1,
             "summary_variant_data": "data1",
             "chromosome": "chr1", "position": 50, "end_position": None},
        ],
    }
    query = sql_builder.build_summary_variants_query(regions=regions)
    assert len(query) == 1
    result = execute(
        query[0],
        tables=tables)

    assert len(result) == expected


@pytest.mark.parametrize(
    "real_attr_filter,expected", [
        ([("af_allele_freq", (0.0, 1.0))], 1),
        ([("af_allele_freq", (None, 1.0))], 1),
        ([("af_allele_freq", (0.5, None))], 2),
        ([("af_allele_freq", (None, None))], 2),
    ],
)
def test_summary_variants_real_attr_query(
    sql_builder: SqlQueryBuilder,
    real_attr_filter: RealAttrFilterType,
    expected: int,
) -> None:
    tables = {
        "summary_table": [
            {"bucket_index": 1, "summary_index": 1, "allele_index": 1,
             "summary_variant_data": "data1",
             "af_allele_freq": 0.5},
            {"bucket_index": 1, "summary_index": 2, "allele_index": 1,
             "summary_variant_data": "data1",
             "af_allele_freq": None},
            {"bucket_index": 1, "summary_index": 3, "allele_index": 1,
             "summary_variant_data": "data1",
             "af_allele_freq": 50.0},

        ],
    }
    query = sql_builder.build_summary_variants_query(
        real_attr_filter=real_attr_filter,
    )
    assert len(query) == 1
    result = execute(
        query[0],
        tables=tables)

    assert len(result) == expected


@pytest.mark.parametrize(
    "frequency_filter,expected", [
        ([("af_allele_freq", (0.0, 1.0))], 1),
        ([("af_allele_freq", (None, 1.0))], 2),
        ([("af_allele_freq", (0.5, None))], 2),
        ([("af_allele_freq", (None, None))], 3),
    ],
)
def test_summary_variants_frequency_query(
    sql_builder: SqlQueryBuilder,
    frequency_filter: RealAttrFilterType,
    expected: int,
) -> None:
    tables = {
        "summary_table": [
            {"bucket_index": 1, "summary_index": 1, "allele_index": 1,
             "summary_variant_data": "data1",
             "af_allele_freq": 0.5},
            {"bucket_index": 1, "summary_index": 2, "allele_index": 1,
             "summary_variant_data": "data1",
             "af_allele_freq": None},
            {"bucket_index": 1, "summary_index": 3, "allele_index": 1,
             "summary_variant_data": "data1",
             "af_allele_freq": 50.0},

        ],
    }
    query = sql_builder.build_summary_variants_query(
        frequency_filter=frequency_filter,
    )
    assert len(query) == 1
    result = execute(
        query[0],
        tables=tables)

    assert len(result) == expected


def test_build_ultra_rare_where(
    sql_builder: SqlQueryBuilder,
) -> None:
    tables = {
        "summary_table": [
            {"bucket_index": 1, "summary_index": 1, "allele_index": 1,
             "summary_variant_data": "data1",
             "af_allele_count": 1},
            {"bucket_index": 1, "summary_index": 2, "allele_index": 1,
             "summary_variant_data": "data1",
             "af_allele_count": None},
            {"bucket_index": 1, "summary_index": 3, "allele_index": 1,
             "summary_variant_data": "data1",
             "af_allele_count": 50},

        ],
    }
    query = sql_builder.build_summary_variants_query(
        ultra_rare=True,
    )
    assert len(query) == 1
    result = execute(
        query[0],
        tables=tables)

    assert len(result) == 2


@pytest.mark.parametrize(
    "attr,value_range,is_frequency,expected", [
        (
            "tt", (None, 1.0),
            True,
            "sa.tt <= 1.0 OR sa.tt IS NULL",
        ),
        (
            "tt", (None, 1.0),
            False,
            "sa.tt <= 1.0",
        ),
        (
            "tt", (0.0, 1.0),
            True,
            "sa.tt >= 0.0 AND sa.tt <= 1.0",
        ),
        (
            "tt", (0.0, 1.0),
            False,
            "sa.tt >= 0.0 AND sa.tt <= 1.0",
        ),
        (
            "tt", (0.0, None),
            True,
            "sa.tt >= 0.0",
        ),
        (
            "tt", (0.0, None),
            False,
            "sa.tt >= 0.0",
        ),
        (
            "tt", (None, None),
            True,
            "1 = 1",
        ),
        (
            "tt", (None, None),
            False,
            "NOT sa.tt IS NULL",
        ),
    ],
)
def test_real_attr_filter(
    attr: str,
    value_range: tuple[float | None, float | None],
    is_frequency: bool,
    expected: str,
    sql_builder: SqlQueryBuilder,
) -> None:
    clause = sql_builder._real_attr_filter(
        attr,
        value_range,
        is_frequency=is_frequency,
    )
    assert clause.sql() == expected


def test_real_attr_conjoins_separate_attributes(
    sql_builder: SqlQueryBuilder,
) -> None:
    clause = sql_builder.real_attr([
        ("af_allele_count", (1.0, 3.0)),
        ("af_allele_freq", (0.1, None)),
    ])

    assert clause.sql() == (
        "(sa.af_allele_count >= 1.0 AND sa.af_allele_count <= 3.0) "
        "AND sa.af_allele_freq >= 0.1"
    )


@pytest.mark.xfail(reason="SQLGlot executor does not support UNNEST")
def test_sqlglot_nested_schema_experiments(
    sql_builder: SqlQueryBuilder,
) -> None:
    tables = {
        "summary_table": [
            {"bucket_index": 1, "summary_index": 1, "allele_index": 1,
             "summary_variant_data": "data1",
             "chromosome": "chr1",
             "position": 11, "end_position": 13,
             "effect_gene": [
                 {"effect_gene_symbols": "A", "effect_types": "B"},
                 {"effect_gene_symbols": "C", "effect_types": "D"},
             ]},
            {"bucket_index": 1, "summary_index": 1, "allele_index": 1,
             "summary_variant_data": "data1",
             "chromosome": "chr1",
             "position": 30, "end_position": 33,
             "effect_gene": [
                 {"effect_gene_symbols": "E", "effect_types": "F"},
                 {"effect_gene_symbols": "G", "effect_types": "H"},
             ]},
            {"bucket_index": 1, "summary_index": 1, "allele_index": 1,
             "summary_variant_data": "data1",
             "chromosome": "chr1",
             "position": 50, "end_position": None,
             "effect_gene": [
                 {"effect_gene_symbols": "I", "effect_types": "J"},
                 {"effect_gene_symbols": "K", "effect_types": "L"},
             ]},
        ],
    }
    query = sql_builder.build_summary_variants_query(
        genes=["A", "I"])

    assert len(query) == 1

    result = execute(
        query[0],
        tables=tables)

    assert len(result) == 2


@pytest.mark.xfail(reason="SQLGlot executor does not support UNNEST")
def test_sqlglot_nested_schema_experiments_array() -> None:
    tables = {
        "a": [
            {"id": 1, "b": [1, 2, 3]},
            {"id": 2, "b": [2, 4, 6]},
        ],
    }
    query = parse_one(
        """
        SELECT id, bb
        FROM a, UNNEST(b) as bb
        """,
        dialect="bigquery",
    )
    result = execute(
        query,
        tables=tables)

    assert len(result) == 2


@pytest.mark.parametrize(
    "inheritance,expected", [
        (
            [
                "any([denovo,mendelian])",
                "not possible_denovo and not possible_omission",
            ],
            False,
        ),
        (
            [
                "any([denovo])",
            ],
            True,
        ),
        (
            [
                "denovo and not possible_denovo",
            ],
            True,
        ),
    ])
def test_check_inheritance_denovo_only(
    inheritance: list[str],
    expected: bool,
    sql_builder: SqlQueryBuilder,
) -> None:
    result = sql_builder.check_inheritance_denovo_only(inheritance)
    assert result == expected


def test_check_roles_denovo_only_works_with_zygosity(
    sql_builder: SqlQueryBuilder,
) -> None:
    result = sql_builder.check_roles_denovo_only(
        "prb~homozygous and (not mom and not dad)",
    )
    assert result is True


@pytest.mark.parametrize(
    "region_bins,coding_bins,frequency_bins,family_bins,expected_count",
    [
        ([], [], [], [], 21),
        ([], ["1"], ["0"], ["0"], 1),   # no
        ([], ["1"], ["0"], [], 1),      # no
        ([], ["1"], ["1"], ["0"], 1),   # no
        ([], ["1"], ["1"], [], 1),      # no
        ([], ["1"], ["2"], ["0"], 1),   # no
        ([], ["1"], ["2"], [], 21),     # yes
        ([], ["1"], ["3"], ["0"], 21),  # yes
        ([], ["1"], ["3"], [], 21),     # yes
        ([], ["0"], ["0"], ["0"], 1),   # no
        ([], ["0"], ["0"], [], 1),      # no
        ([], ["0"], ["1"], ["0"], 21),  # no
        ([], ["0"], ["1"], [], 21),     # no
        ([], ["0"], ["2"], ["0"], 21),  # yes
        ([], ["0"], ["2"], [], 21),     # yes
        ([], ["0"], ["3"], ["0"], 21),  # yes
        ([], ["0"], ["3"], [], 21),     # yes
    ],
)
def test_batched_heuristics(
    sql_builder_with_descriptor: SqlQueryBuilder,
    region_bins: list[str],
    coding_bins: list[str],
    frequency_bins: list[str],
    family_bins: list[str],
    expected_count: int,
) -> None:
    heuristics = QueryHeuristics(
        region_bins,
        coding_bins,
        frequency_bins,
        family_bins,
    )

    batched = sql_builder_with_descriptor.calc_batched_heuristics(heuristics)
    assert len(batched) == expected_count, heuristics
