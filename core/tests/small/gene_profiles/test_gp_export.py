# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import pathlib
import sys

import pytest
from box import Box
from pytest_mock import MockerFixture

from gpf.gene_profile.db import GeneProfileDB, GeneProfileDBWriter
from gpf.gene_profile.exporter import cli_export
from gpf.gene_profile.statistic import GPStatistic
from gpf.gpf_instance import GPFInstance


@pytest.fixture
def two_rows_gp(
    gp_config: Box, sample_gp: GPStatistic,
    gp_gpf_instance: GPFInstance,
    mocker: MockerFixture,
    tmp_path: pathlib.Path,
) -> GPFInstance:
    root_path = tmp_path
    gpdb_filename = str(root_path / "gpdb")
    gpdb = GeneProfileDBWriter(gp_config, gpdb_filename)
    gpdb.insert_gp(sample_gp)

    sample_gp.gene_symbol = "CHD7"
    sample_scores = sample_gp.gene_scores
    sample_scores["protection_scores"]["SFARI gene score"] = -11
    gpdb.insert_gp(sample_gp)

    mocker.patch.object(
        gp_gpf_instance,
        "_gene_profile_db",
        GeneProfileDB(gp_config, gpdb_filename),
    )

    return gp_gpf_instance


@pytest.fixture
def empty_gp(
    gp_config: Box,
    gp_gpf_instance: GPFInstance,
    mocker: MockerFixture,
    tmp_path: pathlib.Path,
) -> GPFInstance:
    gpdb_filename = str(tmp_path / "gpdb")
    GeneProfileDBWriter(gp_config, gpdb_filename)

    mocker.patch.object(
        gp_gpf_instance,
        "_gene_profile_db",
        GeneProfileDB(gp_config, gpdb_filename),
    )

    return gp_gpf_instance


def test_gp_export_no_output(
        two_rows_gp: GPFInstance,
        capsys: pytest.CaptureFixture) -> None:

    cli_export([], two_rows_gp)
    out, _err = capsys.readouterr()

    lines = list(filter(len, out.split("\n")))
    assert len(lines) == 3


def test_gp_export(
        two_rows_gp: GPFInstance,
        tmp_path: pathlib.Path) -> None:

    outfile = str(tmp_path / "gp_export.tsv")
    cli_export(["-o", outfile], two_rows_gp)

    assert (tmp_path / "gp_export.tsv").exists()
    content = (tmp_path / "gp_export.tsv").read_text()
    lines = list(filter(len, content.split("\n")))
    assert len(lines) == 3


class FakeGPInstance:
    """Instance with only the members that `cli_export` reads."""

    def __init__(
        self,
        gp_configuration: dict | None,
        pages: list[list[dict]],
    ) -> None:
        self._gp_configuration = gp_configuration
        self._pages = pages
        self.accessed_members: list[str] = []
        self.queried_pages: list[int] = []

    @property
    def dae_dir(self) -> str:
        self.accessed_members.append("dae_dir")
        return "/fake/dae_dir"

    def get_gp_configuration(self) -> dict | None:
        self.accessed_members.append("get_gp_configuration")
        return self._gp_configuration

    def query_gp_statistics(self, page: int) -> list[dict]:
        self.queried_pages.append(page)
        if page > len(self._pages):
            return []
        return self._pages[page - 1]


def test_gp_export_version_prints_version_and_exits_zero(
    capsys: pytest.CaptureFixture,
) -> None:
    fake = FakeGPInstance({"x": 1}, [[{"a": 1}]])

    with pytest.raises(SystemExit) as exc_info:
        cli_export(["--version"], fake)  # type: ignore[arg-type]

    assert exc_info.value.code == 0
    out, _err = capsys.readouterr()
    assert out.startswith("GPF version: ")
    assert not fake.accessed_members
    assert not fake.queried_pages


