# pylint: disable=C0114,C0116,W0621
import argparse
import logging
import sys
from typing import Any

import pytest

from gpf.pheno import pheno_import
from gpf.pheno.common import PhenoImportConfig
from gpf.pheno.pheno_import import main

ARGV = ["-i", "instr", "-p", "ped.ped", "--pheno-id", "pid", "-o", "/w"]


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[argparse.Namespace]:
    """Patch the import so that main records its arguments."""
    recorded: list[argparse.Namespace] = []

    def fake_import(
        _config: Any, _instance: Any, args: argparse.Namespace,
    ) -> None:
        recorded.append(args)

    monkeypatch.setattr(pheno_import, "import_pheno_data", fake_import)
    monkeypatch.setattr(pheno_import, "get_gpf_instance", lambda _: None)
    return recorded


def _raise_from_import(
    monkeypatch: pytest.MonkeyPatch, error: BaseException,
) -> None:
    def fake_import(*_args: Any) -> None:
        raise error

    monkeypatch.setattr(pheno_import, "import_pheno_data", fake_import)
    monkeypatch.setattr(pheno_import, "get_gpf_instance", lambda _: None)


def test_main_returns_zero_and_defaults_task_dirs(
    calls: list[argparse.Namespace],
) -> None:
    assert main(ARGV) == 0

    assert len(calls) == 1
    assert calls[0].task_status_dir == "/w/.task-progress/pid"
    assert calls[0].task_log_dir == "/w/.task-log/pid"


def test_main_keeps_explicit_task_dirs(
    calls: list[argparse.Namespace],
) -> None:
    assert main([*ARGV, "-d", "/s", "--task-log-dir", "/l"]) == 0

    assert calls[0].task_status_dir == "/s"
    assert calls[0].task_log_dir == "/l"


def test_main_empty_pheno_id_passes_and_task_dirs_end_with_slash(
    calls: list[argparse.Namespace],
) -> None:
    argv = ["-i", "instr", "-p", "ped.ped", "--pheno-id", "", "-o", "/w"]

    assert main(argv) == 0

    assert calls[0].task_status_dir == "/w/.task-progress/"
    assert calls[0].task_log_dir == "/w/.task-log/"


@pytest.mark.parametrize("argv, message", [
    ([], "missing instruments directory parameter"),
    (["-o", "/w"], "missing instruments directory parameter"),
    (
        ["-p", "ped.ped", "--pheno-id", "pid"],
        "missing instruments directory parameter",
    ),
    (["-i", "instr"], "missing pedigree filename"),
    (
        ["-i", "instr", "--pheno-id", "pid"],
        "missing pedigree filename",
    ),
    (["-i", "instr", "-p", "ped.ped"], "missing pheno db name"),
])
def test_main_missing_required_argument_reports_usage_error(
    argv: list[str],
    message: str,
    capsys: pytest.CaptureFixture[str],
    calls: list[argparse.Namespace],
) -> None:
    with pytest.raises(SystemExit) as exc:
        main(argv)

    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "usage:" in err
    assert f"error: {message}" in err
    assert calls == []


def test_main_keyboard_interrupt_returns_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _raise_from_import(monkeypatch, KeyboardInterrupt())

    assert main(ARGV) != 0


def test_main_value_error_returns_two_and_writes_stderr(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _raise_from_import(monkeypatch, ValueError("boom"))

    result = main(ARGV)

    assert result == 2
    err = capsys.readouterr().err
    assert err.endswith(
        "pheno_import.py: ValueError('boom')\n"
        "                 for help use --help")


def test_main_validation_error_of_config_returns_two(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def invalid_config(_args: argparse.Namespace) -> PhenoImportConfig:
        return PhenoImportConfig.model_validate({"id": "pid"})

    monkeypatch.setattr(pheno_import, "transform_cli_args", invalid_config)
    monkeypatch.setattr(pheno_import, "get_gpf_instance", lambda _: None)

    result = main(ARGV)

    assert result == 2
    err = capsys.readouterr().err
    assert "validation errors for PhenoImportConfig" in err
    assert err.endswith("                 for help use --help")


def test_main_other_exception_leaves_main(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _raise_from_import(monkeypatch, RuntimeError("bad"))

    with pytest.raises(RuntimeError, match="bad"):
        main(ARGV)


def test_main_argv_none_reads_sys_argv_and_warns_on_old_name(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    calls: list[argparse.Namespace],
) -> None:
    monkeypatch.setattr(sys, "argv", ["/bin/pheno_import", *ARGV])

    with caplog.at_level(logging.WARNING, logger=pheno_import.logger.name):
        result = main()

    assert result == 0
    assert calls[0].task_status_dir == "/w/.task-progress/pid"
    assert (
        "/bin/pheno_import tool is deprecated! Use import_phenotypes."
        in caplog.messages
    )


def test_main_argv_none_with_import_phenotypes_name_does_not_warn(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    calls: list[argparse.Namespace],
) -> None:
    monkeypatch.setattr(sys, "argv", ["/bin/import_phenotypes", *ARGV])

    with caplog.at_level(logging.WARNING, logger=pheno_import.logger.name):
        result = main()

    assert result == 0
    assert calls[0].task_status_dir == "/w/.task-progress/pid"
    assert not any("deprecated" in m for m in caplog.messages)
