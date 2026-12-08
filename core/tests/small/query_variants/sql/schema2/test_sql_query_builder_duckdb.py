# pylint: disable=W0621,C0114,C0116,W0212,W0613
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import duckdb
import pytest
from gain.genomic_resources.testing import (
    setup_genome,
    setup_pedigree,
    setup_vcf,
)
from gain.utils.regions import Region
from sqlglot import parse_one
from sqlglot.errors import TokenError

from gpf.duckdb_storage.duckdb2_variants import DuckDb2Runner, DuckDb2Variants
from gpf.genotype_storage.genotype_storage_registry import (
    GenotypeStorageRegistry,
)
from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.parquet.partition_descriptor import PartitionDescriptor
from gpf.query_variants.sql.schema2.sql_query_builder import (
    Db2Layout,
    SqlQueryBuilder,
    TagsQuery,
)
from gpf.studies.study import GenotypeDataStudy
from gpf.testing.import_helpers import vcf_study


@pytest.fixture
def t4c8_storage_registry(
    t4c8_instance: GPFInstance,
    t4c8_study_1: GenotypeDataStudy,
) -> GenotypeStorageRegistry:
    duckdb_variants = cast(
        DuckDb2Variants,
        t4c8_study_1.backend,
    )
    duckdb_variants\
        .query_builder.GENE_REGIONS_HEURISTIC_EXTEND = 0  # pyright: ignore
    return cast(GenotypeStorageRegistry, t4c8_instance.genotype_storages)


@pytest.fixture
def query_builder(
    t4c8_study_1: GenotypeDataStudy,
    duckdb2_variants: DuckDb2Variants,
) -> SqlQueryBuilder:
    duckdb2_variants = cast(
        DuckDb2Variants,
        t4c8_study_1.backend,
    )
    sql_query_builder = duckdb2_variants.query_builder
    assert sql_query_builder.GENE_REGIONS_HEURISTIC_EXTEND == 0
    return sql_query_builder


@pytest.mark.parametrize("params, count", [
    ({"regions": [Region("chr1")]}, 3),
    ({"regions": [Region("chr1", None, 55)]}, 1),
    ({"regions": [Region("chr1", 55, None)]}, 2),
    ({"genes": ["t4"]}, 1),
    ({"genes": ["c8"]}, 2),
    ({"effect_types": ["missense"]}, 1),
    ({"effect_types": ["synonymous"]}, 3),
    ({"frequency_filter": [("af_allele_freq", (None, 15.0))]}, 3),
    ({"frequency_filter": [("af_allele_freq", (15.0, None))]}, 1),
    ({"real_attr_filter": [("af_allele_count", (None, 1))]}, 3),
    ({"real_attr_filter": [("af_allele_count", (1, None))]}, 3),
    ({"real_attr_filter": [("af_allele_count", (1, 1))]}, 3),
    ({"real_attr_filter": [("af_allele_count", (2, None))]}, 1),
    ({"real_attr_filter": [("af_allele_count", (2, 2))]}, 1),
    ({"limit": 1}, 1),
    ({"limit": 2}, 2),
    ({"variant_type": "sub"}, 3),
    ({"variant_type": "ins"}, 0),
    ({"variant_type": "del"}, 0),
    ({"variant_type": "sub or del"}, 3),
])
def test_query_summary_variants_counting(
    params: dict[str, Any],
    count: int,
    t4c8_study_1: GenotypeDataStudy,
    t4c8_storage_registry: GenotypeStorageRegistry,
) -> None:
    svs = list(
        t4c8_storage_registry.query_summary_variants(
            [t4c8_study_1.study_id], params),
    )
    assert len(svs) == count


@pytest.mark.xfail(
    strict=True,
    raises=duckdb.BinderException,
    reason="DuckDB cannot bind the unknown numeric attribute no_such",
)
def test_unknown_real_attribute_makes_conjunction_false(
    t4c8_study_1: GenotypeDataStudy,
) -> None:
    variants = cast(DuckDb2Variants, t4c8_study_1.backend)
    queries = variants.query_builder.build_summary_variants_query(
        real_attr_filter=[
            ("no_such", (1.0, 2.0)),
            ("af_allele_freq", (0.1, None)),
        ],
    )

    sql, = queries
    with variants.connection_factory.connect().cursor() as cursor:
        rows = cursor.execute(sql).fetchall()

    assert rows == []


@pytest.mark.xfail(
    strict=True,
    raises=duckdb.BinderException,
    reason="DuckDB cannot bind the standalone unknown numeric attribute",
)
def test_standalone_unknown_real_attribute_matches_no_rows(
    t4c8_study_1: GenotypeDataStudy,
) -> None:
    variants = cast(DuckDb2Variants, t4c8_study_1.backend)
    sql, = variants.query_builder.build_summary_variants_query(
        real_attr_filter=[("no_such", (1.0, 2.0))],
    )

    with variants.connection_factory.connect().cursor() as cursor:
        rows = cursor.execute(sql).fetchall()

    assert rows == []


