# pylint: disable=C0114,C0116
import pathlib
import re
from types import SimpleNamespace
from typing import Any, cast

import pytest

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.pheno.common import DestinationConfig, PhenoImportConfig
from gpf.pheno.pheno_import import determine_destination
from gpf.pheno.storage import PhenotypeStorage, PhenotypeStorageRegistry


def _config(
    destination: DestinationConfig | None = None,
) -> PhenoImportConfig:
    return PhenoImportConfig(
        id="t",
        input_dir="N/A",
        work_dir="N/A",
        instrument_files=[],
        pedigree="N/A",
        person_column="person_id",
        destination=destination,
    )


def _registry(*, with_storages: bool = True) -> PhenotypeStorageRegistry:
    registry = PhenotypeStorageRegistry()
    if with_storages:
        registry.register_default_storage(
            PhenotypeStorage({"id": "st1", "base_dir": "/data/st1"}))
        registry.register_phenotype_storage(
            PhenotypeStorage({"id": "st2", "base_dir": "/data/st2"}))
    return registry


def _instance(
    *,
    dae_config: dict[str, Any] | None = None,
    with_storages: bool = True,
) -> GPFInstance:
    if dae_config is None:
        dae_config = {"phenotype_data": {"dir": "/pheno"}}
    return cast(GPFInstance, SimpleNamespace(
        phenotype_storages=_registry(with_storages=with_storages),
        dae_config=dae_config,
    ))


def test_no_instance_and_no_destination_gives_nothing() -> None:
    assert determine_destination(None, _config()) == (None, None, None)


def test_no_instance_and_empty_destination_gives_nothing() -> None:
    result = determine_destination(None, _config(DestinationConfig()))

    assert result == (None, None, None)


def test_no_instance_ignores_storage_id() -> None:
    result = determine_destination(
        None, _config(DestinationConfig(storage_id="st2")))

    assert result == (None, None, None)


def test_storage_dir_without_instance() -> None:
    result = determine_destination(
        None, _config(DestinationConfig(storage_dir="/out")))

    assert result == (
        None, pathlib.Path("/out/t/t.db"), pathlib.Path("/out/t/t.yaml"),
    )


def test_storage_dir_ignores_instance() -> None:
    result = determine_destination(
        _instance(), _config(DestinationConfig(storage_dir="/out")))

    assert result == (
        None, pathlib.Path("/out/t/t.db"), pathlib.Path("/out/t/t.yaml"),
    )


def test_storage_dir_ignores_instance_and_storage_id() -> None:
    result = determine_destination(
        _instance(),
        _config(DestinationConfig(storage_id="st2", storage_dir="/out")),
    )

    assert result == (
        None, pathlib.Path("/out/t/t.db"), pathlib.Path("/out/t/t.yaml"),
    )


def test_empty_storage_dir_counts_as_set_and_gives_relative_paths() -> None:
    result = determine_destination(
        _instance(), _config(DestinationConfig(storage_dir="")))

    assert result == (
        None, pathlib.Path("t/t.db"), pathlib.Path("t/t.yaml"),
    )


def test_instance_without_destination_uses_default_storage() -> None:
    result = determine_destination(_instance(), _config())

    assert result == (
        None,
        pathlib.Path("/data/st1/t/t.db"),
        pathlib.Path("/pheno/t/t.yaml"),
    )


def test_default_storage_config_path_falls_back_to_conf_dir() -> None:
    instance = _instance(
        dae_config={"phenotype_data": None, "conf_dir": "/conf"})

    result = determine_destination(instance, _config())

    assert result == (
        None,
        pathlib.Path("/data/st1/t/t.db"),
        pathlib.Path("/conf/pheno/t/t.yaml"),
    )


def test_instance_with_named_storage_returns_its_id() -> None:
    result = determine_destination(
        _instance(), _config(DestinationConfig(storage_id="st2")))

    assert result == (
        "st2",
        pathlib.Path("/data/st2/t/t.db"),
        pathlib.Path("/pheno/t/t.yaml"),
    )


def test_instance_with_unknown_storage_id_raises() -> None:
    with pytest.raises(
        ValueError,
        match=re.escape("Phenotype storage nope not found in instance!"),
    ):
        determine_destination(
            _instance(), _config(DestinationConfig(storage_id="nope")))


def test_instance_with_empty_storage_id_raises_with_double_space() -> None:
    with pytest.raises(
        ValueError,
        match=re.escape("Phenotype storage  not found in instance!"),
    ):
        determine_destination(
            _instance(), _config(DestinationConfig(storage_id="")))


def test_instance_with_destination_without_storage_id_raises() -> None:
    with pytest.raises(
        ValueError,
        match=re.escape(
            "Cannot use gpf instance and destination without a storage id"),
    ):
        determine_destination(_instance(), _config(DestinationConfig()))


def test_instance_without_default_storage_raises() -> None:
    with pytest.raises(
        ValueError, match=re.escape("default phenotype storage not set"),
    ):
        determine_destination(_instance(with_storages=False), _config())
