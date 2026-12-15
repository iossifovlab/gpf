# pylint: disable=W0621,C0114,C0116,W0212
import logging
import os
import pathlib
import re
from unittest.mock import MagicMock

import pytest
import pytest_mock

from gpf.parquet.schema2 import annotate_schema2_parquet
from gpf.parquet.schema2.annotate_schema2_parquet import (
    _resolve_output_dir,
    _setup_io_layouts,
)
from gpf.parquet.schema2.loader import ParquetLoaderException
from gpf.schema2_storage.schema2_layout import (
    Schema2DatasetLayout,
    create_schema2_dataset_layout,
)

STUDY_DIRS = ("summary", "meta", "family", "pedigree")
WARNING = "Output path '%s' already exists! Some files may be overwritten."


@pytest.fixture
def workdir(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch,
) -> pathlib.Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _make_dirs(root: pathlib.Path, names: tuple[str, ...]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for name in names:
        (root / name).mkdir()


def _layout(
    directory: pathlib.Path, *,
    summary: str | None = "summary",
    family: str | None = "family",
) -> Schema2DatasetLayout:
    return Schema2DatasetLayout(
        str(directory),
        str(directory / "pedigree" / "pedigree.parquet"),
        None if summary is None else str(directory / summary),
        None if family is None else str(directory / family),
        str(directory / "meta" / "meta.parquet"),
    )


def _warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        rec for rec in caplog.records
        if rec.name == "parquet_schema2_annotation"
        and rec.levelno == logging.WARNING
    ]


def _patch_create(
    mocker: pytest_mock.MockerFixture,
    layouts: dict[str, Schema2DatasetLayout],
) -> MagicMock:
    def fake(study_dir: str) -> Schema2DatasetLayout:
        return layouts.get(study_dir, create_schema2_dataset_layout(study_dir))

    return mocker.patch.object(
        annotate_schema2_parquet, "create_schema2_dataset_layout",
        side_effect=fake,
    )


# --- The output path ---------------------------------------------------------


@pytest.mark.parametrize("output_path", ["", None])
def test_missing_output_path_raises_before_any_file_system_call(
    workdir: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
    output_path: str | None,
) -> None:
    getcwd = mocker.spy(annotate_schema2_parquet.os, "getcwd")
    exists = mocker.spy(annotate_schema2_parquet.os.path, "exists")
    create = mocker.spy(annotate_schema2_parquet,
                        "create_schema2_dataset_layout")

    with pytest.raises(ValueError, match=r"^No output path was provided!$"):
        _resolve_output_dir("in", output_path, in_place=False)

    getcwd.assert_not_called()
    exists.assert_not_called()
    create.assert_not_called()
    assert not list(workdir.iterdir())


@pytest.mark.parametrize("output_path", ["", None])
def test_in_place_accepts_a_missing_output_path(
    workdir: pathlib.Path,
    output_path: str | None,
) -> None:
    input_dir = str(workdir / "in")

    assert _resolve_output_dir(input_dir, output_path, in_place=True) == (
        input_dir)


def _model_bind_mount(
    monkeypatch: pytest.MonkeyPatch, source: pathlib.Path, mount: pathlib.Path,
) -> None:
    # Both names are real directories. The mount shares the source inode.
    # Python 3.14 `Path.lstat()` calls `os.lstat`, not `os.stat`, so
    # patch both functions with the same mapping.
    stat = os.stat
    lstat = os.lstat

    def mounted(path):
        return source if path in (mount, str(mount)) else path

    def mounted_stat(path, *args, **kwargs):
        return stat(mounted(path), *args, **kwargs)

    def mounted_lstat(path, *args, **kwargs):
        return lstat(mounted(path), *args, **kwargs)

    monkeypatch.setattr(os, "stat", mounted_stat)
    monkeypatch.setattr(os, "lstat", mounted_lstat)


