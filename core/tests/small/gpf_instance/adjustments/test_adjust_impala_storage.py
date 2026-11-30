# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
from collections.abc import Callable
from typing import Any

import pytest
import yaml

from gpf.gpf_instance.adjustments.adjust_impala_storage import (
    AdjustImpalaStorageCommand,
)
from gpf.gpf_instance.adjustments.gpf_instance_adjustments import (
    cli,
)


def _impala_storage() -> dict[str, Any]:
    return {
        "id": "genotype_impala",
        "storage_type": "impala",
        "read_only": True,
        "hdfs": {
            "base_dir": "/user/data_hg38_local/studies",
            "host": "hdfs",
            "port": "8020",
        },
        "impala": {
            "db": "data_hg38_local",
            "hosts": [
                "impala1",
                "impala2",
            ],
            "port": "21050",
            "pool_size": "3",
        },
    }


def _duckdb_storage() -> dict[str, Any]:
    return {
        "id": "duckdb",
        "storage_type": "duckdb",
        "db": "duckdb.db",
        "base_dir": "/duckdb_storage",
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


def _storages(cmd: AdjustImpalaStorageCommand) -> Any:
    return cmd.config["genotype_storage"]["storages"]


def _read_storages(config_file: pathlib.Path) -> Any:
    with open(config_file, "r") as f:
        return yaml.safe_load(f)["genotype_storage"]["storages"]


def test_execute_sets_all_five_values(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_impala_storage()])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala",
        read_only=False,
        hdfs_host="new_hdfs",
        hdfs_base_dir="/new/base_dir",
        impala_hosts=["new_impala"],
        impala_db="new_db",
    )

    cmd.execute()

    storage = _storages(cmd)[0]
    assert storage["read_only"] is False
    assert storage["hdfs"]["host"] == "new_hdfs"
    assert storage["hdfs"]["base_dir"] == "/new/base_dir"
    assert storage["impala"]["hosts"] == ["new_impala"]
    assert storage["impala"]["db"] == "new_db"


@pytest.fixture
def gpf_instance_config(write_instance: WriteInstance) -> pathlib.Path:
    """Fixture for GPF instance config."""
    return write_instance([_impala_storage()])


def test_gpf_instance_adjust_impala_storage(
    gpf_instance_config: pathlib.Path,
) -> None:
    """Test adjustment of impala storage base_dir."""

    cli([
        "-i", str(gpf_instance_config.parent),
        "impala-storage",
        "--storage-id", "genotype_impala",
        "--hdfs-host", "localhost",
        "--impala-hosts", "localhost",
        "--no-read-only",
    ])

    storages = _read_storages(gpf_instance_config)
    assert storages[0]["impala"]["db"] == "data_hg38_local"
    assert storages[0]["hdfs"]["base_dir"] == "/user/data_hg38_local/studies"
    assert storages[0]["hdfs"]["host"] == "localhost"
    assert storages[0]["impala"]["hosts"] == ["localhost"]


def test_execute_with_all_values_none_keeps_storage(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_impala_storage()])
    # `read_only` is annotated `bool`, but `cli` passes `None` when the user
    # gives neither `--read-only` nor `--no-read-only` (BooleanOptionalAction).
    # The test pins that real call, so it passes `None` against the annotation.
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala", read_only=None,  # type: ignore[arg-type]
    )

    cmd.execute()

    storage = _storages(cmd)[0]
    assert storage["read_only"] is True
    assert storage["hdfs"]["host"] == "hdfs"
    assert storage["hdfs"]["base_dir"] == "/user/data_hg38_local/studies"
    assert storage["impala"]["hosts"] == ["impala1", "impala2"]
    assert storage["impala"]["db"] == "data_hg38_local"


def test_execute_skips_storage_with_another_id(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(), _impala_storage()])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala",
        read_only=False, impala_db="new_db",
    )

    cmd.execute()

    duckdb, impala = _storages(cmd)
    assert impala["impala"]["db"] == "new_db"
    assert impala["read_only"] is False
    assert duckdb.to_dict() == _duckdb_storage()


def test_execute_raises_when_no_storage_matches(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage(), _impala_storage()])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "missing", read_only=False,
    )

    with pytest.raises(
        ValueError, match=r"^unable to find storage missing$",
    ):
        cmd.execute()

    duckdb, impala = _storages(cmd)
    assert duckdb.to_dict() == _duckdb_storage()
    assert impala["read_only"] is True


