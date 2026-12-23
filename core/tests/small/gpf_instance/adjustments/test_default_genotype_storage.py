# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import pathlib
from typing import Any

import pytest
import toml
import yaml

from gpf.gpf_instance.adjustments.gpf_instance_adjustments import (
    DefaultGenotypeStorage,
    cli,
)


def _write_instance(
    root: pathlib.Path,
    default_storage: str = "a",
) -> pathlib.Path:
    config: dict[str, Any] = {
        "instance_id": "x",
        "reference_genome": {
            "resource_id": "hg38/genomes/GRCh38-hg38",
        },
        "gene_models": {
            "resource_id": "hg38/gene_models/refGene_v20170601",
        },
        "genotype_storage": {
            "default": default_storage,
            "storages": [
                {"id": "a", "storage_type": "inmemory"},
                {"id": "b", "storage_type": "inmemory"},
            ],
        },
    }
    config_file = root / "gpf_instance.yaml"
    config_file.write_text(yaml.safe_dump(config), encoding="utf8")
    return config_file


def _read_instance(root: pathlib.Path) -> Any:
    return yaml.safe_load(
        (root / "gpf_instance.yaml").read_text(encoding="utf8"))


def test_cli_id_replaces_instance_id(tmp_path: pathlib.Path) -> None:
    _write_instance(tmp_path)

    cli(["-i", str(tmp_path), "id", "newid"])

    assert _read_instance(tmp_path)["instance_id"] == "newid"


def test_cli_without_command_leaves_instance_unchanged(
    tmp_path: pathlib.Path,
) -> None:
    config_file = _write_instance(tmp_path)
    before = config_file.read_text(encoding="utf8")

    cli(["-i", str(tmp_path)])

    assert config_file.read_text(encoding="utf8") == before


def test_cli_storage_replaces_default_storage(
    tmp_path: pathlib.Path,
) -> None:
    _write_instance(tmp_path)

    cli(["-i", str(tmp_path), "storage", "b"])

    assert _read_instance(tmp_path)["genotype_storage"]["default"] == "b"


def _write_toml(path: pathlib.Path, config: dict[str, Any]) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(toml.dumps(config), encoding="utf8")
    return path


def _write_yaml(path: pathlib.Path, config: dict[str, Any]) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(config), encoding="utf8")
    return path


def _execute(root: pathlib.Path, storage_id: str) -> DefaultGenotypeStorage:
    with DefaultGenotypeStorage(str(root), storage_id) as cmd:
        assert isinstance(cmd, DefaultGenotypeStorage)
        cmd.execute()
    return cmd


def test_execute_replaces_default_storage(tmp_path: pathlib.Path) -> None:
    _write_instance(tmp_path)

    cmd = _execute(tmp_path, "b")

    assert cmd.config["genotype_storage"]["default"] == "b"
    assert _read_instance(tmp_path)["genotype_storage"]["default"] == "b"


def test_execute_keeps_default_storage_when_passed_the_same(
    tmp_path: pathlib.Path,
) -> None:
    _write_instance(tmp_path)

    cmd = _execute(tmp_path, "a")

    assert cmd.config["genotype_storage"]["default"] == "a"


def test_execute_sets_storage_id_of_toml_study_without_id(
    tmp_path: pathlib.Path,
) -> None:
    _write_instance(tmp_path)
    study = _write_toml(
        tmp_path / "studies" / "s1" / "s1.conf",
        {"id": "s1", "genotype_storage": {"storage_type": "x"}})

    _execute(tmp_path, "b")

    assert toml.loads(study.read_text(encoding="utf8")) == {
        "id": "s1",
        "genotype_storage": {"storage_type": "x", "id": "b"},
    }


@pytest.mark.parametrize("study_config", [
    {"id": "s2", "genotype_storage": {"id": "zz"}},
    {"id": "s3"},
    {"id": "s4", "genotype_storage": {"id": ""}},
])
def test_execute_leaves_toml_study_unchanged(
    tmp_path: pathlib.Path, study_config: dict[str, Any],
) -> None:
    _write_instance(tmp_path)
    study = _write_toml(
        tmp_path / "studies" / "s" / "s.conf", study_config)

    _execute(tmp_path, "b")

    assert toml.loads(study.read_text(encoding="utf8")) == study_config


