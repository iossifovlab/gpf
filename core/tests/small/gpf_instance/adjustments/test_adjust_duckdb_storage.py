# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import pathlib
from collections.abc import Callable
from typing import Any

import pytest
import yaml

from gpf.gpf_instance.adjustments.adjust_duckdb_storage import (
    AdjustDuckDbStorageCommand,
)
from gpf.gpf_instance.adjustments.gpf_instance_adjustments import (
    cli,
)


def _duckdb_storage(tmp_path: pathlib.Path) -> dict[str, Any]:
    return {
        "id": "duckdb",
        "storage_type": "duckdb",
        "db": "duckdb.db",
        "base_dir": str(tmp_path / "duckdb_storage"),
    }


def _duckdb_parquet_storage(tmp_path: pathlib.Path) -> dict[str, Any]:
    return {
        "id": "duckdb_parquet",
        "storage_type": "duckdb_parquet",
        "base_dir": str(tmp_path / "duckdb_storage" / "parquet"),
        "memory_limit": "12GB",
    }


def _impala_storage() -> dict[str, Any]:
    return {
        "id": "genotype_impala",
        "storage_type": "impala",
        "hdfs": {
            "base_dir": "/user/data_hg38_local/studies",
            "host": "hdfs",
            "port": "8020",
        },
        "impala": {
            "db": "data_hg38_local",
            "hosts": ["impala1"],
            "port": "21050",
            "pool_size": "3",
        },
    }


WriteInstance = Callable[[list[dict[str, Any]]], pathlib.Path]


@pytest.fixture
def write_instance(tmp_path: pathlib.Path) -> WriteInstance:
    """Write a gpf_instance.yaml with the given list of storages."""

    def _write(storages: list[dict[str, Any]]) -> pathlib.Path:
        config = {
            "instance_id": "test_gpf_instance_fixture",
            "reference_genome": {
                "resource_id": "hg38/genomes/GRCh38-hg38",
            },
            "gene_models": {
                "resource_id": "hg38/gene_models/refGene_v20170601",
            },
            "genotype_storage": {
                "storages": storages,
            },
        }
        config_file = tmp_path / "gpf_instance.yaml"
        with open(config_file, "w") as f:
            yaml.dump(config, f)
        return config_file

    return _write


@pytest.fixture
def gpf_instance_config(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> pathlib.Path:
    """Fixture for GPF instance config."""
    return write_instance([
        _duckdb_storage(tmp_path),
        _duckdb_parquet_storage(tmp_path),
    ])


def _storages(cmd: AdjustDuckDbStorageCommand) -> Any:
    return cmd.config["genotype_storage"]["storages"]


def _read_storages(config_file: pathlib.Path) -> Any:
    with open(config_file, "r") as f:
        return yaml.safe_load(f)["genotype_storage"]["storages"]


def test_gpf_instance_adjust_duckdb_parquet(
    gpf_instance_config: pathlib.Path,
) -> None:
    """Test adjustment of duckdb storage base_dir."""

    cli([
        "-i", str(gpf_instance_config.parent),
        "duckdb-storage",
        "--storage-id", "duckdb_parquet",
        "--base-dir", "/aaa/duckdb_storage",
    ])

    with open(gpf_instance_config, "r") as f:
        config = yaml.safe_load(f)
    storages = config["genotype_storage"]["storages"]

    assert storages[1]["base_dir"] == "/aaa/duckdb_storage"


def test_gpf_instance_adjust_duckdb(
    gpf_instance_config: pathlib.Path,
) -> None:
    """Test adjustment of duckdb storage base_dir."""

    cli([
        "-i", str(gpf_instance_config.parent),
        "duckdb-storage",
        "--storage-id", "duckdb",
        "--base-dir", "/aaa/duckdb_storage",
        "--db", "aaaaa.db",
        "--no-read-only",
    ])

    with open(gpf_instance_config, "r") as f:
        config = yaml.safe_load(f)
    storages = config["genotype_storage"]["storages"]

    assert storages[0]["base_dir"] == "/aaa/duckdb_storage"
    assert storages[0]["db"] == "aaaaa.db"
    assert not storages[0]["read_only"]


def test_execute_sets_values_of_duckdb_storage(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb",
        base_dir=str(tmp_path / "new"),
        db="new.db",
        memory_limit="16GB",
    )

    cmd.execute()

    storage = _storages(cmd)[0]
    assert storage["base_dir"] == str(tmp_path / "new")
    assert storage["db"] == "new.db"
    assert storage["memory_limit"] == "16GB"


def test_execute_writes_read_only_false(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb", read_only=False,
    )

    cmd.execute()

    assert _storages(cmd)[0]["read_only"] is False


def test_execute_skips_storage_with_another_id(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([
        _duckdb_storage(tmp_path), _duckdb_parquet_storage(tmp_path),
    ])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb_parquet", base_dir=str(tmp_path / "new"),
    )

    cmd.execute()

    duckdb, parquet = _storages(cmd)
    assert parquet["base_dir"] == str(tmp_path / "new")
    assert duckdb.to_dict() == _duckdb_storage(tmp_path)


def test_execute_raises_when_no_storage_matches(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
    caplog: pytest.LogCaptureFixture,
) -> None:
    write_instance([
        _duckdb_storage(tmp_path), _duckdb_parquet_storage(tmp_path),
    ])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "missing", base_dir=str(tmp_path / "new"),
    )

    with caplog.at_level(logging.ERROR), pytest.raises(
        ValueError, match=r"^unable to find storage missing$",
    ):
        cmd.execute()

    assert (
        f"unable to find storage (missing) in instance at {tmp_path}"
        in caplog.messages
    )
    duckdb, parquet = _storages(cmd)
    assert duckdb.to_dict() == _duckdb_storage(tmp_path)
    assert parquet.to_dict() == _duckdb_parquet_storage(tmp_path)


