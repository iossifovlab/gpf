# pylint: disable=C0114,C0116,W0212
from typing import Any

import pytest
from sqlglot import exp

from gpf.query_variants.sql.schema2.sql_query_builder import SqlQueryBuilder


def test_none_values_mean_attribute_is_missing() -> None:
    cond = SqlQueryBuilder._categorical_attr_filter("x", None)

    assert isinstance(cond, exp.Is)
    assert cond.sql() == "sa.x IS NULL"


@pytest.mark.parametrize("values", [[], ()])
def test_empty_values_mean_attribute_is_present(values: Any) -> None:
    cond = SqlQueryBuilder._categorical_attr_filter("x", values)

    assert isinstance(cond, exp.Not)
    assert cond.sql() == "NOT sa.x IS NULL"


def test_one_str_value_is_one_equality() -> None:
    cond = SqlQueryBuilder._categorical_attr_filter("x", ["a"])

    assert isinstance(cond, exp.EQ)
    assert cond.sql() == "sa.x = 'a'"


def test_two_str_values_are_joined_with_or_and_quote_is_doubled() -> None:
    cond = SqlQueryBuilder._categorical_attr_filter("x", ["a", "o'b"])

    assert isinstance(cond, exp.Or)
    assert cond.sql() == "sa.x = 'a' OR sa.x = 'o''b'"


def test_tuple_of_str_values_works_like_a_list() -> None:
    values: Any = ("a", "b")

    cond = SqlQueryBuilder._categorical_attr_filter("x", values)

    assert cond.sql() == "sa.x = 'a' OR sa.x = 'b'"


@pytest.mark.parametrize("values, expected", [
    ([1], "sa.x = 1"),
    ([1, 2], "sa.x = 1 OR sa.x = 2"),
])
def test_int_values_are_unquoted_equalities(
    values: list[int], expected: str,
) -> None:
    cond = SqlQueryBuilder._categorical_attr_filter("x", values)

    assert cond.sql() == expected


@pytest.mark.parametrize("values, expected", [
    ([True, False], "sa.x = TRUE OR sa.x = FALSE"),
    ([True, 2], "sa.x = TRUE OR sa.x = 2"),
])
def test_bool_values_pass_the_int_check(
    values: list[int], expected: str,
) -> None:
    cond = SqlQueryBuilder._categorical_attr_filter("x", values)

    assert cond.sql() == expected


@pytest.mark.parametrize("values, message", [
    (["a", 1], r"^values must be all str or all int: \['a', 1\]$"),
    ([1.5], r"^values must be all str or all int: \[1\.5\]$"),
], ids=["mixed_str_and_int", "float"])
def test_values_not_all_str_or_all_int_raise_type_error(
    values: Any, message: str,
) -> None:
    with pytest.raises(TypeError, match=message):
        SqlQueryBuilder._categorical_attr_filter("x", values)


@pytest.mark.parametrize("attr, message", [
    ("x y", r"^invalid attribute name: 'x y'$"),
    (5, r"^invalid attribute name: 5$"),
])
def test_invalid_attribute_name_raises_value_error(
    attr: Any, message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        SqlQueryBuilder._categorical_attr_filter(attr, ["a"])


def test_categorical_attr_keeps_each_or_in_parentheses() -> None:
    cond = SqlQueryBuilder.categorical_attr(
        [("x", ["a", "b"]), ("y", [1, 2])])

    assert cond.sql() == (
        "(sa.x = 'a' OR sa.x = 'b') AND (sa.y = 1 OR sa.y = 2)")


def test_categorical_attr_combines_missing_and_present() -> None:
    cond = SqlQueryBuilder.categorical_attr([("x", None), ("y", [])])

    assert cond.sql() == "sa.x IS NULL AND NOT sa.y IS NULL"
