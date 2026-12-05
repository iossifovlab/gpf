# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib

import pandas as pd
import pytest
from gain.utils.regions import Region
from sqlglot import exp, parse_one

from gpf.duckdb_storage.duckdb_variants import DuckDbQueryDialect
from gpf.pedigrees.families_data import FamiliesData
from gpf.query_variants.sql.schema2.base_query_builder import (
    BaseQueryBuilder,
    Dialect,
)
from gpf.query_variants.sql.schema2.family_builder import FamilyQueryBuilder
from gpf.query_variants.sql.schema2.summary_builder import SummaryQueryBuilder
from gpf.variants.attributes import Role, Sex, Status

FAMILY_VARIANT_SCHEMA = {
    "bucket_index": "int",
    "summary_index": "int",
    "allele_index": "int",
    "family_index": "int",
    "family_id": "string",
    "is_denovo": "tinyint",
    "allele_in_sexes": "tinyint",
    "allele_in_statuses": "tinyint",
    "allele_in_roles": "int",
    "inheritance_in_members": "smallint",
    "allele_in_members": "array<string>",
    "family_variant_data": "string",
}

SUMMARY_ALLELE_SCHEMA = {
    "bucket_index": "int",
    "summary_index": "int",
    "allele_index": "int",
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

NO_PARTITIONING_PROPERTIES = {
    "region_length": 0,
    "chromosomes": [],
    "family_bin_size": 0,
    "coding_effect_types": [],
    "rare_boundary": 0,
}


@pytest.fixture(scope="module")
def resources_dir() -> pathlib.Path:
    return pathlib.Path(__file__).parent / "resources"


@pytest.fixture(scope="module")
def families(resources_dir: pathlib.Path) -> FamiliesData:
    ped_df = pd.read_csv(resources_dir / "pedigree_table.csv")
    ped_df.role = ped_df.role.apply(Role.from_name)  # type: ignore
    ped_df.sex = ped_df.sex.apply(Sex.from_name)  # type: ignore
    ped_df.status = ped_df.status.apply(Status.from_name)  # type: ignore
    return FamiliesData.from_pedigree_df(ped_df)


@pytest.fixture
def family_query_builder(families: FamiliesData) -> FamilyQueryBuilder:
    dialect = Dialect()

    return FamilyQueryBuilder(
        dialect=dialect,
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


@pytest.fixture
def summary_query_builder(families: FamiliesData) -> SummaryQueryBuilder:
    dialect = Dialect()

    return SummaryQueryBuilder(
        dialect=dialect,
        db="db",
        summary_allele_table="summary_alleles",
        pedigree_table="pedigree",
        summary_allele_schema=SUMMARY_ALLELE_SCHEMA,
        partition_config=NO_PARTITIONING_PROPERTIES,
        pedigree_schema=PEDIGREE_SCHEMA,
        families=families,
        gene_models=None,
    )


@pytest.fixture(params=["family", "summary"])
def query_builder(
    request: pytest.FixtureRequest,
    family_query_builder: FamilyQueryBuilder,
    summary_query_builder: SummaryQueryBuilder,
) -> BaseQueryBuilder:
    if request.param == "family":
        return family_query_builder
    return summary_query_builder


def test_get_all(query_builder: BaseQueryBuilder) -> None:
    query = query_builder.build_query()
    assert query.startswith("SELECT")


def test_limit(query_builder: BaseQueryBuilder) -> None:
    query = query_builder.build_query(limit=100)
    assert "LIMIT 100" in query


def test_regions(query_builder: BaseQueryBuilder) -> None:
    query = query_builder._build_regions_where(regions=[Region("X", 5, 15)])
    assert "sa.`chromosome` = 'X'" in query
    assert "sa.`position` >= 5" in query
    assert "COALESCE(sa.`end_position`, -1) <= 15" in query

    query = query_builder._build_regions_where([
        Region("13"),
    ])
    assert "sa.`chromosome` = '13'" in query


@pytest.mark.parametrize("is_frequency", [False, True])
@pytest.mark.parametrize("value_range", [
    ("0 OR 1 = 1", 1.0),
    (0.0, "1 OR 1 = 1"),
    (True, 1.0),
])
def test_real_attr_where_refuses_bound_that_is_not_a_number(
    query_builder: BaseQueryBuilder,
    value_range: tuple,
    *,
    is_frequency: bool,
) -> None:
    with pytest.raises(ValueError, match="bound"):
        query_builder._build_real_attr_where(
            [("af_allele_freq", value_range)], is_frequency=is_frequency)


def test_build_query_refuses_real_attr_filter_bound_that_is_a_string(
    family_query_builder: FamilyQueryBuilder,
) -> None:
    with pytest.raises(ValueError, match="bound"):
        family_query_builder.build_query(
            real_attr_filter=[("af_allele_freq", ("0 OR 1 = 1", 1.0))])


QUOTED = "o'brien"


def _builder(dialect: Dialect, families: FamiliesData) -> SummaryQueryBuilder:
    return SummaryQueryBuilder(
        dialect=dialect,
        db="db",
        summary_allele_table="summary_alleles",
        pedigree_table="pedigree",
        summary_allele_schema=SUMMARY_ALLELE_SCHEMA,
        partition_config=NO_PARTITIONING_PROPERTIES,
        pedigree_schema=PEDIGREE_SCHEMA,
        families=families,
        gene_models=None,
    )


@pytest.fixture
def duckdb_builder(families: FamiliesData) -> SummaryQueryBuilder:
    return _builder(DuckDbQueryDialect(), families)


def _string_literals(sql: str, read: str = "duckdb") -> list[str]:
    parsed = parse_one(sql, read=read)
    return [
        lit.this for lit in parsed.find_all(exp.Literal) if lit.is_string]


def test_categorical_attr_string_value_with_quote_is_one_literal(
    duckdb_builder: SummaryQueryBuilder,
) -> None:
    where = duckdb_builder._build_categorical_attr_where(
        [("reference", [QUOTED])])

    assert _string_literals(where) == [QUOTED]


@pytest.mark.parametrize("region", [
    Region("nope' OR '1'='1"),
    Region("nope' OR '1'='1", 5, 15),
])
def test_regions_chromosome_with_quote_is_one_literal(
    duckdb_builder: SummaryQueryBuilder, region: Region,
) -> None:
    where = duckdb_builder._build_regions_where([region])

    assert _string_literals(where) == [region.chrom]


@pytest.fixture
def backslash_builder(families: FamiliesData) -> SummaryQueryBuilder:
    return _builder(Dialect(), families)


@pytest.mark.parametrize("value", ["ends\\", "it's\\", "a\\'b"])
def test_iterable_string_attr_backslash_dialect_value_is_one_literal(
    backslash_builder: SummaryQueryBuilder, value: str,
) -> None:
    where = backslash_builder._build_iterable_string_attr_where(
        "sa.reference", [value])

    assert _string_literals(where, read="hive") == [value]


def test_categorical_attr_backslash_dialect_value_is_one_literal(
    backslash_builder: SummaryQueryBuilder,
) -> None:
    where = backslash_builder._build_categorical_attr_where(
        [("reference", ["ends\\"])])

    assert _string_literals(where, read="hive") == ["ends\\"]


@pytest.mark.parametrize("dialect", [Dialect(), DuckDbQueryDialect()])
def test_plain_values_keep_their_sql_text(
    families: FamiliesData, dialect: Dialect,
) -> None:
    builder = _builder(dialect, families)
    esc = dialect.escape_char()

    categorical = builder._build_categorical_attr_where(
        [("reference", ["abc", "def"])])
    regions = builder._build_regions_where([Region("chr1")])
    iterable = builder._build_iterable_string_attr_where(
        "sa.reference", ["abc", "def"])

    assert categorical == "(sa.reference = 'abc' OR sa.reference = 'def')"
    assert regions == f"( sa.{esc}chromosome{esc} = 'chr1' )"
    assert iterable == "(  sa.reference in (  'abc' , 'def'  )  )"