def test_execute_raises_when_storage_is_not_duckdb(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_impala_storage()])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "genotype_impala", base_dir=str(tmp_path / "new"),
    )

    with pytest.raises(
        ValueError, match=r"^unexpected storage type: impala$",
    ):
        cmd.execute()

    assert _storages(cmd)[0].to_dict() == _impala_storage()


def test_execute_skips_keys_that_parquet_model_does_not_have(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_parquet_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb_parquet",
        read_only=False, db="new.db", command="duckdb-storage",
    )

    cmd.execute()

    assert _storages(cmd)[0].to_dict() == _duckdb_parquet_storage(tmp_path)


def test_execute_skips_endpoint_url_on_duckdb_storage(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb", endpoint_url="http://localhost:9000",
    )

    cmd.execute()

    assert _storages(cmd)[0].to_dict() == _duckdb_storage(tmp_path)


def test_execute_skips_storage_id_key(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    adjustments: dict[str, Any] = {"storage_id": "other"}
    cmd = AdjustDuckDbStorageCommand(str(tmp_path), "duckdb")
    cmd.adjustments = adjustments

    cmd.execute()

    assert _storages(cmd)[0].to_dict() == _duckdb_storage(tmp_path)


def test_is_checked_key_accepts_equal_storage_id(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(str(tmp_path), "duckdb")

    result = cmd._is_checked_key(
        "storage_id", "duckdb", {"storage_type": "duckdb"})

    assert result is True


def test_is_checked_key_raises_on_other_storage_id(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
    caplog: pytest.LogCaptureFixture,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(str(tmp_path), "duckdb")

    with caplog.at_level(logging.ERROR), pytest.raises(
        ValueError,
        match=(
            r"^storage id \(other\) does not match "
            r"storage id in config \(duckdb\)$"
        ),
    ):
        cmd._is_checked_key(
            "storage_id", "other", {"storage_type": "duckdb"})

    assert (
        "storage id (other) does not match storage id in config (duckdb)"
        in caplog.messages
    )


def test_is_checked_key_returns_false_for_other_key(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(str(tmp_path), "duckdb")

    result = cmd._is_checked_key("db", "new.db", {"storage_type": "duckdb"})

    assert result is False


def test_execute_renames_storage_with_id_key(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(str(tmp_path), "duckdb", id="new")

    cmd.execute()

    assert _storages(cmd)[0]["id"] == "new"


def test_execute_skips_equal_storage_type(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb", storage_type="duckdb", db="new.db",
    )

    cmd.execute()

    storage = _storages(cmd)[0]
    assert storage["storage_type"] == "duckdb"
    assert storage["db"] == "new.db"


def test_execute_raises_on_other_storage_type(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
    caplog: pytest.LogCaptureFixture,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb",
        db="new.db", storage_type="duckdb_parquet",
        base_dir=str(tmp_path / "new"),
    )

    with caplog.at_level(logging.ERROR), pytest.raises(
        ValueError,
        match=(
            r"^storage type \(duckdb_parquet\) does not match "
            r"storage type in config \(duckdb\)$"
        ),
    ):
        cmd.execute()

    assert (
        "storage type (duckdb_parquet) does not match "
        "storage type in config (duckdb)"
        in caplog.messages
    )
    storage = _storages(cmd)[0]
    assert storage["db"] == "new.db"
    assert storage["storage_type"] == "duckdb"
    assert storage["base_dir"] == str(tmp_path / "duckdb_storage")


def test_execute_skips_none_value(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    # `cli` passes `None` for each flag that the user does not give.
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb",
        read_only=None, db=None,  # type: ignore[arg-type]
    )

    cmd.execute()

    assert _storages(cmd)[0].to_dict() == _duckdb_storage(tmp_path)


def test_execute_strips_string_value(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_parquet_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb_parquet", memory_limit=" 16GB ",
    )

    cmd.execute()

    assert _storages(cmd)[0]["memory_limit"] == "16GB"


def test_execute_skips_string_of_spaces(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb", db="   ", base_dir="",
    )

    cmd.execute()

    assert _storages(cmd)[0].to_dict() == _duckdb_storage(tmp_path)


def test_execute_changes_only_first_storage_with_same_id(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path), _duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb", db="new.db",
    )

    cmd.execute()

    first, second = _storages(cmd)
    assert first["db"] == "new.db"
    assert second.to_dict() == _duckdb_storage(tmp_path)


def test_execute_raises_on_relative_base_dir_after_loop(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(tmp_path)])
    cmd = AdjustDuckDbStorageCommand(
        str(tmp_path), "duckdb", base_dir="rel", db="new.db",
    )

    with pytest.raises(ValueError, match="must be absolute path"):
        cmd.execute()

    storage = _storages(cmd)[0]
    assert storage["base_dir"] == "rel"
    assert storage["db"] == "new.db"


def test_cli_writes_file_after_execute_raises(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    config_file = write_instance([_duckdb_storage(tmp_path)])

    with pytest.raises(ValueError, match="must be absolute path"):
        cli([
            "-i", str(config_file.parent),
            "duckdb-storage",
            "--storage-id", "duckdb",
            "--base-dir", "rel",
        ])

    assert _read_storages(config_file)[0]["base_dir"] == "rel"


def test_cli_without_read_only_flag_keeps_read_only(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    storage = _duckdb_storage(tmp_path)
    storage["read_only"] = True
    config_file = write_instance([storage])

    cli([
        "-i", str(config_file.parent),
        "duckdb-storage",
        "--storage-id", "duckdb",
        "--db", "new.db",
    ])

    result = _read_storages(config_file)[0]
    assert result["read_only"] is True
    assert result["db"] == "new.db"
