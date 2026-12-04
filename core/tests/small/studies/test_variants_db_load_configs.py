# pylint: disable=C0114,C0116
# pylint: disable=protected-access
import pathlib
import textwrap

import pytest
from gain.testing.t4c8_import import setup_t4c8_grr

from gpf.gpf_instance.gpf_instance import GPFInstance


def _write_instance_config(
    instance_dir: pathlib.Path, extra: str,
) -> pathlib.Path:
    instance_dir.mkdir()
    config_path = instance_dir / "gpf_instance.yaml"
    config_path.write_text(textwrap.dedent("""\
        instance_id: load_configs_test
        reference_genome:
          resource_id: t4c8_genome
        gene_models:
          resource_id: t4c8_genes
    """) + extra)
    return config_path


def _write_config(
    root: pathlib.Path, config_id: str, body: str = "",
) -> None:
    (root / config_id).mkdir(parents=True)
    (root / config_id / f"{config_id}.yaml").write_text(
        f"id: {config_id}\n{body}")


def test_empty_studies_section_reads_conf_dir_studies(
    tmp_path: pathlib.Path,
) -> None:
    instance_dir = tmp_path / "instance"
    config_path = _write_instance_config(instance_dir, "studies: {}\n")
    instance = GPFInstance.build(
        config_path, grr=setup_t4c8_grr(tmp_path / "grr"))
    try:
        variants_db = instance._variants_db
        _write_config(instance_dir / "studies", "st1")

        configs = variants_db._load_study_configs()

        assert variants_db.dae_config.studies.dir is None
        assert list(configs) == ["st1"]
    finally:
        instance.shutdown()


def test_empty_datasets_section_reads_conf_dir_datasets(
    tmp_path: pathlib.Path,
) -> None:
    instance_dir = tmp_path / "instance"
    config_path = _write_instance_config(instance_dir, "datasets: {}\n")
    instance = GPFInstance.build(
        config_path, grr=setup_t4c8_grr(tmp_path / "grr"))
    try:
        variants_db = instance._variants_db
        _write_config(
            instance_dir / "datasets", "ds1", "studies: [st1]\n")

        configs = variants_db._load_group_configs()

        assert variants_db.dae_config.datasets.dir is None
        assert list(configs) == ["ds1"]
        assert list(configs["ds1"].studies) == ["st1"]
    finally:
        instance.shutdown()


def test_study_with_enabled_false_is_skipped_and_without_enabled_is_kept(
    tmp_path: pathlib.Path,
) -> None:
    instance_dir = tmp_path / "instance"
    config_path = _write_instance_config(instance_dir, "")
    instance = GPFInstance.build(
        config_path, grr=setup_t4c8_grr(tmp_path / "grr"))
    try:
        variants_db = instance._variants_db
        studies_dir = instance_dir / "studies"
        _write_config(studies_dir, "disabled", "enabled: false\n")
        _write_config(studies_dir, "plain")

        configs = variants_db._load_study_configs()

        assert list(configs) == ["plain"]
        assert configs["plain"].enabled is None
    finally:
        instance.shutdown()


def test_study_config_without_id_raises_assertion_error(
    tmp_path: pathlib.Path,
) -> None:
    instance_dir = tmp_path / "instance"
    config_path = _write_instance_config(instance_dir, "")
    instance = GPFInstance.build(
        config_path, grr=setup_t4c8_grr(tmp_path / "grr"))
    try:
        variants_db = instance._variants_db
        no_id_dir = instance_dir / "studies" / "no_id"
        no_id_dir.mkdir(parents=True)
        (no_id_dir / "no_id.yaml").write_text("has_denovo: false\n")

        with pytest.raises(AssertionError):
            variants_db._load_study_configs()
    finally:
        instance.shutdown()