def test_cli_storage_does_not_rewrite_unchanged_toml_study(
    tmp_path: pathlib.Path,
) -> None:
    _write_instance(tmp_path)
    study = tmp_path / "studies" / "s" / "s.conf"
    study.parent.mkdir(parents=True)
    content = (
        "# a comment\n"
        "id = 's'\n"
        "description = 'uses \\x86 build'\n"
        "[genotype_storage]\n"
        "id = 'a'\n"
    )
    study.write_text(content, encoding="utf8")

    cli(["-i", str(tmp_path), "storage", "b"])

    assert study.read_text(encoding="utf8") == content


@pytest.mark.parametrize("description", [
    r"'uses \x86 build'",
    r'"\u0001"',
    r'"\u007f"',
    r'"a \"quoted\" \\ and é"',
])
def test_cli_storage_keeps_strings_of_adjusted_toml_study(
    tmp_path: pathlib.Path, description: str,
) -> None:
    _write_instance(tmp_path)
    study = tmp_path / "studies" / "s" / "s.conf"
    study.parent.mkdir(parents=True)
    content = (
        f"id = 's'\ndescription = {description}\n"
        "[genotype_storage]\n"
    )
    study.write_text(content, encoding="utf8")
    expected = toml.loads(content)
    expected["genotype_storage"]["id"] = "b"

    cli(["-i", str(tmp_path), "storage", "b"])

    assert toml.loads(study.read_text(encoding="utf8")) == expected


def test_execute_skips_yaml_studies_and_datasets(
    tmp_path: pathlib.Path,
) -> None:
    _write_instance(tmp_path)
    config = {"id": "y", "genotype_storage": {"storage_type": "x"}}
    yaml_study = _write_yaml(tmp_path / "studies" / "y" / "y.yaml", config)
    dataset = _write_toml(tmp_path / "datasets" / "d" / "d.conf", config)

    _execute(tmp_path, "b")

    assert yaml.safe_load(yaml_study.read_text(encoding="utf8")) == config
    assert toml.loads(dataset.read_text(encoding="utf8")) == config


def test_execute_fails_on_unknown_default_and_still_writes_file(
    tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture,
) -> None:
    _write_instance(tmp_path, default_storage="zz")
    caplog.set_level(logging.ERROR, logger="gpf_instance_adjustments")

    with pytest.raises(ValueError, match=r"^zz$"):
        _execute(tmp_path, "b")

    written = _read_instance(tmp_path)["genotype_storage"]
    assert written["default"] == "zz"
    assert [storage["id"] for storage in written["storages"]] == ["a", "b"]
    assert len(caplog.records) == 1
    assert caplog.records[0].getMessage().startswith(
        "GPF instance misconfigured; "
        "current default genotype storage zz not found")


def test_execute_fails_on_unknown_storage_id_naming_the_passed_id(
    tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture,
) -> None:
    _write_instance(tmp_path)
    caplog.set_level(logging.ERROR, logger="gpf_instance_adjustments")

    with pytest.raises(ValueError, match=r"^zz$"):
        _execute(tmp_path, "zz")

    assert _read_instance(tmp_path)["genotype_storage"]["default"] == "a"
    assert len(caplog.records) == 1
    assert caplog.records[0].getMessage().startswith(
        "bad storage for GPF instance; "
        "passed genotype storage zz not found")


@pytest.mark.parametrize("study_config,expected", [
    ({"genotype_storage": {}}, {"genotype_storage": {"id": "b"}}),
    ({"genotype_storage": {"id": None}}, {"genotype_storage": {"id": "b"}}),
    ({"genotype_storage": {"id": ""}}, {"genotype_storage": {"id": ""}}),
    ({"genotype_storage": {"id": "zz"}}, {"genotype_storage": {"id": "zz"}}),
    ({"genotype_storage": None}, {"genotype_storage": None}),
    ({}, {}),
])
def test_adjust_study(
    tmp_path: pathlib.Path,
    study_config: dict[str, Any],
    expected: dict[str, Any],
) -> None:
    _write_instance(tmp_path)
    cmd = DefaultGenotypeStorage(str(tmp_path), "b")

    result = cmd.adjust_study("x", study_config)

    assert result == expected