@pytest.mark.parametrize("values", [
    pytest.param(
        ["x"], id="string-values",
        marks=pytest.mark.xfail(
            strict=True,
            raises=duckdb.BinderException,
            reason="DuckDB cannot bind the unknown categorical attribute",
        ),
    ),
    pytest.param(
        [1, "x"], id="mixed-values",
        marks=pytest.mark.xfail(
            strict=True,
            raises=TypeError,
            reason="The builder validates values for an unknown attribute",
        ),
    ),
])
def test_unknown_categorical_attribute_matches_no_rows(
    t4c8_study_1: GenotypeDataStudy,
    values: Any,
) -> None:
    variants = cast(DuckDb2Variants, t4c8_study_1.backend)

    sql, = variants.query_builder.build_summary_variants_query(
        categorical_attr_filter=[("unknown_attr", values)],
    )
    with variants.connection_factory.connect().cursor() as cursor:
        rows = cursor.execute(sql).fetchall()

    assert rows == []


@pytest.mark.parametrize("params, count", [
    ({"regions": [Region("chr1")]}, 4),
    ({"regions": [Region("chr1", None, 55)]}, 1),
    ({"regions": [Region("chr1", 55, None)]}, 3),
    ({"genes": ["t4"]}, 1),
    ({"genes": ["c8"]}, 3),
    ({"effect_types": ["missense"]}, 2),
    ({"effect_types": ["synonymous"]}, 3),
    ({"frequency_filter": [("af_allele_freq", (None, 15.0))]}, 3),
    ({"frequency_filter": [("af_allele_freq", (15.0, None))]}, 2),
    ({"real_attr_filter": [("af_allele_count", (None, 1))]}, 3),
    ({"real_attr_filter": [("af_allele_count", (1, None))]}, 4),
    ({"real_attr_filter": [("af_allele_count", (1, 1))]}, 3),
    ({"real_attr_filter": [("af_allele_count", (2, None))]}, 2),
    ({"real_attr_filter": [("af_allele_count", (2, 2))]}, 2),
    ({"limit": 1}, 1),
    ({"limit": 2}, 2),
    ({"variant_type": "sub"}, 4),
    ({"variant_type": "ins"}, 0),
    ({"variant_type": "del"}, 0),
    ({"variant_type": "sub or del"}, 4),
])
def test_query_family_variants_counting(
    params: dict[str, Any],
    count: int,
    t4c8_study_1: GenotypeDataStudy,
    t4c8_storage_registry: GenotypeStorageRegistry,
) -> None:
    fvs = list(t4c8_storage_registry.query_variants(
        [(t4c8_study_1.study_id, params)]))
    assert len(fvs) == count


@pytest.mark.parametrize("params, count", [
    ({"tags_query": TagsQuery(selected_family_tags=["tag_trio_family"])}, 4),
    ({"tags_query": TagsQuery(selected_family_tags=["tag_quad_family"])}, 0),
    ({"tags_query": TagsQuery(deselected_family_tags=["tag_trio_family"])}, 0),
    ({"tags_query": TagsQuery(deselected_family_tags=["tag_quad_family"])}, 4),
    (
        {
            "tags_query": TagsQuery(selected_family_tags=["tag_trio_family"]),
            "person_ids": ["ch1", "ch3"],
        }, 3,
    ),
])
def test_family_tag_queries_working(
    params: dict[str, Any],
    count: int,
    t4c8_study_1: GenotypeDataStudy,
    t4c8_storage_registry: GenotypeStorageRegistry,
) -> None:
    fvs = list(t4c8_storage_registry.query_variants(
        [(t4c8_study_1.study_id, params)]))
    assert len(fvs) == count


def test_family_id_with_quote_matches_no_family_rows(
    t4c8_study_1: GenotypeDataStudy,
) -> None:
    variants = cast(DuckDb2Variants, t4c8_study_1.backend)
    queries = variants.query_builder.build_family_variants_query(
        family_ids=["f1' OR '1' = '1"],
    )

    rows = []
    with variants.connection_factory.connect().cursor() as cursor:
        for query in queries:
            rows.extend(cursor.execute(query).fetchall())

    assert len(rows) == 0


