# Pytest passes fixtures as arguments of the same name (W0621). The test
# names describe each test, so the tests carry no docstrings (C0114, C0116).
# pylint: disable=W0621,C0114,C0116
from typing import Any, cast

import pytest
from gain.genomic_resources.gene_models.gene_models import GeneModels
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.utils.regions import Region
from lark.exceptions import UnexpectedEOF
from sqlglot import exp

from gpf.pedigrees.families_data import FamiliesData
from gpf.query_variants.sql.schema2.sql_query_builder import (
    Db2Layout,
    SqlQueryBuilder,
)

from .test_sql_query_builder import (
    FAMILY_VARIANT_SCHEMA,
    PEDIGREE_SCHEMA,
    SUMMARY_ALLELE_SCHEMA,
)

BASE = "SELECT * FROM summary_table AS sa"
ALLELE = "sa.allele_index > 0"
REGION = (
    "(sa.chromosome = 'chr1' AND NOT "
    "(COALESCE(sa.end_position, sa.position) < 5 OR sa.position > 10))"
)
GENE_REGION = (
    "(sa.chromosome = 'chrG' AND NOT "
    "(COALESCE(sa.end_position, sa.position) < 1 OR sa.position > 2))"
)
ULTRA_RARE = "(sa.af_allele_count <= 1 OR sa.af_allele_count IS NULL)"


