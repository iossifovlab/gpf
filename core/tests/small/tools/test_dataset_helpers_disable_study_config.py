# pylint: disable=C0114,C0115,C0116
# The tests call the method against its signature on purpose.
# pylint: disable=assignment-from-none,too-many-function-args
import logging
import pathlib
import re
from typing import Any, cast

import pytest
from box import Box

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.tools.dataset_helpers import DatasetHelpers

LOGGER_NAME = "gpf.tools.dataset_helpers"


class StubGPFInstance:
    """Answer `get_genotype_data_config` from a fixed map of dataset ids."""

    def __init__(self, conf_dirs: dict[str, pathlib.Path]) -> None:
        self.conf_dirs = conf_dirs
        self.reload_calls = 0

    def get_genotype_data_config(self, dataset_id: str) -> Box | None:
        conf_dir = self.conf_dirs.get(dataset_id)
        if conf_dir is None:
            return None
        return Box({"conf_dir": str(conf_dir)})

    def reload(self) -> None:
        self.reload_calls += 1


def make_study_dir(
    root: pathlib.Path, name: str, conf_name: str | None = None,
) -> pathlib.Path:
    study_dir = root / name
    study_dir.mkdir()
    (study_dir / f"{conf_name or name}.conf").write_text(f'id = "{name}"\n')
    (study_dir / "data.txt").write_text("data\n")
    return study_dir


def make_helpers(conf_dirs: dict[str, pathlib.Path]) -> DatasetHelpers:
    return DatasetHelpers(cast(GPFInstance, StubGPFInstance(conf_dirs)))


def tree(root: pathlib.Path) -> list[str]:
    return sorted(
        str(path.relative_to(root)) for path in root.rglob("*"))


def test_unknown_dataset_warns_reloads_once_and_changes_no_file(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    study_dir = make_study_dir(tmp_path, "s1")
    stub = StubGPFInstance({"s1": study_dir})
    helpers = DatasetHelpers(cast(GPFInstance, stub))

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        result = helpers.disable_study_config(  # type: ignore[func-returns-value]
            "nope")

    assert result is None
    assert stub.reload_calls == 1
    assert tree(tmp_path) == ["s1", "s1/data.txt", "s1/s1.conf"]
    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        (logging.WARNING, "config file for dataset nope not found"),
    ]


def test_dry_run_is_keyword_only(tmp_path: pathlib.Path) -> None:
    study_dir = make_study_dir(tmp_path, "s1")
    helpers = make_helpers({"s1": study_dir})

    positional: tuple[Any, ...] = ("s1", True)

    with pytest.raises(TypeError):
        helpers.disable_study_config(*positional)

    assert tree(tmp_path) == ["s1", "s1/data.txt", "s1/s1.conf"]


@pytest.mark.parametrize(
    "kwargs",
    [{}, {"dry_run": False}, {"dry_run": None}],
    ids=["no-argument", "false", "none"],
)
def test_falsy_dry_run_renames_file_then_directory(
    tmp_path: pathlib.Path,
    kwargs: dict[str, bool | None],
) -> None:
    study_dir = make_study_dir(tmp_path, "s1")
    helpers = make_helpers({"s1": study_dir})

    helpers.disable_study_config("s1", **kwargs)

    assert tree(tmp_path) == [
        "s1_bak",
        "s1_bak/data.txt",
        "s1_bak/s1.conf_bak",
    ]


def test_backup_keeps_the_config_name_not_the_directory_name(
    tmp_path: pathlib.Path,
) -> None:
    study_dir = make_study_dir(tmp_path, "s4", conf_name="other")
    helpers = make_helpers({"s4": study_dir})

    helpers.disable_study_config("s4", dry_run=False)

    assert tree(tmp_path) == [
        "s4_bak",
        "s4_bak/data.txt",
        "s4_bak/other.conf_bak",
    ]


def test_true_dry_run_changes_no_file(tmp_path: pathlib.Path) -> None:
    study_dir = make_study_dir(tmp_path, "s1")
    helpers = make_helpers({"s1": study_dir})

    helpers.disable_study_config("s1", dry_run=True)

    assert tree(tmp_path) == ["s1", "s1/data.txt", "s1/s1.conf"]


