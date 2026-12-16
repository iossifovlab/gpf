"""Read the storage version of a DuckDB database file in a test."""
from pathlib import Path

from gpf.utils.duckdb_connect import duckdb_connect

DUCKDB_1_STORAGE_VERSION = "v1.0.0+"


def storage_version(dbfile: str | Path) -> str:
    """Return the `storage_version` tag of a DuckDB database file.

    The connection opens through `duckdb_connect`. DuckDB refuses a
    second connection to an open file with another configuration.
    """
    with duckdb_connect(dbfile, read_only=True) as connection:
        row = connection.execute(
            "SELECT tags['storage_version'] FROM duckdb_databases() "
            "WHERE path = ?",
            [str(dbfile)],
        ).fetchone()
    assert row is not None, f"no database with the path {dbfile}"
    return str(row[0])
