# pylint: disable=W0621,C0114,C0116
import logging
import pathlib

import duckdb
import pytest
from box import Box
from sqlglot.errors import ParseError

from gpf.gene_profile.db import GeneProfileDBWriter


@pytest.fixture
def gpdb(tmp_path: pathlib.Path) -> GeneProfileDBWriter:
    config = {
        "gene_sets": [
            {
                "category": "cat",
                "sets": [{"set_id": "s1", "collection_id": "main"}],
            },
        ],
        "gene_scores": [
            {
                "category": "sc",
                "scores": [{"score_name": "RVIS", "format": "%s"}],
            },
        ],
        "datasets": {},
    }
    return GeneProfileDBWriter(config, str(tmp_path / "gpdb"))


def _insert(gpdb: GeneProfileDBWriter, *symbols: str) -> None:
    with duckdb.connect(gpdb.dbfile) as connection:
        connection.executemany(
            "INSERT INTO gene_profile (symbol_name) VALUES (?)",
            [[symbol] for symbol in symbols],
        )
        connection.commit()


def _read(gpdb: GeneProfileDBWriter) -> dict[str, tuple]:
    with duckdb.connect(gpdb.dbfile, read_only=True) as connection:
        rows = connection.execute(
            "SELECT symbol_name, sc_RVIS, main_s1 FROM gene_profile",
        ).fetchall()
    return {row[0]: tuple(row[1:]) for row in rows}


def _module_records(
    caplog: pytest.LogCaptureFixture,
) -> list[logging.LogRecord]:
    return [
        record for record in caplog.records
        if record.name == "gpf.gene_profile.db"
    ]


def test_updates_only_the_named_symbols(gpdb: GeneProfileDBWriter) -> None:
    _insert(gpdb, "A", "B")

    gpdb.update_gps_with_values({"A": {"sc_RVIS": 2.0, "main_s1": 1}})

    assert _read(gpdb) == {"A": (2.0, 1), "B": (None, None)}


def test_unknown_symbol_changes_nothing(gpdb: GeneProfileDBWriter) -> None:
    _insert(gpdb, "A", "B")

    gpdb.update_gps_with_values({"Z": {"sc_RVIS": 9.0}})

    assert _read(gpdb) == {"A": (None, None), "B": (None, None)}


def test_empty_values_change_nothing(gpdb: GeneProfileDBWriter) -> None:
    _insert(gpdb, "A")

    gpdb.update_gps_with_values({})

    assert _read(gpdb) == {"A": (None, None)}


def test_unknown_column_raises_binder_exception(
    gpdb: GeneProfileDBWriter,
) -> None:
    _insert(gpdb, "A")

    with pytest.raises(duckdb.BinderException, match="nope"):
        gpdb.update_gps_with_values({"A": {"nope": 1}})

    assert _read(gpdb) == {"A": (None, None)}


def test_updates_before_a_failure_stay_in_the_table(
    gpdb: GeneProfileDBWriter,
) -> None:
    _insert(gpdb, "A", "B")

    with pytest.raises(duckdb.BinderException):
        gpdb.update_gps_with_values({
            "A": {"sc_RVIS": 2.0},
            "B": {"nope": 1},
        })

    assert _read(gpdb) == {"A": (2.0, None), "B": (None, None)}


def test_empty_column_dict_raises_parser_exception(
    gpdb: GeneProfileDBWriter,
) -> None:
    _insert(gpdb, "A")

    with pytest.raises(duckdb.ParserException):
        gpdb.update_gps_with_values({"A": {}})


def test_column_name_with_space_raises_parse_error(
    gpdb_write: GeneProfileDBWriter,
) -> None:
    with pytest.raises(ParseError):
        gpdb_write.update_gps_with_values({
            "A": {"main_CHD8 target genes": 1},
        })


def test_box_config_writer_updates_a_score(
    gpdb_write: GeneProfileDBWriter,
    gp_config: Box,
) -> None:
    assert gp_config["gene_scores"][0]["category"] == "protection_scores"
    _insert(gpdb_write, "A")

    gpdb_write.update_gps_with_values({"A": {"protection_scores_RVIS": 2.5}})

    with duckdb.connect(gpdb_write.dbfile, read_only=True) as connection:
        row = connection.execute(
            'SELECT "protection_scores_RVIS" FROM gene_profile',
        ).fetchone()
    assert row == (2.5,)


def test_logs_progress_at_each_thousandth_pair(
    gpdb: GeneProfileDBWriter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    symbols = [f"G{idx}" for idx in range(1001)]
    _insert(gpdb, *symbols)
    caplog.set_level(logging.DEBUG, logger="gpf.gene_profile.db")

    gpdb.update_gps_with_values({
        symbol: {"sc_RVIS": 1.0} for symbol in symbols
    })

    messages = [record.getMessage() for record in _module_records(caplog)]
    assert len(messages) == 1
    assert messages[0].startswith("updated 1000/1001 GP statistics in ")
    assert messages[0].endswith(" seconds")
    with duckdb.connect(gpdb.dbfile, read_only=True) as connection:
        updated = connection.execute(
            "SELECT count(*) FROM gene_profile WHERE sc_RVIS = 1.0",
        ).fetchone()
    assert updated == (1001,)


def test_no_progress_log_below_a_thousand_pairs(
    gpdb: GeneProfileDBWriter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _insert(gpdb, "A")
    caplog.set_level(logging.DEBUG, logger="gpf.gene_profile.db")

    gpdb.update_gps_with_values({"A": {"sc_RVIS": 1.0}})

    assert _module_records(caplog) == []
    assert _read(gpdb) == {"A": (1.0, None)}