def test_gp_export_help_describes_version_option(
    capsys: pytest.CaptureFixture,
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli_export(["--help"], None)

    assert exc_info.value.code == 0
    out, _err = capsys.readouterr()
    assert "Prints GPF version and exits." in " ".join(out.split())


def test_gp_export_reads_sys_argv_when_argv_is_none(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.setattr(sys, "argv", ["agp_exporter", "--version"])

    with pytest.raises(SystemExit) as exc_info:
        cli_export(None, None)

    assert exc_info.value.code == 0
    out, _err = capsys.readouterr()
    assert out.startswith("GPF version: ")


@pytest.mark.parametrize(
    "argv, expected_gpf",
    [
        (["--gpf", "/some/gpf.yaml"], "/some/gpf.yaml"),
        (["-G", "/some/gpf.yaml"], "/some/gpf.yaml"),
        ([], None),
    ],
)
def test_gp_export_builds_instance_from_gpf_argument(
    argv: list[str],
    expected_gpf: str | None,
    mocker: MockerFixture,
    capsys: pytest.CaptureFixture,
) -> None:
    fake = FakeGPInstance({"x": 1}, [[{"a": 1}]])
    build = mocker.patch(
        "gpf.gene_profile.exporter.GPFInstance.build",
        return_value=fake,
    )

    cli_export(argv, None)

    build.assert_called_once_with(expected_gpf)
    out, _err = capsys.readouterr()
    assert out == "a\n1\n"


@pytest.mark.parametrize("gp_configuration", [None, {}])
def test_gp_export_without_gp_configuration_logs_error_and_exits_one(
    gp_configuration: dict | None,
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = FakeGPInstance(gp_configuration, [[{"a": 1}]])
    outfile = tmp_path / "gp_export.tsv"

    with caplog.at_level(logging.ERROR, logger="gp_exporter"), \
            pytest.raises(SystemExit) as exc_info:
        cli_export(["-o", str(outfile)], fake)  # type: ignore[arg-type]

    assert exc_info.value.code == 1
    assert (
        "gp_exporter",
        logging.ERROR,
        "missing GP configuration; no GP to export",
    ) in caplog.record_tuples
    assert not outfile.exists()
    assert not fake.queried_pages


def test_gp_export_empty_db_logs_error_and_creates_no_file(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = FakeGPInstance({"x": 1}, [])
    outfile = tmp_path / "gp_export.tsv"

    with caplog.at_level(logging.ERROR, logger="gp_exporter"), \
            pytest.raises(SystemExit) as exc_info:
        cli_export(["-o", str(outfile)], fake)  # type: ignore[arg-type]

    assert exc_info.value.code == 1
    assert (
        "gp_exporter",
        logging.ERROR,
        "the gene profile DB is empty; no GP to export",
    ) in caplog.record_tuples
    assert not outfile.exists()


def test_gp_export_empty_db_keeps_content_of_existing_file(
    tmp_path: pathlib.Path,
) -> None:
    fake = FakeGPInstance({"x": 1}, [])
    outfile = tmp_path / "gp_export.tsv"
    outfile.write_text("previous export\n")

    with pytest.raises(SystemExit) as exc_info:
        cli_export(["-o", str(outfile)], fake)  # type: ignore[arg-type]

    assert exc_info.value.code == 1
    assert outfile.read_text() == "previous export\n"


def test_gp_export_empty_db_writes_nothing_to_stdout(
    empty_gp: GPFInstance,
    capsys: pytest.CaptureFixture,
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli_export([], empty_gp)

    assert exc_info.value.code == 1
    out, _err = capsys.readouterr()
    assert out == ""


@pytest.mark.parametrize("output_option", ["-o", "--output"])
def test_gp_export_writes_header_and_rows_of_all_pages(
    output_option: str,
    tmp_path: pathlib.Path,
) -> None:
    fake = FakeGPInstance(
        {"x": 1},
        [[{"a": 1, "b": None}], [{"a": 2, "b": "x"}]],
    )
    outfile = tmp_path / "gp_export.tsv"

    cli_export([output_option, str(outfile)], fake)  # type: ignore[arg-type]

    assert outfile.read_text() == "a\tb\n1\t\n2\tx\n"
    assert fake.queried_pages == [1, 2, 3]


def test_gp_export_writes_to_stdout_without_output(
    capsys: pytest.CaptureFixture,
) -> None:
    fake = FakeGPInstance(
        {"x": 1},
        [[{"a": 1, "b": None}], [{"a": 2, "b": "x"}]],
    )

    cli_export([], fake)  # type: ignore[arg-type]

    out, _err = capsys.readouterr()
    assert out == "a\tb\n1\t\n2\tx\n"
    assert fake.queried_pages == [1, 2, 3]


@pytest.mark.parametrize("value, cell", [(0, "0"), (0.0, "0.0")])
def test_gp_export_keeps_zero_value(
    value: float,
    cell: str,
    capsys: pytest.CaptureFixture,
) -> None:
    fake = FakeGPInstance({"x": 1}, [[{"a": value, "b": "x"}]])

    cli_export([], fake)  # type: ignore[arg-type]

    out, _err = capsys.readouterr()
    assert out == f"a\tb\n{cell}\tx\n"
