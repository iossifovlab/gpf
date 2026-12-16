"""Open each DuckDB connection of gpf with one storage version.

gpf runs on DuckDB 1.5 and on DuckDB 2. A new database file that
DuckDB 2 writes by default has a storage version that DuckDB 1.5
cannot read. Each connection of gpf opens through `duckdb_connect`,
so each file that gpf writes uses the storage version `v1.0.0`.

DuckDB refuses a second connection to an open database file when
the config of the second connection differs from the first. While
gpf holds a connection to a file, for example the connection of
`PhenoDb` or of `PhenoBrowser`, a plain `duckdb.connect(path)` to the
same file in the same process raises `duckdb.ConnectionException`.
The reverse order fails the same way. Code outside gpf that opens
a database file of gpf must open it with `duckdb_connect`.
"""
from __future__ import annotations

from pathlib import Path

import duckdb

STORAGE_COMPATIBILITY_VERSION = "v1.0.0"


def duckdb_connect(
    database: str | Path = ":memory:", *,
    read_only: bool = False,
) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection that writes the storage version v1.0.0."""
    return duckdb.connect(
        database,
        read_only=read_only,
        config={
            "storage_compatibility_version": STORAGE_COMPATIBILITY_VERSION,
        },
    )
