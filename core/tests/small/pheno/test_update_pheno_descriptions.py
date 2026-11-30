# pylint: disable=W0621,C0114,C0116
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
import pytest_mock
import yaml

from gpf.pheno import update_pheno_descriptions as tool


def _write_project(tmp_path: Path, **overrides: Any) -> Path:
    config: dict[str, Any] = {
        "id": "proj",
        "input_dir": "inputs",
        "instrument_files": ["instruments"],
        "pedigree": "ped.ped",
        "person_column": "person_id",
    }
    config.update(overrides)
    config = {k: v for k, v in config.items() if v is not ...}
    project = tmp_path / "project" / "import.yaml"
    project.parent.mkdir(parents=True, exist_ok=True)
    project.write_text(yaml.safe_dump(config))
    return project


@pytest.fixture
def mocks(mocker: pytest_mock.MockerFixture) -> dict[str, MagicMock]:
    return {
        "measures": mocker.patch.object(
            tool, "load_measure_descriptions",
            return_value={"i1.m1": "measure one"}),
        "instruments": mocker.patch.object(
            tool, "load_instrument_descriptions",
            return_value={"i1": "instrument one"}),
        "pheno_db": mocker.patch.object(tool, "PhenoDb"),
        "browser": mocker.patch.object(tool, "PhenoBrowser"),
        "save": mocker.patch.object(tool, "save_descriptions"),
        "validate": mocker.spy(tool.PhenoImportConfig, "model_validate"),
    }


def _argv(tmp_path: Path, project: Path) -> list[str]:
    return [
        str(project),
        str(tmp_path / "db" / "pheno.db"),
        str(tmp_path / "db" / "browser.db"),
    ]


def test_main_resolves_relative_input_dir_and_returns_0(
    tmp_path: Path, mocks: dict[str, MagicMock],
) -> None:
    project = _write_project(tmp_path)

    result = tool.main(_argv(tmp_path, project))

    assert result == 0
    mocks["measures"].assert_called_once_with(
        str(project.parent / "inputs"), None)
    mocks["instruments"].assert_called_once_with(
        str(project.parent / "inputs"), None)


def test_main_keeps_absolute_input_dir(
    tmp_path: Path, mocks: dict[str, MagicMock],
) -> None:
    abs_input = tmp_path / "elsewhere"
    project = _write_project(tmp_path, input_dir=str(abs_input))

    tool.main(_argv(tmp_path, project))

    assert mocks["measures"].call_args.args[0] == str(abs_input)


def test_main_missing_input_dir_becomes_project_dir(
    tmp_path: Path, mocks: dict[str, MagicMock],
) -> None:
    project = _write_project(tmp_path, input_dir=...)

    tool.main(_argv(tmp_path, project))

    assert mocks["measures"].call_args.args[0] == str(project.parent)


@pytest.mark.parametrize("work_dir", [..., None], ids=["missing", "null"])
def test_main_unset_work_dir_becomes_project_dir_slash_id(
    tmp_path: Path, mocks: dict[str, MagicMock], work_dir: Any,
) -> None:
    project = _write_project(tmp_path, work_dir=work_dir)

    tool.main(_argv(tmp_path, project))

    raw_config = mocks["validate"].call_args.args[0]
    assert raw_config["work_dir"] == str(project.parent / "proj")


def test_main_keeps_set_work_dir(
    tmp_path: Path, mocks: dict[str, MagicMock],
) -> None:
    project = _write_project(tmp_path, work_dir="my_work")

    tool.main(_argv(tmp_path, project))

    raw_config = mocks["validate"].call_args.args[0]
    assert raw_config["work_dir"] == "my_work"


def test_main_no_work_dir_and_no_id_raises_key_error_before_validation(
    tmp_path: Path, mocks: dict[str, MagicMock],
) -> None:
    project = _write_project(tmp_path, id=...)

    with pytest.raises(KeyError, match="'id'"):
        tool.main(_argv(tmp_path, project))

    mocks["validate"].assert_not_called()


def test_main_passes_dictionaries_to_loaders(
    tmp_path: Path, mocks: dict[str, MagicMock],
) -> None:
    project = _write_project(
        tmp_path,
        data_dictionary={"dictionary": {"i1": {"m1": "measure one"}}},
        instrument_dictionary={"dictionary": {"i1": "instrument one"}},
    )

    tool.main(_argv(tmp_path, project))

    assert mocks["measures"].call_args.args[1].dictionary == {
        "i1": {"m1": "measure one"}}
    assert mocks["instruments"].call_args.args[1].dictionary == {
        "i1": "instrument one"}


def test_main_opens_dbs_writable_at_resolved_paths_and_saves(
    tmp_path: Path,
    mocks: dict[str, MagicMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _write_project(tmp_path)
    monkeypatch.chdir(tmp_path)

    tool.main([str(project), "rel/pheno.db", "rel/browser.db"])

    mocks["pheno_db"].assert_called_once_with(
        str((tmp_path / "rel" / "pheno.db").resolve()), read_only=False)
    mocks["browser"].assert_called_once_with(
        str((tmp_path / "rel" / "browser.db").resolve()), read_only=False)
    mocks["save"].assert_called_once_with(
        {"i1": "instrument one"},
        {"i1.m1": "measure one"},
        mocks["pheno_db"].return_value,
        mocks["browser"].return_value,
    )


def test_main_does_not_close_dbs(
    tmp_path: Path, mocks: dict[str, MagicMock],
) -> None:
    project = _write_project(tmp_path)

    tool.main(_argv(tmp_path, project))

    mocks["pheno_db"].return_value.close.assert_not_called()
    mocks["browser"].return_value.close.assert_not_called()


def test_main_reads_sys_argv_when_argv_is_none(
    tmp_path: Path,
    mocks: dict[str, MagicMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _write_project(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["update_pheno_descriptions", *_argv(tmp_path, project)])

    result = tool.main()

    assert result == 0
    mocks["measures"].assert_called_once_with(
        str(project.parent / "inputs"), None)


def test_main_two_positionals_raises_type_error(
    tmp_path: Path, mocks: dict[str, MagicMock],
) -> None:
    with pytest.raises(TypeError):
        tool.main([
            str(tmp_path / "pheno.db"), str(tmp_path / "browser.db")])

    mocks["measures"].assert_not_called()
