"""Verify DuckDB storage selection through the factory APIs."""

from importlib.metadata import entry_points

import pytest

from gpf.genotype_storage.genotype_storage_registry import (
    get_genotype_storage_factory,
)
from gpf.import_tools.import_tools import get_import_storage_factory


@pytest.mark.parametrize("group", [
    "gpf.genotype_storage.factories",
    "gpf.import_tools.storages",
])
def test_retired_storage_entry_point_is_absent(group: str) -> None:
    assert "duckdb_legacy" not in entry_points(group=group).names


@pytest.mark.parametrize(("group", "name"), [
    ("gpf.genotype_storage.factories", "duckdb"),
    ("gpf.genotype_storage.factories", "duckdb_parquet"),
    ("gpf.genotype_storage.factories", "duckdb_s3"),
    ("gpf.genotype_storage.factories", "duckdb_s3_parquet"),
    ("gpf.genotype_storage.factories", "inmemory"),
    ("gpf.genotype_storage.factories", "parquet"),
    ("gpf.import_tools.storages", "duckdb"),
    ("gpf.import_tools.storages", "duckdb_parquet"),
    ("gpf.import_tools.storages", "duckdb_s3"),
    ("gpf.import_tools.storages", "duckdb_s3_parquet"),
    ("gpf.import_tools.storages", "inmemory"),
    ("gpf.import_tools.storages", "parquet"),
    ("gpf.import_tools.storages", "schema2"),
])
def test_supported_storage_entry_point_loads(group: str, name: str) -> None:
    factory = entry_points(group=group)[name].load()

    assert callable(factory)


def test_retired_genotype_storage_names_replacements() -> None:
    with pytest.raises(
        ValueError, match=r"'duckdb_legacy'.*'duckdb'.*'duckdb_parquet'",
    ):
        get_genotype_storage_factory("duckdb_legacy")


def test_retired_import_storage_names_replacements() -> None:
    with pytest.raises(
        ValueError, match=r"'duckdb_legacy'.*'duckdb'.*'duckdb_parquet'",
    ):
        get_import_storage_factory("duckdb_legacy")