class GeneRegionsRecorder:
    """Stand-in for `build_gene_regions` that records each call."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], list[Region] | None]] = []

    def __call__(
        self, genes: list[str], regions: list[Region] | None,
    ) -> list[Region] | None:
        self.calls.append((genes, regions))
        if genes:
            return [Region("chrG", 1, 2)]
        return regions


@pytest.fixture
def builder() -> SqlQueryBuilder:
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
        partition_descriptor=None,
        families=cast(FamiliesData, object()),
        gene_models=cast(GeneModels, object()),
        reference_genome=cast(ReferenceGenome, object()),
    )


@pytest.fixture
def recorder(
    builder: SqlQueryBuilder, monkeypatch: pytest.MonkeyPatch,
) -> GeneRegionsRecorder:
    rec = GeneRegionsRecorder()
    monkeypatch.setattr(builder, "build_gene_regions", rec)
    return rec


def cte_sql(query: exp.Select, name: str) -> str:
    for cte in query.ctes:
        if cte.alias == name:
            return str(cte.this.sql())
    raise KeyError(name)


def effects_query(base_where: str, summary_where: str) -> str:
    return "".join([
        "WITH summary_base AS (",
        BASE, " WHERE ", base_where, "), ",
        "summary_effects AS (",
        "SELECT *, UNNEST(sa.effect_gene) AS eg ",
        "FROM summary_base AS sa), ",
        "summary AS (",
        "SELECT * FROM summary_effects WHERE ", summary_where, ") ",
        "SELECT * FROM summary",
    ])


# the allele index filter


def test_no_argument_keeps_only_non_reference_alleles(
    builder: SqlQueryBuilder,
) -> None:
    assert builder.summary_query().sql() == f"{BASE} WHERE {ALLELE}"


@pytest.mark.parametrize(
    ("return_reference", "return_unknown"),
    [(True, None), (None, True), (True, True)],
)
def test_return_reference_or_unknown_drops_the_allele_filter(
    builder: SqlQueryBuilder,
    return_reference: bool | None,
    return_unknown: bool | None,
) -> None:
    query = builder.summary_query(
        return_reference=return_reference,
        return_unknown=return_unknown,
    )

    assert query.sql() == BASE


def test_false_return_reference_keeps_the_allele_filter(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.summary_query(
        return_reference=False, return_unknown=False)

    assert query.sql() == f"{BASE} WHERE {ALLELE}"


# filters that add nothing


@pytest.mark.parametrize(
    "kwargs",
    [
        {"ultra_rare": False},
        {"ultra_rare": None},
        {"real_attr_filter": []},
        {"categorical_attr_filter": []},
        {"frequency_filter": []},
    ],
)
def test_falsy_filters_add_nothing(
    builder: SqlQueryBuilder, kwargs: dict[str, Any],
) -> None:
    query = builder.summary_query(**kwargs)

    assert query.sql() == f"{BASE} WHERE {ALLELE}"


# single filters


def test_ultra_rare_adds_the_allele_count_filter(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.summary_query(ultra_rare=True)

    assert query.sql() == f"{BASE} WHERE {ULTRA_RARE} AND {ALLELE}"


def test_empty_regions_match_nothing(builder: SqlQueryBuilder) -> None:
    query = builder.summary_query(regions=[])

    assert query.sql() == f"{BASE} WHERE 1 = 0 AND {ALLELE}"


def test_region_filter_uses_the_summary_columns(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.summary_query(regions=[Region("chr1", 5, 10)])

    assert query.sql() == f"{BASE} WHERE {REGION} AND {ALLELE}"


def test_variant_type_adds_the_bit_mask_filter(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.summary_query(variant_type="sub")

    assert query.sql() == (
        f"{BASE} WHERE (sa.variant_type & 1) <> 0 AND {ALLELE}")


def test_empty_variant_type_raises_the_parser_error(
    builder: SqlQueryBuilder,
) -> None:
    with pytest.raises(UnexpectedEOF):
        builder.summary_query(variant_type="")


def test_all_filters_nest_in_the_order_of_the_code(
    builder: SqlQueryBuilder,
) -> None:
    real = builder.real_attr([("af_parents_called", (1.0, 2.0))]).sql()
    categorical = builder.categorical_attr(
        [("reference", ["A"])]).sql()
    frequency = builder.frequency([("af_allele_freq", (None, 3.0))]).sql()

    query = builder.summary_query(
        regions=[Region("chr1", 5, 10)],
        real_attr_filter=[("af_parents_called", (1.0, 2.0))],
        categorical_attr_filter=[("reference", ["A"])],
        frequency_filter=[("af_allele_freq", (None, 3.0))],
        ultra_rare=True,
        variant_type="sub",
    )

    expected = [
        REGION, real, categorical, frequency, ULTRA_RARE,
        "(sa.variant_type & 1) <> 0", ALLELE,
    ]
    operands = []
    nested = query.args["where"].this
    for _ in range(6):
        assert isinstance(nested, exp.And)
        operands.append(nested.expression)
        nested = nested.this.unnest()
    operands.append(nested)
    assert [op.unnest().sql() for op in reversed(operands)] == [
        exp.condition(e).unnest().sql() for e in expected
    ]


# genes and effect types


def test_genes_replace_the_regions_and_build_the_ctes(
    builder: SqlQueryBuilder, recorder: GeneRegionsRecorder,
) -> None:
    query = builder.summary_query(genes=["g1"])

    assert recorder.calls == [(["g1"], None)]
    assert query.sql() == effects_query(
        f"{GENE_REGION} AND {ALLELE}",
        "eg.effect_gene_symbols = 'g1'",
    )


def test_genes_pass_the_regions_to_build_gene_regions(
    builder: SqlQueryBuilder, recorder: GeneRegionsRecorder,
) -> None:
    region = Region("chr1", 5, 10)

    query = builder.summary_query(genes=["g1"], regions=[region])

    assert recorder.calls == [(["g1"], [region])]
    base = cte_sql(query, "summary_base")
    assert GENE_REGION in base
    assert "'chr1'" not in base


def test_empty_genes_still_build_the_ctes(
    builder: SqlQueryBuilder, recorder: GeneRegionsRecorder,
) -> None:
    query = builder.summary_query(genes=[])

    assert recorder.calls == [([], None)]
    assert cte_sql(query, "summary_base") == f"{BASE} WHERE {ALLELE}"
    assert cte_sql(query, "summary") == (
        "SELECT * FROM summary_effects "
        "WHERE eg.effect_gene_symbols IS NULL")
    assert query.sql().endswith("SELECT * FROM summary")


def test_effect_types_build_the_ctes_without_gene_regions(
    builder: SqlQueryBuilder, recorder: GeneRegionsRecorder,
) -> None:
    query = builder.summary_query(effect_types=["missense"])

    assert recorder.calls == []
    assert query.sql() == effects_query(
        ALLELE, "eg.effect_types IN ('missense')")


def test_empty_effect_types_build_the_ctes(
    builder: SqlQueryBuilder, recorder: GeneRegionsRecorder,
) -> None:
    query = builder.summary_query(effect_types=[])

    assert recorder.calls == []
    assert query.sql() == effects_query(
        ALLELE, "eg.effect_types IS NULL")


def test_genes_and_effect_types_filter_the_summary_cte(
    builder: SqlQueryBuilder, recorder: GeneRegionsRecorder,
) -> None:
    query = builder.summary_query(genes=["g1"], effect_types=["missense"])

    assert recorder.calls == [(["g1"], None)]
    assert cte_sql(query, "summary") == (
        "SELECT * FROM summary_effects WHERE "
        "eg.effect_gene_symbols = 'g1' "
        "AND eg.effect_types IN ('missense')")


def test_no_genes_and_no_effect_types_build_no_cte(
    builder: SqlQueryBuilder, recorder: GeneRegionsRecorder,
) -> None:
    query = builder.summary_query(regions=[Region("chr1", 5, 10)])

    assert recorder.calls == []
    assert query.ctes == []
