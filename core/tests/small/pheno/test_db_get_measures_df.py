# pylint: disable=W0621,C0114,C0116
import shutil
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from gpf.pheno.common import MeasureType
from gpf.pheno.db import PhenoDb
from gpf.pheno.pheno_data import Measure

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

OPTIONAL_TEXT_COLUMNS = (
    "instrument_description", "description", "histogram_config",
)


@pytest.fixture(scope="module")
def db() -> Iterator[PhenoDb]:
    pheno_db = PhenoDb(str(FAKE_DB))
    yield pheno_db
    pheno_db.connection.close()


@pytest.fixture(params=["db", "legacy_db"])
def measures_db(request: pytest.FixtureRequest) -> PhenoDb:
    return request.getfixturevalue(request.param)


def test_get_measures_df_without_filters(measures_db: PhenoDb) -> None:
    df = measures_db.get_measures_df()

    assert len(df) == 15
    assert list(df.columns) == MEASURES_DF_COLUMNS


def test_get_measures_df_filters_by_instrument(measures_db: PhenoDb) -> None:
    df = measures_db.get_measures_df(instrument="i1")

    assert len(df) == 12
    assert set(df["instrument_name"]) == {"i1"}


@pytest.mark.parametrize("instrument,measure_type", [
    ("nope", None),
    ("nope", MeasureType.continuous),
    ("i2", MeasureType.continuous),
])
def test_get_measures_df_empty_results_keep_columns(
    measures_db: PhenoDb,
    instrument: str,
    measure_type: MeasureType | None,
) -> None:
    df = measures_db.get_measures_df(
        instrument=instrument, measure_type=measure_type,
    )

    assert len(df) == 0
    assert list(df.columns) == MEASURES_DF_COLUMNS
    for col in OPTIONAL_TEXT_COLUMNS:
        assert df[col].dtype == object


def test_get_measures_df_filters_by_measure_type(measures_db: PhenoDb) -> None:
    df = measures_db.get_measures_df(measure_type=MeasureType.continuous)

    assert len(df) == 7
    assert set(df["measure_type"]) == {MeasureType.continuous.value}


def test_get_measures_df_combines_filters(
    measures_db: PhenoDb,
) -> None:
    all_measures = measures_db.get_measures_df()
    expected = all_measures.loc[
        (all_measures["instrument_name"] == "i1")
        & (all_measures["measure_type"] == MeasureType.continuous.value)
    ]

    df = measures_db.get_measures_df(
        instrument="i1", measure_type=MeasureType.continuous,
    )

    assert len(df) == 7
    pd.testing.assert_frame_equal(
        df.reset_index(drop=True), expected.reset_index(drop=True),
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
    for col in OPTIONAL_TEXT_COLUMNS:
        assert df[col].dtype == object
        assert df[col].tolist() == [None] * len(df)


def test_legacy_measures_load_from_records(legacy_db: PhenoDb) -> None:
    records = legacy_db.get_measures_df().to_dict("records")

    measures = [Measure.from_record(record) for record in records]

    assert len(measures) == 15
    assert {measure.measure_id for measure in measures} == {
        record["measure_id"] for record in records
    }
    assert all(measure.histogram_config is None for measure in measures)
    assert all(measure.description is None for measure in measures)
    assert all(measure.instrument_description is None for measure in measures)


def test_get_measures_df_keeps_the_measure_table_order_after_the_join(
    tmp_path: Path,
) -> None:
    # Many description rows of unknown measures make the join order
    # differ from the order of the measure table.
    db_file = tmp_path / "order.db"
    shutil.copyfile(FAKE_DB, db_file)
    with duckdb.connect(str(db_file)) as connection:
        connection.execute(
            "INSERT INTO measure_descriptions "
            "SELECT 'unknown.m' || i, 'filler' FROM range(5000) t(i)")
        expected = [
            row[0] for row in connection.execute(
                "SELECT measure_id FROM measure ORDER BY rowid").fetchall()
        ]

    pheno_db = PhenoDb(str(db_file))
    try:
        df = pheno_db.get_measures_df()
    finally:
        pheno_db.connection.close()

    assert list(df.measure_id) == expected


@pytest.mark.parametrize("col", OPTIONAL_TEXT_COLUMNS)
def test_get_measures_df_preserves_optional_text(
    tmp_path: Path, col: str,
) -> None:
    db_file = tmp_path / "text.db"
    shutil.copyfile(FAKE_DB, db_file)
    instrument_description = "Instrument one's description: café"
    description = "Measure one's description: naïve"
    histogram_config = '{"bins": [1, 2, 3]}'
    with duckdb.connect(str(db_file)) as connection:
        connection.execute(
            "INSERT INTO instrument_descriptions VALUES (?, ?)",
            ["i1", instrument_description],
        )
        connection.execute(
            "UPDATE measure_descriptions SET description = ? "
            "WHERE measure_id = 'i1.m1'", [description],
        )
        connection.execute(
            "UPDATE measure SET histogram_config = ? "
            "WHERE measure_id = 'i1.m1'", [histogram_config],
        )
    expected = {
        "instrument_description": instrument_description,
        "description": description,
        "histogram_config": histogram_config,
    }

    pheno_db = PhenoDb(str(db_file))
    try:
        df = pheno_db.get_measures_df().set_index("measure_id")
    finally:
        pheno_db.connection.close()

    assert df[col].dtype == object
    assert df.loc["i1.m1", col] == expected[col]
    assert df.loc["i2.m1", col] is None
    assert all(value is None or isinstance(value, str) for value in df[col])
