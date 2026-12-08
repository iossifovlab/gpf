"""Diagnostics for retired genotype storage types."""


def check_retired_storage_type(storage_type: str) -> None:
    if storage_type == "duckdb_legacy":
        raise ValueError(
            "Storage type 'duckdb_legacy' has been retired. "
            "Use 'duckdb' or 'duckdb_parquet'.",
        )
