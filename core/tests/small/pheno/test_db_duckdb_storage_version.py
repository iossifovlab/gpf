# pylint: disable=W0621,C0114,C0116
"""Phenotype databases that DuckDB 1.x wrote, read on DuckDB 2.

The deployed instances hold phenotype databases that DuckDB 1.x
wrote. gpf reads them on DuckDB 2 with no conversion.
"""
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest

from gpf.pheno.db import PhenoDb

FAKE_DB = (
    Path(__file__).parent / "fixtures" / "fake_phenoDB" / "fake" / "fake.db"
)

DUCKDB_1_STORAGE_VERSION = "v1.0.0+"


@pytest.fixture(scope="module")
def db() -> Iterator[PhenoDb]:
    pheno_db = PhenoDb(str(FAKE_DB))
    yield pheno_db
    pheno_db.connection.close()


def test_the_fixture_has_the_duckdb_1_storage_version() -> None:
    with duckdb.connect(str(FAKE_DB), read_only=True) as connection:
        row = connection.execute(
            "SELECT tags['storage_version'] FROM duckdb_databases() "
            "WHERE path = ?",
            [str(FAKE_DB)],
        ).fetchone()

    assert row == (DUCKDB_1_STORAGE_VERSION,)


def test_pheno_db_reads_the_measures_in_their_table_order(
    db: PhenoDb,
) -> None:
    df = db.get_measures_df()

    assert list(df.measure_id) == [
        "i3.m1", "i2.m1", "i4.m1",
        "i1.age", "i1.iq", "i1.m1", "i1.m2", "i1.m3", "i1.m4",
        "i1.m5", "i1.m6", "i1.m7", "i1.m8", "i1.m9", "i1.m10",
    ]


def test_pheno_db_reads_a_measure_description(db: PhenoDb) -> None:
    df = db.get_measures_df(instrument="i1").set_index("measure_id")

    assert df.loc["i1.m9", "description"] == "Measure number nine"


def test_pheno_db_reads_the_values_of_a_measure(db: PhenoDb) -> None:
    values = list(
        db.get_people_measure_values(["i1.m1"], person_ids=["f1.dad"]))

    assert values == [{
        "person_id": "f1.dad",
        "family_id": "f1",
        "role": "dad",
        "status": "unaffected",
        "sex": "M",
        "i1.m1": pytest.approx(68.526092),
    }]