@pytest.mark.parametrize("dry_run", [True, False])
def test_logs_the_same_info_message_for_a_dry_and_a_real_run(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
    dry_run: bool,
) -> None:
    study_dir = make_study_dir(tmp_path, "s1")
    helpers = make_helpers({"s1": study_dir})

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        helpers.disable_study_config("s1", dry_run=dry_run)

    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        (logging.INFO,
         f"going to disable study_config {study_dir / 's1.conf'}"),
    ]


def test_empty_existing_backup_directory_is_replaced(
    tmp_path: pathlib.Path,
) -> None:
    study_dir = make_study_dir(tmp_path, "s3")
    (tmp_path / "s3_bak").mkdir()
    helpers = make_helpers({"s3": study_dir})

    helpers.disable_study_config("s3", dry_run=False)

    assert tree(tmp_path) == [
        "s3_bak",
        "s3_bak/data.txt",
        "s3_bak/s3.conf_bak",
    ]


@pytest.mark.parametrize("dry_run", [True, False])
def test_non_empty_existing_backup_directory_raises_and_changes_no_file(
    tmp_path: pathlib.Path,
    dry_run: bool,
) -> None:
    study_dir = make_study_dir(tmp_path, "s2")
    backup_dir = tmp_path / "s2_bak"
    backup_dir.mkdir()
    (backup_dir / "old").write_text("old\n")
    helpers = make_helpers({"s2": study_dir})

    with pytest.raises(FileExistsError, match=re.escape(str(backup_dir))):
        helpers.disable_study_config("s2", dry_run=dry_run)

    assert tree(tmp_path) == [
        "s2",
        "s2/data.txt",
        "s2/s2.conf",
        "s2_bak",
        "s2_bak/old",
    ]


@pytest.mark.parametrize("dry_run", [True, False])
def test_file_at_the_backup_path_raises_and_changes_no_file(
    tmp_path: pathlib.Path,
    dry_run: bool,
) -> None:
    study_dir = make_study_dir(tmp_path, "s2")
    backup_path = tmp_path / "s2_bak"
    backup_path.write_text("old\n")
    helpers = make_helpers({"s2": study_dir})

    with pytest.raises(FileExistsError, match=re.escape(str(backup_path))):
        helpers.disable_study_config("s2", dry_run=dry_run)

    assert tree(tmp_path) == ["s2", "s2/data.txt", "s2/s2.conf", "s2_bak"]
    assert backup_path.read_text() == "old\n"


@pytest.mark.parametrize("link_to", ["empty", "missing"])
def test_symlink_at_the_backup_path_raises_and_changes_no_file(
    tmp_path: pathlib.Path,
    link_to: str,
) -> None:
    study_dir = make_study_dir(tmp_path, "s2")
    (tmp_path / "empty").mkdir()
    backup_path = tmp_path / "s2_bak"
    backup_path.symlink_to(tmp_path / link_to)
    helpers = make_helpers({"s2": study_dir})

    with pytest.raises(FileExistsError, match=re.escape(str(backup_path))):
        helpers.disable_study_config("s2", dry_run=False)

    assert tree(study_dir) == ["data.txt", "s2.conf"]
    assert backup_path.is_symlink()


def test_symlinked_study_with_an_empty_backup_directory_changes_no_file(
    tmp_path: pathlib.Path,
) -> None:
    real_dir = make_study_dir(tmp_path, "real", conf_name="s2")
    link = tmp_path / "s2"
    link.symlink_to(real_dir)
    backup_dir = tmp_path / "s2_bak"
    backup_dir.mkdir()
    helpers = make_helpers({"s2": link})

    with pytest.raises(FileExistsError, match=re.escape(str(backup_dir))):
        helpers.disable_study_config("s2", dry_run=False)

    assert tree(real_dir) == ["data.txt", "s2.conf"]
    assert link.is_symlink()
