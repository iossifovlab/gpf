# pylint: disable=C0114,C0116
# The header is the pytest convention of the other gpf_web test modules.
"""Every DuckDB connection of gpf-web opens through `duckdb_connect`.

`gpf.utils.duckdb_connect` sets the storage version of each new DuckDB
database file. The core test `tests/small/utils/test_duckdb_connect.py`
scans gpf-core.
"""
import pathlib

from gpf.testing.duckdb_connect_guard import (
    find_duckdb_connection_bypasses,
    python_modules,
)

WEB_API_ROOT = pathlib.Path(__file__).resolve().parents[3]


def test_the_scan_reads_the_modules_of_gpf_web() -> None:
    assert pathlib.Path(__file__).resolve() in python_modules(WEB_API_ROOT)


def test_no_module_of_gpf_web_opens_duckdb_around_the_helper() -> None:
    assert find_duckdb_connection_bypasses(WEB_API_ROOT) == {}
