# pylint: disable=W0621,C0114,C0116,W0212
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pytest

from gpf.pheno.db import PhenoDb
from gpf.variants.attributes import Role

FAKE_DB = (
    Path(__file__).parent / "fixtures" / "fake_phenoDB" / "fake" / "fake.db"
)

PEOPLE_COLS = (
    "instrument_people.person_id, instrument_people.family_id, "
    "instrument_people.role, instrument_people.status, "
    "instrument_people.sex"
)


def _sql(*parts: str) -> str:
    return " ".join(parts)


def _people_select(instrument: str) -> str:
    table = f"{instrument}_measure_values"
    cols = ", ".join(
        f"{table}.{col}"
        for col in ("person_id", "family_id", "role", "status", "sex")
    )
    return _sql("SELECT", cols, "FROM", table)


def _join(instrument: str) -> str:
    table = f"{instrument}_measure_values"
    return (
        f"FULL OUTER JOIN {table} "
        f"ON instrument_people.person_id = {table}.person_id"
    )


I1_HEAD = _sql(
    "SELECT", f"{PEOPLE_COLS},",
    '"i1_measure_values"."m1" AS "i1.m1"',
    "FROM", f"({_people_select('i1')})", "AS instrument_people",
    _join("i1"),
)
ORDER = "ORDER BY instrument_people.person_id"
BASE_COLS = ["person_id", "family_id", "role", "status", "sex"]


@pytest.fixture(scope="module")
def db() -> PhenoDb:
    return PhenoDb(str(FAKE_DB))


def _run(db: PhenoDb, query: str) -> list[tuple[Any, ...]]:
    with db.connection.cursor() as cursor:
        return cursor.execute(query).fetchall()


def _names(cols: list[Any]) -> list[str]:
    return [col.alias_or_name for col in cols]