@pytest.mark.parametrize("chrom", [
    pytest.param(
        "ctg%41", id="percent-escaped",
        marks=pytest.mark.xfail(
            strict=True,
            raises=AssertionError,
            reason="The bin filter misses the decoded Hive partition value",
        ),
    ),
    pytest.param(
        "ctg'1", id="single-quote",
        marks=pytest.mark.xfail(
            strict=True,
            raises=TokenError,
            reason="The region bin literal contains an unescaped single quote",
        ),
    ),
])
def test_hive_bin_keeps_matching_summary_allele(
    tmp_path: Path,
    t4c8_study_1: GenotypeDataStudy,
    chrom: str,
) -> None:
    genome = setup_genome(tmp_path / "genome.fa", f">{chrom}\nACGT\n")
    partition = tmp_path / f"region_bin={chrom}_0"
    partition.mkdir()
    parquet_path = str(partition / "alleles.parquet")
    query_builder = cast(DuckDb2Variants, t4c8_study_1.backend).query_builder
    builder = SqlQueryBuilder(
        Db2Layout(None, "study", "pedigree", "alleles", "family", "meta"),
        schema=query_builder.schema,
        families=query_builder.families,
        gene_models=query_builder.gene_models,
        reference_genome=genome,
        partition_descriptor=PartitionDescriptor(
            chromosomes=[chrom], region_length=100),
    )
    with duckdb.connect() as connection:
        connection.sql("""
            SELECT ? AS chromosome, 1 AS position, 1 AS end_position,
                   0 AS bucket_index, 0 AS summary_index, 1 AS allele_index,
                   'matching allele' AS summary_variant_data
        """, params=[chrom]).write_parquet(parquet_path)
        connection.read_parquet(
            parquet_path, hive_partitioning=True,
        ).create_view("alleles")

        queries = builder.build_summary_variants_query(
            regions=[Region(chrom, 1, 1)])
        assert len(queries) == 1
        rows = connection.execute(queries[0]).fetchall()

    assert rows == [(0, 0, 1, "matching allele")]


@pytest.fixture
def mixed_tag_study(
    tmp_path: Path, t4c8_instance: GPFInstance,
) -> GenotypeDataStudy:
    pedigree = setup_pedigree(
        tmp_path / "tags.ped",
        """
        familyId personId dadId momId sex status role
        trio     mom      0     0     2   1      mom
        trio     dad      0     0     1   1      dad
        trio     child    dad   mom   2   2      prb
        trio2    mom2     0     0     2   1      mom
        trio2    dad2     0     0     1   1      dad
        trio2    child2   dad2  mom2  2   2      prb
        single   proband  0     0     2   2      prb
        """)
    vcf = setup_vcf(
        tmp_path / "tags.vcf.gz",
        """
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=chr1>
        """
        "        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT "
        "mom dad child proband mom2 dad2 child2\n"
        "        chr1 54 . T C . . . GT 0/0 0/0 0/1 0/1 0/0 0/0 0/1\n",
    )
    return cast(GenotypeDataStudy, vcf_study(
        tmp_path, "mixed_tags", pedigree, [vcf], gpf_instance=t4c8_instance))


@pytest.mark.parametrize(("family_ids", "expected"), [
    pytest.param(["single"], [], id="disjoint"),
    pytest.param(["single", "trio"], ["trio"], id="overlap"),
    pytest.param(["trio", "unknown", "trio"], ["trio"], id="duplicate-unknown"),
])
def test_family_tag_query_intersects_explicit_ids(
    mixed_tag_study: GenotypeDataStudy,
    family_ids: list[str],
    expected: list[str],
) -> None:
    tags = TagsQuery(selected_family_tags=["tag_trio_family"])

    variants = mixed_tag_study.query_variants(
        family_ids=family_ids, tags_query=tags)

    assert [variant.family_id for variant in variants] == expected


def test_empty_family_tag_query_preserves_explicit_ids(
    mixed_tag_study: GenotypeDataStudy,
) -> None:
    variants = mixed_tag_study.query_variants(
        family_ids=["single"], tags_query=TagsQuery())

    assert [variant.family_id for variant in variants] == ["single"]


@pytest.mark.xfail(
    strict=True,
    raises=OSError,
    reason="Categorical family IDs bind to the summary table",
)
def test_family_queries_match_a_categorical_family_id(
    t4c8_study_1: GenotypeDataStudy,
) -> None:
    family_id = "f1.1"
    expected = list(t4c8_study_1.query_variants(family_ids=[family_id]))
    assert expected

    variants = list(t4c8_study_1.query_variants(
        categorical_attr_filter=[("family_id", [family_id])],
    ))

    assert [variant.family_id for variant in variants] == [
        variant.family_id for variant in expected
    ]


@pytest.mark.parametrize(("limit", "sql_limit"), [
    (None, None), (-1, None), (0, "0"), (1, "10"), (4, "40"),
])
def test_family_runner_preserves_the_sql_limit_policy(
    t4c8_study_1: GenotypeDataStudy,
    limit: int | None,
    sql_limit: str | None,
) -> None:
    variants = cast(DuckDb2Variants, t4c8_study_1.backend)

    runner = variants.build_family_variants_query_runner(limit=limit)

    assert isinstance(runner, DuckDb2Runner)
    sql, = runner.query
    clause = parse_one(sql, read="duckdb").args.get("limit")
    assert (clause.expression.this if clause is not None else None) == sql_limit


@pytest.mark.parametrize("table", ["family", "summary"])
def test_family_runner_warns_when_a_variant_table_is_missing(
    t4c8_study_1: GenotypeDataStudy,
    table: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    backend = cast(DuckDb2Variants, t4c8_study_1.backend)
    variants = DuckDb2Variants(
        backend.connection_factory,
        replace(backend.layout, **{table: None}),
        backend.gene_models,
        backend.reference_genome,
    )

    runner = variants.build_family_variants_query_runner(
        tags_query=TagsQuery(selected_family_tags=["tag_trio_family"]),
    )

    assert runner is None
    assert "no summary of family table defined" in caplog.text