def test_output_mount_with_same_directory_identity_is_rejected(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    study = tmp_path / "study"
    alias = tmp_path / "mount"
    study.mkdir()
    alias.mkdir()
    _model_bind_mount(monkeypatch, study, alias)

    with pytest.raises(ValueError, match=r"input study.*--in-place"):
        _resolve_output_dir(str(study), str(alias), in_place=False)


@pytest.mark.parametrize("part", ["summary", "family"])
def test_force_rejects_mounted_input_component(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, part: str,
) -> None:
    study = tmp_path / "study"
    output = tmp_path / "out"
    _make_dirs(study, STUDY_DIRS)
    _make_dirs(output, STUDY_DIRS)
    _model_bind_mount(monkeypatch, study / part, output / part)

    with pytest.raises(ValueError, match="input study"):
        _resolve_output_dir(str(study), str(output), in_place=False,
                            force=True)


def test_output_metadata_link_into_input_is_rejected(
    tmp_path: pathlib.Path,
) -> None:
    study = tmp_path / "study"
    output = tmp_path / "out"
    _make_dirs(study, STUDY_DIRS)
    output.mkdir()
    (output / "meta").symlink_to(study / "meta", target_is_directory=True)

    with pytest.raises(ValueError, match="input study"):
        _resolve_output_dir(str(study), str(output), in_place=False)


def test_force_rejects_output_component_containing_input(
    tmp_path: pathlib.Path,
) -> None:
    study = tmp_path / "family"
    _make_dirs(study, STUDY_DIRS)

    with pytest.raises(ValueError, match="input study"):
        _resolve_output_dir(str(study), str(tmp_path), in_place=False,
                            force=True)


# --- An output directory that exists, without force --------------------------


def test_new_output_returns_layouts_without_creating_files(
    workdir: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    input_dir = str(workdir / "in")
    output_dir = _resolve_output_dir(input_dir, "out", in_place=False)

    input_layout, output_layout = _setup_io_layouts(input_dir, output_dir)

    assert input_layout == create_schema2_dataset_layout(input_dir)
    assert output_layout == create_schema2_dataset_layout(str(workdir / "out"))
    assert not list(workdir.iterdir())
    assert _warnings(caplog) == []


def test_existing_output_without_force_warns_and_keeps_files(
    workdir: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _make_dirs(workdir / "out", STUDY_DIRS)

    with caplog.at_level(logging.WARNING):
        _, output_layout = _setup_io_layouts(
            str(workdir / "in"), str(workdir / "out"))

    records = _warnings(caplog)
    assert len(records) == 1
    assert records[0].msg == WARNING
    assert records[0].args == (str(workdir / "out"),)
    assert output_layout == create_schema2_dataset_layout(
        str(workdir / "out"))
    assert sorted(p.name for p in (workdir / "out").iterdir()) == sorted(
        STUDY_DIRS)


def test_empty_output_without_force_warns_and_returns_layouts(
    workdir: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    (workdir / "out").mkdir()

    with caplog.at_level(logging.WARNING):
        input_layout, output_layout = _setup_io_layouts(
            str(workdir / "in"), str(workdir / "out"))

    assert len(_warnings(caplog)) == 1
    assert input_layout == create_schema2_dataset_layout(str(workdir / "in"))
    assert output_layout == create_schema2_dataset_layout(
        str(workdir / "out"))


def test_output_file_without_force_warns_and_returns_layouts(
    workdir: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    (workdir / "out").write_text("data")

    with caplog.at_level(logging.WARNING):
        _, output_layout = _setup_io_layouts(
            str(workdir / "in"), str(workdir / "out"))

    records = _warnings(caplog)
    assert len(records) == 1
    assert records[0].args == (str(workdir / "out"),)
    assert output_layout == create_schema2_dataset_layout(
        str(workdir / "out"))
    assert (workdir / "out").read_text() == "data"


# --- An output directory that exists, with force -----------------------------


def test_existing_output_with_force_removes_the_study_data(
    workdir: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _make_dirs(workdir / "out", STUDY_DIRS)

    with caplog.at_level(logging.WARNING):
        input_layout, output_layout = _setup_io_layouts(
            str(workdir / "in"), str(workdir / "out"), force=True)

    assert not list((workdir / "out").iterdir())
    assert _warnings(caplog) == []
    assert input_layout == create_schema2_dataset_layout(str(workdir / "in"))
    assert output_layout == create_schema2_dataset_layout(
        str(workdir / "out"))


def test_output_file_with_force_raises_not_a_directory(
    workdir: pathlib.Path,
) -> None:
    (workdir / "out").write_text("data")

    with pytest.raises(NotADirectoryError) as excinfo:
        _setup_io_layouts(str(workdir / "in"), str(workdir / "out"), force=True)

    assert pathlib.Path(excinfo.value.filename) == (
        workdir / "out" / "summary")


# --- In place -----------------------------------------------------------------


def test_in_place_ignores_output_path_and_force(
    workdir: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
    caplog: pytest.LogCaptureFixture,
) -> None:
    input_dir = str(workdir / "in")
    other = workdir / "other"
    _make_dirs(other, STUDY_DIRS)
    backup_layout = _layout(workdir / "in", summary="summary_20260101")
    mocker.patch.object(annotate_schema2_parquet, "backup_schema2_study",
                        return_value=backup_layout)

    input_layout, output_layout = _setup_io_layouts(
        input_dir, str(other), in_place=True, force=True)

    assert input_layout == backup_layout
    assert output_layout == create_schema2_dataset_layout(input_dir)
    assert {path.name for path in other.iterdir()} == set(STUDY_DIRS)
    assert _warnings(caplog) == []


def test_in_place_without_a_study_raises_parquet_loader_exception(
    workdir: pathlib.Path,
) -> None:
    (workdir / "in").mkdir()
    input_dir = str(workdir / "in")

    with pytest.raises(
        ParquetLoaderException,
        match=re.escape(f"No pedigree file exists in {workdir / 'in'}!"),
    ):
        _setup_io_layouts(input_dir, input_dir, in_place=True)


@pytest.mark.usefixtures("workdir")
def test_without_in_place_never_calls_backup(
    mocker: pytest_mock.MockerFixture,
) -> None:
    backup = mocker.patch.object(
        annotate_schema2_parquet, "backup_schema2_study")

    _setup_io_layouts("in", "out")

    backup.assert_not_called()


# --- The layout checks --------------------------------------------------------


def test_in_place_backup_layout_without_summary_raises_after_backup(
    workdir: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    backup = mocker.patch.object(
        annotate_schema2_parquet, "backup_schema2_study",
        return_value=_layout(workdir / "in", summary=None),
    )
    input_dir = str(workdir / "in")

    with pytest.raises(
            ValueError, match=r"^Invalid summary dir in input layout!$"):
        _setup_io_layouts(input_dir, input_dir, in_place=True)

    backup.assert_called_once_with(str(workdir / "in"))


def test_input_layout_without_summary_raises(
    workdir: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    _patch_create(mocker, {
        str(workdir / "in"): _layout(workdir / "in", summary=None),
    })

    with pytest.raises(
            ValueError, match=r"^Invalid summary dir in input layout!$"):
        _setup_io_layouts(str(workdir / "in"), str(workdir / "out"))


def test_output_layout_without_summary_raises(
    workdir: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    _patch_create(mocker, {
        str(workdir / "out"): _layout(workdir / "out", summary=None),
    })

    with pytest.raises(
            ValueError, match=r"^Invalid summary dir in output layout!$"):
        _setup_io_layouts(str(workdir / "in"), str(workdir / "out"))


def test_output_layout_without_family_raises(
    workdir: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    _patch_create(mocker, {
        str(workdir / "out"): _layout(workdir / "out", family=None),
    })

    with pytest.raises(
            ValueError, match=r"^Invalid family dir in output layout!$"):
        _setup_io_layouts(str(workdir / "in"), str(workdir / "out"))


def test_input_summary_check_comes_before_output_checks(
    workdir: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    _patch_create(mocker, {
        str(workdir / "in"): _layout(workdir / "in", summary=None),
        str(workdir / "out"): _layout(
            workdir / "out", summary=None, family=None),
    })

    with pytest.raises(
            ValueError, match=r"^Invalid summary dir in input layout!$"):
        _setup_io_layouts(str(workdir / "in"), str(workdir / "out"))


def test_output_summary_check_comes_before_output_family_check(
    workdir: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    _patch_create(mocker, {
        str(workdir / "out"): _layout(
            workdir / "out", summary=None, family=None),
    })

    with pytest.raises(
            ValueError, match=r"^Invalid summary dir in output layout!$"):
        _setup_io_layouts(str(workdir / "in"), str(workdir / "out"))


def test_patched_output_layout_in_existing_dir_without_force_still_checks(
    workdir: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
    caplog: pytest.LogCaptureFixture,
) -> None:
    (workdir / "out").mkdir()
    _patch_create(mocker, {
        str(workdir / "out"): _layout(workdir / "out", family=None),
    })

    with caplog.at_level(logging.WARNING), pytest.raises(
            ValueError, match=r"^Invalid family dir in output layout!$"):
        _setup_io_layouts(str(workdir / "in"), str(workdir / "out"))

    assert len(_warnings(caplog)) == 1
