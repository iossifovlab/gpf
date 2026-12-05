# The tests call the private methods of BaseQueryBuilder (W0212), and
# pytest passes fixtures as arguments of the same name (W0621). The test
# names describe each test, so the tests carry no docstrings (C0114, C0116).
# pylint: disable=W0621,C0114,C0116,W0212
from collections.abc import Iterator
from typing import Any

import pytest

from gpf.duckdb_storage.duckdb_variants import DuckDbQueryDialect
from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.family import Person
from gpf.query_variants.sql.schema2.base_query_builder import (
    BaseQueryBuilder,
    Dialect,
)
from gpf.query_variants.sql.schema2.family_builder import FamilyQueryBuilder
from gpf.query_variants.sql.schema2.summary_builder import SummaryQueryBuilder

from .test_query_builders import (
    FAMILY_VARIANT_SCHEMA,
    NO_PARTITIONING_PROPERTIES,
    PEDIGREE_SCHEMA,
    SUMMARY_ALLELE_SCHEMA,
    _builder,
)


@pytest.fixture(scope="module")
def families() -> FamiliesData:
    return FamiliesData.from_family_persons({
        "f1": [
            Person(
                family_id="f1", person_id="f1.dad",
                sex="M", status="unaffected", role="dad"),
        ],
    })


@pytest.fixture(params=["default", "duckdb"])
def summary_builder(
    request: pytest.FixtureRequest, families: FamiliesData,
) -> SummaryQueryBuilder:
    dialect = Dialect() if request.param == "default" \
        else DuckDbQueryDialect()
    return _builder(dialect, families)


def _family_builder(
    families: FamiliesData, extra_columns: dict[str, str],
) -> FamilyQueryBuilder:
    return FamilyQueryBuilder(
        dialect=Dialect(),
        db="db",
        family_variant_table="family_alleles",
        summary_allele_table="summary_alleles",
        pedigree_table="pedigree",
        family_variant_schema={**FAMILY_VARIANT_SCHEMA, **extra_columns},
        summary_allele_schema=SUMMARY_ALLELE_SCHEMA,
        table_properties=NO_PARTITIONING_PROPERTIES,
        pedigree_schema=PEDIGREE_SCHEMA,
        families=families,
        gene_models=None,
    )


def _where(builder: BaseQueryBuilder, categorical_attr_filter: Any) -> str:
    return builder._build_categorical_attr_where(categorical_attr_filter)


def test_empty_filter_gives_empty_string(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, []) == ""


def test_unknown_column_gives_false(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, [("nope", ["x"])]) == "false"


def test_unknown_column_skips_the_type_check_of_values(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, [("nope", [1, "x"])]) == "false"


def test_none_values_give_is_null_in_parentheses(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, [("reference", None)]) == \
        "(sa.reference is null)"


@pytest.mark.parametrize("values", [[], ()])
def test_empty_values_give_is_not_null_in_parentheses(
    summary_builder: SummaryQueryBuilder, values: Any,
) -> None:
    assert _where(summary_builder, [("reference", values)]) == \
        "(sa.reference is not null)"


def test_string_values_give_grouped_or_terms(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, [("reference", ["a", "b"])]) == \
        "(sa.reference = 'a' OR sa.reference = 'b')"


def test_int_values_give_or_terms_without_quotes(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, [("af_allele_count", [1, 2])]) == \
        "(sa.af_allele_count = 1 OR sa.af_allele_count = 2)"


def test_bool_value_counts_as_int(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, [("af_allele_count", [True])]) == \
        "sa.af_allele_count = True"


def test_string_value_on_int_column_is_quoted(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, [("af_allele_count", ["1"])]) == \
        "sa.af_allele_count = '1'"


def test_int_value_on_string_column_is_not_quoted(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, [("reference", [1])]) == \
        "sa.reference = 1"


def test_string_values_count_as_a_list_of_characters(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, [("reference", "ab")]) == \
        "(sa.reference = 'a' OR sa.reference = 'b')"


