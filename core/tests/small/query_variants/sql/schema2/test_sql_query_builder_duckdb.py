# pylint: disable=W0621,C0114,C0116,W0212,W0613
from dataclasses import replace
from typing import Any, cast

import pytest
from gain.utils.regions import Region
from sqlglot import parse_one

from gpf.duckdb_storage.duckdb2_variants import DuckDb2Runner, DuckDb2Variants
from gpf.genotype_storage.genotype_storage_registry import (
    GenotypeStorageRegistry,
)
from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.query_variants.sql.schema2.sql_query_builder import (
    SqlQueryBuilder,
    TagsQuery,
)
from gpf.studies.study import GenotypeDataStudy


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