def test_one_measure_sql(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(["i1.m1"])

    assert query == f"{I1_HEAD} {ORDER}"


def test_one_measure_columns_and_rows(db: PhenoDb) -> None:
    query, cols = db._get_measure_values_query(["i1.m1"])
    rows = _run(db, query)

    assert _names(cols) == [*BASE_COLS, "i1.m1"]
    assert [type(c).__name__ for c in cols] == ["Column"] * 5 + ["Alias"]
    assert len(rows) == 195
    assert rows[0] == ("f1.dad", "f1", 32, 1, 1, pytest.approx(68.52609252))


def test_second_measure_of_instrument_is_unquoted_and_not_joined(
    db: PhenoDb,
) -> None:
    query, cols = db._get_measure_values_query(["i1.m1", "i1.m2"])

    assert query == _sql(
        "SELECT", f"{PEOPLE_COLS},",
        '"i1_measure_values"."m1" AS "i1.m1",',
        'i1_measure_values.m2 AS "i1.m2"',
        "FROM", f"({_people_select('i1')})", "AS instrument_people",
        _join("i1"), ORDER,
    )
    assert _names(cols) == [*BASE_COLS, "i1.m1", "i1.m2"]


def test_two_instruments_union_and_two_joins(db: PhenoDb) -> None:
    query, cols = db._get_measure_values_query(["i1.m1", "i2.m1"])
    rows = _run(db, query)

    union = _sql(_people_select("i1"), "UNION", _people_select("i2"))
    assert query == _sql(
        "SELECT", f"{PEOPLE_COLS},",
        '"i1_measure_values"."m1" AS "i1.m1",',
        '"i2_measure_values"."m1" AS "i2.m1"',
        "FROM", f"({union})", "AS instrument_people",
        _join("i1"), _join("i2"), ORDER,
    )
    assert _names(cols) == [*BASE_COLS, "i1.m1", "i2.m1"]
    assert len(rows) == 195
    assert all(row[6] is None for row in rows)


def test_columns_follow_measure_ids_order(db: PhenoDb) -> None:
    _, cols = db._get_measure_values_query(["i2.m1", "i1.m1"])

    assert _names(cols) == [*BASE_COLS, "i2.m1", "i1.m1"]


def test_interleaved_instruments_keep_order_and_one_join(
    db: PhenoDb,
) -> None:
    query, cols = db._get_measure_values_query(["i1.m1", "i2.m1", "i1.m2"])

    assert _names(cols) == [*BASE_COLS, "i1.m1", "i2.m1", "i1.m2"]
    assert query.count("FULL OUTER JOIN i1_measure_values") == 1
    assert 'i1_measure_values.m2 AS "i1.m2"' in query


def test_three_instruments_full_outer_join_rows(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(["i1.m1", "i3.m1", "i4.m1"])
    rows = _run(db, query)

    assert len(rows) == 195
    assert all(row[0] is not None for row in rows)
    dad = next(row for row in rows if row[0] == "f1.dad")
    assert dad[6] == 1.0
    assert dad[7] is None


def test_repeated_measure_gives_duplicate_alias(db: PhenoDb) -> None:
    query, cols = db._get_measure_values_query(["i1.m1", "i1.m1"])
    rows = _run(db, query)

    assert _names(cols) == [*BASE_COLS, "i1.m1", "i1.m1"]
    assert all(row[5] == row[6] for row in rows)


def test_person_ids_filter_sql_and_rows(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(
        ["i1.m1"], person_ids=["f1.p1", "f1.s1"])
    rows = _run(db, query)

    assert query == (
        f"{I1_HEAD} WHERE instrument_people.person_id "
        f"IN ('f1.p1', 'f1.s1') {ORDER}"
    )
    assert len(rows) == 2


def test_unknown_person_id_gives_no_rows(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(
        ["i1.m1"], person_ids=["nobody"])

    assert _run(db, query) == []


def test_family_ids_filter_sql_and_rows(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(["i1.m1"], family_ids=["f1"])
    rows = _run(db, query)

    assert query == (
        f"{I1_HEAD} WHERE instrument_people.family_id IN ('f1') {ORDER}"
    )
    assert len(rows) == 5


def test_roles_filter_one_role(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(["i1.m1"], roles=[Role.prb])
    rows = _run(db, query)

    assert query == (
        f"{I1_HEAD} WHERE instrument_people.role IN (128) {ORDER}"
    )
    assert len(rows) == 39


def test_roles_filter_two_roles(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(
        ["i1.m1"], roles=[Role.prb, Role.sib])
    rows = _run(db, query)

    assert "WHERE instrument_people.role IN (128, 256)" in query
    assert len(rows) == 117


@pytest.mark.parametrize(
    "kwargs",
    [
        {"person_ids": []},
        {"family_ids": []},
        {"roles": []},
    ],
)
def test_empty_filter_gives_false_where(
    db: PhenoDb, kwargs: dict[str, Any],
) -> None:
    query, _ = db._get_measure_values_query(["i1.m1"], **kwargs)

    assert query == f"{I1_HEAD} WHERE 1 = 2 {ORDER}"
    assert _run(db, query) == []


def test_all_three_filters_join_in_order(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(
        ["i1.m1"], person_ids=["f1.p1"], family_ids=["f1"],
        roles=[Role.prb])
    rows = _run(db, query)

    assert query == (
        f"{I1_HEAD} WHERE (instrument_people.person_id IN ('f1.p1') "
        "AND instrument_people.family_id IN ('f1')) "
        f"AND instrument_people.role IN (128) {ORDER}"
    )
    assert len(rows) == 1


def test_empty_roles_keeps_person_filter(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(
        ["i1.m1"], person_ids=["f1.p1"], roles=[])

    assert query == (
        f"{I1_HEAD} WHERE instrument_people.person_id IN ('f1.p1') "
        f"AND 1 = 2 {ORDER}"
    )
    assert _run(db, query) == []


def test_empty_family_ids_keeps_other_filters(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(
        ["i1.m1"], person_ids=["f1.p1"], family_ids=[], roles=[Role.prb])

    assert query == (
        f"{I1_HEAD} WHERE (instrument_people.person_id IN ('f1.p1') "
        "AND instrument_people.role IN (128)) "
        f"AND 1 = 2 {ORDER}"
    )
    assert _run(db, query) == []


def test_string_role_raises_attribute_error(db: PhenoDb) -> None:
    # The test passes a string on purpose: the annotation asks for Role.
    string_roles: list[Any] = ["prb"]
    with pytest.raises(AttributeError, match="value"):
        db._get_measure_values_query(["i1.m1"], roles=string_roles)


def test_measure_name_with_dots_is_made_safe(db: PhenoDb) -> None:
    query, cols = db._get_measure_values_query(["instr.some.measure.1"])

    assert (
        '"instr_measure_values"."some_measure_1" AS "instr.some.measure.1"'
        in query
    )
    assert _names(cols)[-1] == "instr.some.measure.1"
    with pytest.raises(duckdb.CatalogException):
        _run(db, query)


def test_unknown_instrument_fails_only_on_execute(db: PhenoDb) -> None:
    query, _ = db._get_measure_values_query(["zz.m1"])

    assert "FULL OUTER JOIN zz_measure_values" in query
    with pytest.raises(duckdb.CatalogException):
        _run(db, query)


@pytest.mark.parametrize("measure_id", ["I1.M1", "i1.M1"])
def test_case_of_measure_id_is_folded_for_table_and_column(
    db: PhenoDb, measure_id: str,
) -> None:
    query, cols = db._get_measure_values_query([measure_id])

    assert f'"i1_measure_values"."m1" AS "{measure_id}"' in query
    assert _names(cols)[-1] == measure_id
    assert len(_run(db, query)) == 195


def test_instruments_differing_in_case_share_one_join(db: PhenoDb) -> None:
    query, cols = db._get_measure_values_query(["i1.m1", "I1.m2"])
    rows = _run(db, query)

    assert query == _sql(
        "SELECT", f"{PEOPLE_COLS},",
        '"i1_measure_values"."m1" AS "i1.m1",',
        'i1_measure_values.m2 AS "I1.m2"',
        "FROM", f"({_people_select('i1')})", "AS instrument_people",
        _join("i1"), ORDER,
    )
    assert _names(cols) == [*BASE_COLS, "i1.m1", "I1.m2"]
    assert len(rows) == 195


def test_instruments_differing_in_case_give_same_values(db: PhenoDb) -> None:
    expected = db.get_people_measure_values_df(["i1.m1", "i1.m2"])

    df = db.get_people_measure_values_df(["i1.m1", "I1.m2"])

    assert list(df.columns) == [*BASE_COLS, "i1.m1", "I1.m2"]
    assert len(df) == 195
    assert df["I1.m2"].notna().any()
    pd.testing.assert_frame_equal(
        df.rename(columns={"I1.m2": "i1.m2"}), expected)


def test_measure_id_without_dot_raises_value_error(db: PhenoDb) -> None:
    with pytest.raises(ValueError, match="not enough values"):
        db._get_measure_values_query(["m1"])


@pytest.mark.parametrize("measure_ids", [[], ("i1.m1",)])
def test_bad_measure_ids_raise_assertion_error(
    db: PhenoDb, measure_ids: Any,
) -> None:
    with pytest.raises(AssertionError):
        db._get_measure_values_query(measure_ids)


def test_no_instrument_values_tables_raises_assertion_error() -> None:
    fresh = PhenoDb(str(FAKE_DB))
    fresh.instrument_values_tables = {}

    with pytest.raises(AssertionError):
        fresh._get_measure_values_query(["i1.m1"])


def test_people_measure_values_df_uses_query(db: PhenoDb) -> None:
    df = db.get_people_measure_values_df(
        ["i2.m1", "i1.m1"], roles=[Role.prb, Role.sib])

    assert list(df.columns) == [*BASE_COLS, "i2.m1", "i1.m1"]
    assert len(df) == 117
    assert df["i2.m1"].isna().all()


def test_people_measure_values_df_empty_filter(db: PhenoDb) -> None:
    df = db.get_people_measure_values_df(["i1.m1"], family_ids=[])

    assert len(df) == 0