def test_execute_raises_when_storage_is_not_impala(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_duckdb_storage()])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "duckdb", read_only=False,
    )

    with pytest.raises(ValueError, match=r"^storage duckdb is not Impala$"):
        cmd.execute()

    assert _storages(cmd)[0].to_dict() == _duckdb_storage()


def test_execute_raises_when_storage_has_no_storage_type(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    storage = _impala_storage()
    del storage["storage_type"]
    write_instance([storage])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala", read_only=False,
    )

    with pytest.raises(
        ValueError, match=r"^storage genotype_impala is not Impala$",
    ):
        cmd.execute()

    assert _storages(cmd)[0]["read_only"] is True


def test_execute_writes_empty_string_hdfs_host(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_impala_storage()])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala", read_only=True, hdfs_host="",
    )

    cmd.execute()

    assert _storages(cmd)[0]["hdfs"]["host"] == ""


def test_execute_replaces_whole_impala_hosts_list(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_impala_storage()])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala",
        read_only=True, impala_hosts=["impala3"],
    )

    cmd.execute()

    assert _storages(cmd)[0]["impala"]["hosts"] == ["impala3"]


def test_execute_changes_only_first_storage_with_same_id(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    write_instance([_impala_storage(), _impala_storage()])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala",
        read_only=False, impala_db="new_db",
    )

    cmd.execute()

    first, second = _storages(cmd)
    assert first["read_only"] is False
    assert first["impala"]["db"] == "new_db"
    assert second.to_dict() == _impala_storage()


def test_execute_fails_on_storage_without_hdfs(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    storage = _impala_storage()
    del storage["hdfs"]
    write_instance([storage])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala",
        read_only=False, hdfs_host="new_hdfs", impala_db="new_db",
    )

    with pytest.raises(TypeError, match="does not support item assignment"):
        cmd.execute()

    result = _storages(cmd)[0]
    assert result["read_only"] is False
    assert result["impala"]["db"] == "data_hg38_local"


def test_execute_fails_on_storage_without_hdfs_for_base_dir(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    storage = _impala_storage()
    del storage["hdfs"]
    write_instance([storage])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala",
        read_only=False, hdfs_base_dir="/new/base_dir",
    )

    with pytest.raises(TypeError, match="does not support item assignment"):
        cmd.execute()

    assert _storages(cmd)[0]["read_only"] is False


def test_execute_fails_on_storage_without_impala(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    storage = _impala_storage()
    del storage["impala"]
    write_instance([storage])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala",
        read_only=False, hdfs_host="new_hdfs", impala_hosts=["impala3"],
    )

    with pytest.raises(TypeError, match="does not support item assignment"):
        cmd.execute()

    result = _storages(cmd)[0]
    assert result["read_only"] is False
    assert result["hdfs"]["host"] == "new_hdfs"


def test_execute_fails_on_storage_without_impala_for_db(
    tmp_path: pathlib.Path, write_instance: WriteInstance,
) -> None:
    storage = _impala_storage()
    del storage["impala"]
    write_instance([storage])
    cmd = AdjustImpalaStorageCommand(
        str(tmp_path), "genotype_impala",
        read_only=False, impala_db="new_db",
    )

    with pytest.raises(TypeError, match="does not support item assignment"):
        cmd.execute()

    assert _storages(cmd)[0]["read_only"] is False


def test_cli_writes_file_after_execute_raises(
    write_instance: WriteInstance,
) -> None:
    storage = _impala_storage()
    del storage["impala"]
    config_file = write_instance([storage])

    with pytest.raises(TypeError, match="does not support item assignment"):
        cli([
            "-i", str(config_file.parent),
            "impala-storage",
            "--storage-id", "genotype_impala",
            "--no-read-only",
            "--hdfs-host", "new_hdfs",
            "--impala-db", "new_db",
        ])

    result = _read_storages(config_file)[0]
    assert result["read_only"] is False
    assert result["hdfs"]["host"] == "new_hdfs"
    assert result["impala"] is None


def test_cli_without_read_only_flag_keeps_read_only(
    write_instance: WriteInstance,
) -> None:
    config_file = write_instance([_impala_storage()])

    cli([
        "-i", str(config_file.parent),
        "impala-storage",
        "--storage-id", "genotype_impala",
        "--impala-db", "new_db",
        "--hdfs-base-dir", "/new/base_dir",
    ])

    result = _read_storages(config_file)[0]
    assert result["read_only"] is True
    assert result["impala"]["db"] == "new_db"
    assert result["hdfs"]["base_dir"] == "/new/base_dir"
    assert result["hdfs"]["host"] == "hdfs"