@pytest.mark.parametrize("values", [[1, "x"], [1.5], [None]])
def test_other_values_raise_type_error(
    summary_builder: SummaryQueryBuilder, values: Any,
) -> None:
    with pytest.raises(TypeError) as excinfo:
        _where(summary_builder, [("reference", values)])

    assert str(excinfo.value) == \
        f"unexpected type in categorical filter: {values}"


def test_generator_values_raise_type_error_from_len(
    summary_builder: SummaryQueryBuilder,
) -> None:
    def values() -> Iterator[str]:
        yield "a"

    with pytest.raises(
        TypeError, match=r"object of type 'generator' has no len\(\)",
    ):
        _where(summary_builder, [("reference", values())])


@pytest.mark.parametrize(
    "attr_name", ["af_allele_freq", "variant_type"])
def test_column_type_outside_string_and_int_prefix_fails_the_assert(
    summary_builder: SummaryQueryBuilder, attr_name: str,
) -> None:
    with pytest.raises(AssertionError) as excinfo:
        _where(summary_builder, [(attr_name, ["x"])])

    assert str(excinfo.value) == \
        f"{attr_name} - {summary_builder.combined_columns}"


def test_tinyint_column_with_int_values_fails_the_assert(
    summary_builder: SummaryQueryBuilder,
) -> None:
    with pytest.raises(AssertionError):
        _where(summary_builder, [("variant_type", [1])])


@pytest.mark.parametrize(
    ("attr_name", "column_type"),
    [
        ("allele_in_members", "array<string>"),
        ("inheritance_in_members", "smallint"),
    ],
)
def test_family_column_of_other_type_fails_the_assert(
    families: FamiliesData, attr_name: str, column_type: str,
) -> None:
    builder = _family_builder(families, {})
    assert builder.combined_columns[attr_name] == column_type

    with pytest.raises(AssertionError):
        _where(builder, [(attr_name, ["x"])])


def test_column_type_with_int_prefix_passes_the_assert(
    families: FamiliesData,
) -> None:
    builder = _family_builder(families, {"count8": "int8"})

    assert _where(builder, [("count8", [3])]) == "fa.count8 = 3"


def test_family_only_column_uses_the_family_accessor(
    families: FamiliesData,
) -> None:
    builder = _family_builder(families, {"family_tag": "string"})

    assert _where(builder, [("family_tag", ["t1"])]) == \
        "fa.family_tag = 't1'"


def test_family_id_uses_the_family_accessor(
    families: FamiliesData,
) -> None:
    builder = _family_builder(families, {})

    assert _where(builder, [("family_id", ["f1"])]) == \
        "fa.family_id = 'f1'"


def test_column_in_both_schemas_uses_the_summary_accessor(
    families: FamiliesData,
) -> None:
    builder = _family_builder(families, {"reference": "int"})
    assert builder.combined_columns["reference"] == "string"

    assert _where(builder, [("reference", ["a"])]) == \
        "sa.reference = 'a'"


def test_and_joins_grouped_alternatives_for_each_attribute(
    summary_builder: SummaryQueryBuilder,
) -> None:
    where = _where(
        summary_builder,
        [("reference", ["a", "b"]), ("af_allele_count", [1, 2])])

    assert where == (
        "(sa.reference = 'a' OR sa.reference = 'b') AND "
        "(sa.af_allele_count = 1 OR sa.af_allele_count = 2)"
    )


def test_fragments_keep_the_order_of_the_entries(
    summary_builder: SummaryQueryBuilder,
) -> None:
    assert _where(summary_builder, [("nope", ["x"]), ("reference", None)]) \
        == "false AND (sa.reference is null)"
    assert _where(summary_builder, [("reference", None), ("nope", ["x"])]) \
        == "(sa.reference is null) AND false"


def test_quote_escape_follows_the_dialect(families: FamiliesData) -> None:
    default = _builder(Dialect(), families)
    duckdb = _builder(DuckDbQueryDialect(), families)

    assert _where(default, [("reference", ["it's"])]) == \
        "sa.reference = 'it\\'s'"
    assert _where(duckdb, [("reference", ["it's"])]) == \
        "sa.reference = 'it''s'"
