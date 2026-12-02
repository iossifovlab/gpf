# pylint: disable=C0114,C0116,W0621
import argparse
import logging
import sys
import textwrap
from pathlib import Path
from typing import Any

import pydantic
import pytest
from gain.genomic_resources.testing import setup_directories

from gpf.pheno import import_tools
from gpf.pheno.common import PhenoImportConfig
from gpf.pheno.import_tools import main

BASE = textwrap.dedent("""
    instrument_files:
        - i.csv
    pedigree: f.ped
    person_column: p
""")

LOGGER = "gpf.pheno.import_tools"
WARNING = "tool is deprecated! Use import_phenotypes."


class Recorder:
    """Record the arguments of each call of import_pheno_data."""

    def __init__(self) -> None:
        self.calls: list[tuple[PhenoImportConfig, Any, argparse.Namespace]] \
            = []
        self.instance_configs: list[PhenoImportConfig] = []
        self.instance: Any = None

    @property
    def config(self) -> PhenoImportConfig:
        assert len(self.calls) == 1
        return self.calls[0][0]

    @property
    def args(self) -> argparse.Namespace:
        assert len(self.calls) == 1
        return self.calls[0][2]


@pytest.fixture
def rec(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    """Patch import_tools so that main records its arguments."""
    recorder = Recorder()

    def fake_import(
        config: PhenoImportConfig, instance: Any, args: argparse.Namespace,
    ) -> None:
        recorder.calls.append((config, instance, args))

    def fake_instance(config: PhenoImportConfig) -> Any:
        recorder.instance_configs.append(config)
        return recorder.instance

    monkeypatch.setattr(import_tools, "import_pheno_data", fake_import)
    monkeypatch.setattr(import_tools, "get_gpf_instance", fake_instance)
    return recorder


def write_conf(root: Path, body: str, name: str = "c1.yaml") -> Path:
    setup_directories(root, {name: body})
    return root / name


def conf_s1(root: Path) -> Path:
    return write_conf(root, "id: s1\nwork_dir: out\n" + BASE)


# --- argv and the deprecation warning ---------------------------------------


def test_main_with_argv_list_returns_zero_and_sets_paths(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = conf_s1(tmp_path)

    assert main([str(conf)]) == 0

    assert rec.config.input_dir == str(tmp_path)
    assert rec.config.work_dir == str(tmp_path / "out")
    assert rec.args.task_status_dir == \
        str(tmp_path / "out" / ".task-progress" / "s1")
    assert rec.args.task_log_dir == str(tmp_path / "out" / ".task-log" / "s1")
    assert not hasattr(rec.args, "project")


@pytest.mark.parametrize(
    "prog", ["/bin/import_phenotypes", "import_phenotypes"])
def test_main_without_argv_reads_sys_argv_and_does_not_warn(
    tmp_path: Path, rec: Recorder, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture, prog: str,
) -> None:
    conf = conf_s1(tmp_path)
    monkeypatch.setattr(sys, "argv", [prog, str(conf)])

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert main() == 0

    assert len(rec.calls) == 1
    assert rec.config.id == "s1"
    assert WARNING not in caplog.text


@pytest.mark.parametrize(
    "prog", ["/bin/import_tools_pheno", "import_phenotypes.py"])
def test_main_without_argv_warns_for_other_tool_name(
    tmp_path: Path, rec: Recorder, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture, prog: str,
) -> None:
    conf = conf_s1(tmp_path)
    monkeypatch.setattr(sys, "argv", [prog, str(conf)])

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert main() == 0

    assert len(rec.calls) == 1
    records = [r for r in caplog.records if r.name == LOGGER]
    assert [r.getMessage() for r in records] == [f"{prog} {WARNING}"]
    assert records[0].levelno == logging.WARNING


def test_main_with_empty_argv_does_not_read_sys_argv(
    tmp_path: Path, rec: Recorder, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    conf = conf_s1(tmp_path)
    monkeypatch.setattr(sys, "argv", ["import_phenotypes", str(conf)])

    with pytest.raises(SystemExit) as excinfo:
        main([])

    assert excinfo.value.code == 2
    assert "the following arguments are required: project" in \
        capsys.readouterr().err
    assert rec.calls == []


# --- input_dir ----------------------------------------------------------------


def test_main_input_dir_dot_becomes_project_dir(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(
        tmp_path, "id: s1\nwork_dir: out\ninput_dir: '.'\n" + BASE)

    main([str(conf)])

    assert rec.config.input_dir == str(tmp_path)


def test_main_keeps_absolute_input_dir(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(
        tmp_path, "id: s1\nwork_dir: out\ninput_dir: /abs/inp\n" + BASE)

    main([str(conf)])

    assert rec.config.input_dir == "/abs/inp"


def test_main_null_input_dir_raises_type_error(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(
        tmp_path, "id: s1\nwork_dir: out\ninput_dir: null\n" + BASE)

    with pytest.raises(TypeError):
        main([str(conf)])

    assert rec.calls == []


# --- work_dir -----------------------------------------------------------------


def test_main_missing_work_dir_becomes_project_dir_and_id(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(tmp_path, "id: s2\n" + BASE)

    main([str(conf)])

    assert rec.config.work_dir == str(tmp_path / "s2")
    assert rec.args.task_status_dir == \
        str(tmp_path / "s2" / ".task-progress" / "s2")
    assert rec.args.task_log_dir == str(tmp_path / "s2" / ".task-log" / "s2")


def test_main_null_work_dir_becomes_project_dir_and_id(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(tmp_path, "id: s3\nwork_dir: null\n" + BASE)

    main([str(conf)])

    assert rec.config.work_dir == str(tmp_path / "s3")


def test_main_empty_work_dir_becomes_project_dir_itself(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(tmp_path, "id: s8\nwork_dir: ''\n" + BASE)

    main([str(conf)])

    assert rec.config.work_dir == str(tmp_path)
    assert rec.args.task_status_dir == \
        str(tmp_path / ".task-progress" / "s8")


def test_main_keeps_absolute_work_dir(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(tmp_path, "id: s1\nwork_dir: /abs/w\n" + BASE)

    main([str(conf)])

    assert rec.config.work_dir == "/abs/w"
    assert rec.args.task_status_dir == "/abs/w/.task-progress/s1"


def test_main_joins_relative_paths_without_normalizing(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(
        tmp_path, "id: s1\nwork_dir: ../w\ninput_dir: ./in/../in2\n" + BASE)

    main([str(conf)])

    assert rec.config.work_dir == f"{tmp_path}/../w"
    assert rec.config.input_dir == f"{tmp_path}/in/../in2"
    assert rec.args.task_status_dir == f"{tmp_path}/../w/.task-progress/s1"


def test_main_relative_project_path_resolves_from_cwd(
    tmp_path: Path, rec: Recorder, monkeypatch: pytest.MonkeyPatch,
) -> None:
    conf_s1(tmp_path)
    monkeypatch.chdir(tmp_path)

    main(["c1.yaml"])

    assert rec.config.input_dir == str(tmp_path)
    assert rec.config.work_dir == str(tmp_path / "out")


# --- config errors ------------------------------------------------------------


def test_main_without_id_and_work_dir_raises_key_error(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(tmp_path, BASE)

    with pytest.raises(KeyError, match="'id'"):
        main([str(conf)])

    assert rec.calls == []
    assert rec.instance_configs == []


def test_main_without_id_but_with_work_dir_raises_validation_error(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(tmp_path, "work_dir: out\n" + BASE)

    with pytest.raises(pydantic.ValidationError) as excinfo:
        main([str(conf)])

    errors = excinfo.value.errors()
    assert [(e["loc"], e["msg"]) for e in errors] == \
        [(("id",), "Field required")]
    assert rec.calls == []


def test_main_unknown_key_raises_validation_error(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(tmp_path, "id: s1\nwork_dir: out\nbogus: 1\n" + BASE)

    with pytest.raises(
            pydantic.ValidationError, match="Extra inputs are not permitted"):
        main([str(conf)])

    assert rec.calls == []


def test_main_integer_id_without_work_dir_raises_type_error(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(tmp_path, "id: 12\n" + BASE)

    with pytest.raises(TypeError, match="unsupported operand"):
        main([str(conf)])

    assert rec.calls == []


def test_main_empty_yaml_raises_attribute_error(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = write_conf(tmp_path, "")

    with pytest.raises(AttributeError, match="'NoneType'"):
        main([str(conf)])

    assert rec.calls == []


def test_main_missing_project_file_raises_file_not_found(
    tmp_path: Path, rec: Recorder,
) -> None:
    with pytest.raises(FileNotFoundError):
        main([str(tmp_path / "missing.yaml")])

    assert rec.calls == []


# --- task directories and the namespace ---------------------------------------


def test_main_keeps_given_relative_task_dirs(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = conf_s1(tmp_path)

    main([str(conf), "-d", "rel/tsd", "--task-log-dir", "rel/tld"])

    assert rec.args.task_status_dir == "rel/tsd"
    assert rec.args.task_log_dir == "rel/tld"


def test_main_given_status_dir_keeps_default_log_dir(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = conf_s1(tmp_path)

    main([str(conf), "--tsd", "x"])

    assert rec.args.task_status_dir == "x"
    assert rec.args.task_log_dir == str(tmp_path / "out" / ".task-log" / "s1")


def test_main_given_log_dir_keeps_default_status_dir(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = conf_s1(tmp_path)

    main([str(conf), "--task-log-dir", "y"])

    assert rec.args.task_status_dir == \
        str(tmp_path / "out" / ".task-progress" / "s1")
    assert rec.args.task_log_dir == "y"


def test_main_passes_parsed_options_in_namespace(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = conf_s1(tmp_path)

    main([str(conf), "-v", "-v", "-j", "3"])

    assert rec.args.verbose == 2
    assert rec.args.jobs == 3
    assert {"verbose", "task_status_dir", "task_log_dir"} <= set(
        vars(rec.args))
    assert "project" not in vars(rec.args)


# --- collaborators ------------------------------------------------------------


def test_main_passes_gpf_instance_and_same_config(
    tmp_path: Path, rec: Recorder,
) -> None:
    conf = conf_s1(tmp_path)
    rec.instance = object()

    assert main([str(conf)]) == 0

    assert len(rec.instance_configs) == 1
    assert rec.instance_configs[0] is rec.config
    assert rec.calls[0][1] is rec.instance


def test_main_does_not_catch_import_errors(
    tmp_path: Path, rec: Recorder, monkeypatch: pytest.MonkeyPatch,
) -> None:
    conf = conf_s1(tmp_path)

    def fake_import(*_args: Any) -> None:
        raise ValueError("boom")

    monkeypatch.setattr(import_tools, "import_pheno_data", fake_import)

    with pytest.raises(ValueError, match="boom"):
        main([str(conf)])

    assert len(rec.instance_configs) == 1


def test_main_does_not_catch_gpf_instance_errors(
    tmp_path: Path, rec: Recorder, monkeypatch: pytest.MonkeyPatch,
) -> None:
    conf = conf_s1(tmp_path)

    def fake_instance(_config: Any) -> None:
        raise ValueError("no instance")

    monkeypatch.setattr(import_tools, "get_gpf_instance", fake_instance)

    with pytest.raises(ValueError, match="no instance"):
        main([str(conf)])

    assert rec.calls == []
