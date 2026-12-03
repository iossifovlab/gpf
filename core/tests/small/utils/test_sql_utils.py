"""Characterization tests of gpf.utils.sql_utils.fill_query_parameters."""
import re

import pytest
import sqlglot
from sqlglot.expressions import Literal

from gpf.utils.sql_utils import fill_query_parameters


def _parse(sql: str) -> sqlglot.Expression:
    return sqlglot.parse_one(sql, read="duckdb")


def test_fill_query_parameters_replaces_each_placeholder() -> None:
    """Each placeholder takes the param at the same position."""
    query = _parse("SELECT * FROM t WHERE a = ? AND b = ?")

    fill_query_parameters(
        query, [Literal.number(1), Literal.string("x")])

    assert query.sql(dialect="duckdb") == \
        "SELECT * FROM t WHERE a = 1 AND b = 'x'"


def test_fill_query_parameters_without_placeholders_keeps_query() -> None:
    """A query without placeholders and no params stays unchanged."""
    query = _parse("SELECT * FROM t")

    fill_query_parameters(query, [])

    assert query.sql(dialect="duckdb") == "SELECT * FROM t"


def test_fill_query_parameters_too_few_params_swaps_counts() -> None:
    """The error message swaps the two counts (pinned odd behavior)."""
    query = _parse("SELECT * FROM t WHERE a = ? AND b = ?")

    with pytest.raises(
        ValueError,
        match=re.escape("Query has 1 parameters, received: 2"),
    ):
        fill_query_parameters(query, [Literal.number(1)])


def test_fill_query_parameters_too_many_params_swaps_counts() -> None:
    """The error message swaps the two counts (pinned odd behavior)."""
    query = _parse("SELECT * FROM t WHERE a = ?")

    with pytest.raises(
        ValueError,
        match=re.escape("Query has 2 parameters, received: 1"),
    ):
        fill_query_parameters(
            query, [Literal.number(1), Literal.number(2)])


def test_fill_query_parameters_fills_in_breadth_first_order() -> None:
    """Placeholders fill in breadth-first order, not text order."""
    query = _parse("SELECT * FROM t WHERE (a = ? OR b = ?) AND c = ?")

    fill_query_parameters(
        query, [Literal.number(1), Literal.number(2), Literal.number(3)])

    assert query.sql(dialect="duckdb") == \
        "SELECT * FROM t WHERE (a = 2 OR b = 3) AND c = 1"


def test_fill_query_parameters_fills_subquery_breadth_first() -> None:
    """A placeholder in a subquery fills after the shallower ones."""
    query = _parse(
        "SELECT ? FROM t "
        "WHERE x IN (SELECT y FROM u WHERE z = ?) AND w = ?")

    fill_query_parameters(
        query, [Literal.number(1), Literal.number(2), Literal.number(3)])

    assert query.sql(dialect="duckdb") == (
        "SELECT 1 FROM t "
        "WHERE x IN (SELECT y FROM u WHERE z = 3) AND w = 2"
    )


def test_fill_query_parameters_replaces_named_and_numbered() -> None:
    """Named and numbered placeholders are replaced too."""
    query = _parse("SELECT * FROM t WHERE a = :x AND b = $1")

    fill_query_parameters(query, [Literal.number(1), Literal.number(2)])

    assert query.sql(dialect="duckdb") == \
        "SELECT * FROM t WHERE a = 1 AND b = 2"


def test_fill_query_parameters_inserts_str_param_unquoted() -> None:
    """A raw str param goes into the tree as is and prints unquoted."""
    query = _parse("SELECT * FROM t WHERE a = ?")

    fill_query_parameters(query, ["abc"])

    assert query.sql(dialect="duckdb") == "SELECT * FROM t WHERE a = abc"


def test_fill_query_parameters_none_param_removes_placeholder() -> None:
    """A None param removes the placeholder from the tree."""
    query = _parse("SELECT * FROM t WHERE a = ?")

    fill_query_parameters(query, [None])

    assert query.sql(dialect="duckdb") == "SELECT * FROM t WHERE a ="
