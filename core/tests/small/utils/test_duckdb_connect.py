# pylint: disable=C0114,C0116
"""Every DuckDB connection of gpf-core opens through `duckdb_connect`.

The helper sets the storage version of each new database file. A direct
`duckdb.connect` on DuckDB 2 writes a file that DuckDB 1.5 cannot read.
`gpf_web/gpf_web/tests/test_duckdb_connect_guard.py` scans gpf-web.
"""
import pathlib

import pytest

import gpf
from gpf.testing.duckdb_connect_guard import (
    duckdb_connection_bypasses,
    find_duckdb_connection_bypasses,
    python_modules,
)
from gpf.utils import duckdb_connect

GPF_ROOT = pathlib.Path(gpf.__file__).parent


@pytest.mark.parametrize("source", [
    "import duckdb\nduckdb.connect('x.db')\n",
    "import duckdb as ddb\nddb.execute('LOAD sqlite')\n",
    "import duckdb\nduckdb.sql('SELECT 1')\n",
    "import duckdb\nduckdb.query('SELECT 1')\n",
    "from duckdb import connect\n",
])
def test_the_scan_finds_a_bypass(source: str) -> None:
    assert len(duckdb_connection_bypasses(source)) == 1


@pytest.mark.parametrize("source", [
    (
        "from gpf.utils.duckdb_connect import duckdb_connect\n"
        "duckdb_connect('x.db').execute('SELECT 1')\n"
    ),
    "import duckdb\nduckdb.DuckDBPyConnection\n",
    "from duckdb import ConstraintException\n",
])
def test_the_scan_passes_the_helper_and_other_names(source: str) -> None:
    assert duckdb_connection_bypasses(source) == []


def test_the_scan_reads_the_modules_of_gpf() -> None:
    assert GPF_ROOT / "pheno" / "db.py" in python_modules(GPF_ROOT)


def test_no_module_of_gpf_opens_duckdb_around_the_helper() -> None:
    bypasses = find_duckdb_connection_bypasses(
        GPF_ROOT,
        allowed=frozenset({pathlib.Path(duckdb_connect.__file__)}),
    )

    assert bypasses == {}
