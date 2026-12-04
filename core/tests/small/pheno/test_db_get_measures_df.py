# pylint: disable=W0621,C0114,C0116
import re
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from gpf.pheno.common import MeasureType
from gpf.pheno.db import PhenoDb

FAKE_DB = (
    Path(__file__).parent / "fixtures" / "fake_phenoDB" / "fake" / "fake.db"
)

MEASURES_DF_COLUMNS = [
    "measure_id",
    "measure_name",
    "instrument_name",
    "instrument_description",
    "description",
    "individuals",
    "measure_type",
    "value_type",
    "histogram_type",
    "histogram_config",
    "default_filter",
    "values_domain",
    "min_value",
    "max_value",
]


@pytest.fixture(scope="module")
def db() -> Iterator[PhenoDb]:
    pheno_db = PhenoDb(str(FAKE_DB))
    yield pheno_db
    pheno_db.connection.close()


def test_get_measures_df_filters_by_instrument(db: PhenoDb) -> None:
    df = db.get_measures_df(instrument="i1")

    assert len(df) == 12
    assert set(df["instrument_name"]) == {"i1"}


def test_get_measures_df_unknown_instrument_returns_no_rows(
    db: PhenoDb,
) -> None:
    df = db.get_measures_df(instrument="nope")

    assert len(df) == 0
    assert list(df.columns) == MEASURES_DF_COLUMNS


def test_get_measures_df_filters_by_measure_type(db: PhenoDb) -> None:
    df = db.get_measures_df(measure_type=MeasureType.continuous)

    assert len(df) == 7
    assert set(df["measure_type"]) == {MeasureType.continuous.value}


def test_get_measures_df_instrument_and_measure_type_raise(
    db: PhenoDb,
) -> None:
    # Pins the odd behavior that #1515 tracks: the two filters together
    # fail, because `Select.eq` wraps the query in an `EQ` node.
    with pytest.raises(
        AttributeError,
        match=re.escape("'EQ' object has no attribute 'where'"),
    ):
        db.get_measures_df(
            instrument="i1", measure_type=MeasureType.continuous,
        )


@pytest.fixture
def legacy_db(tmp_path: Path) -> Iterator[PhenoDb]:
    # A legacy database has no description tables. `duckdb` refuses to
    # drop `histogram_config` from the fixture, so copy the tables into
    # a new file without that column.
    legacy_file = tmp_path / "legacy.db"
    with duckdb.connect(str(legacy_file)) as connection:
        connection.execute(f"ATTACH '{FAKE_DB}' AS src (READ_ONLY)")
        connection.execute("CREATE TABLE family AS SELECT * FROM src.family")
        connection.execute("CREATE TABLE person AS SELECT * FROM src.person")
        connection.execute(
            "CREATE TABLE instrument AS SELECT * FROM src.instrument")
        connection.execute(
            "CREATE TABLE measure AS "
            "SELECT * EXCLUDE (histogram_config) FROM src.measure")
        connection.execute("DETACH src")
    pheno_db = PhenoDb(str(legacy_file))
    yield pheno_db
    pheno_db.connection.close()


def test_get_measures_df_legacy_db_without_histogram_config(
    db: PhenoDb, legacy_db: PhenoDb,
) -> None:
    df = legacy_db.get_measures_df()

    assert legacy_db.is_legacy
    assert len(df) == 15
    assert list(df.columns) == MEASURES_DF_COLUMNS
    assert set(df["measure_id"]) == set(db.get_measures_df()["measure_id"])
    # Pins the odd behavior that #1515 tracks: the `NULL` columns come
    # back as `Int32` columns of `pd.NA`, not as `None`.
    for col in ("instrument_description", "description", "histogram_config"):
        assert str(df[col].dtype) == "Int32"
        assert df[col].map(pd.isna).all()
