# pylint: disable=redefined-outer-name,C0114,C0116,protected-access
import datetime
import json
import logging
import os
import pathlib
from concurrent.futures import ThreadPoolExecutor

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from gpf.tools import verify_parquet
from gpf.tools.verify_parquet import FileResult, main, verify_parquet_file


@pytest.fixture
def valid_parquet(tmp_path: pathlib.Path) -> pathlib.Path:
    table = pa.table({"x": [1, 2, 3], "y": ["a", "b", "c"]})
    path = tmp_path / "valid.parquet"
    pq.write_table(table, path)
    return path


@pytest.fixture
def multi_rowgroup_parquet(tmp_path: pathlib.Path) -> pathlib.Path:
    table = pa.table({
        "x": list(range(1000)),
        "y": ["payload" * 20] * 1000,
    })
    path = tmp_path / "multi.parquet"
    pq.write_table(table, path, row_group_size=100, compression="snappy")
    return path


def test_verify_parquet_file_valid_returns_ok(
    valid_parquet: pathlib.Path,
) -> None:
    result = verify_parquet_file(str(valid_parquet))

    assert isinstance(result, FileResult)
    assert result.ok is True
    assert result.path == str(valid_parquet)
    assert result.error_class is None
    assert result.message is None
    assert result.row_group is None


def test_verify_parquet_file_zero_byte_returns_failure(
    tmp_path: pathlib.Path,
) -> None:
    empty = tmp_path / "empty.parquet"
    empty.touch()

    result = verify_parquet_file(str(empty))

    assert result.ok is False
    assert result.path == str(empty)
    assert result.error_class is not None
    assert result.message
    assert result.row_group is None


def test_verify_parquet_file_truncated_returns_failure(
    valid_parquet: pathlib.Path,
) -> None:
    # Simulate a writer that died mid-flush: keep first 100 bytes only.
    full = valid_parquet.read_bytes()
    assert len(full) > 100
    valid_parquet.write_bytes(full[:100])

    result = verify_parquet_file(str(valid_parquet))

    assert result.ok is False
    assert result.error_class is not None
    assert result.message
    assert result.row_group is None


def test_verify_parquet_file_text_content_returns_failure(
    tmp_path: pathlib.Path,
) -> None:
    fake = tmp_path / "fake.parquet"
    fake.write_text("this is plainly not a parquet file\n")

    result = verify_parquet_file(str(fake))

    assert result.ok is False
    assert result.error_class is not None
    assert result.message
    assert result.row_group is None


def test_verify_parquet_file_deep_catches_data_page_corruption(
    multi_rowgroup_parquet: pathlib.Path,
) -> None:
    raw = bytearray(multi_rowgroup_parquet.read_bytes())
    # Flip bytes well inside the data region; footer at file tail stays intact.
    offset = len(raw) // 4
    for i in range(offset, offset + 32):
        raw[i] ^= 0xFF
    multi_rowgroup_parquet.write_bytes(bytes(raw))

    shallow = verify_parquet_file(str(multi_rowgroup_parquet), deep=False)
    assert shallow.ok is True, (
        "shallow check should pass: footer intact, data page corrupt"
    )

    deep = verify_parquet_file(str(multi_rowgroup_parquet), deep=True)
    assert deep.ok is False
    assert deep.error_class is not None
    assert deep.message
    assert deep.row_group is not None
    assert deep.row_group >= 0


def test_cli_single_valid_file_exits_zero(
    valid_parquet: pathlib.Path,
) -> None:
    assert main([str(valid_parquet)]) == 0


def test_cli_nonexistent_path_exits_two(tmp_path: pathlib.Path) -> None:
    ghost = tmp_path / "does-not-exist.parquet"
    assert main([str(ghost)]) == 2


def test_cli_directory_recursion_finds_nested_files(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    table = pa.table({"x": [1, 2, 3]})
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b").mkdir()
    pq.write_table(table, tmp_path / "a" / "x.parquet")
    pq.write_table(table, tmp_path / "a" / "b" / "y.parquet")
    # Distractors that must not be checked.
    (tmp_path / "a" / "README.md").write_text("ignore me\n")
    (tmp_path / "a" / "notes.txt").write_text("ignore me too\n")

    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(tmp_path)])

    assert rc == 0
    summary = [r for r in caplog.records if "Checked" in r.message]
    assert summary
    assert "Checked 2 files" in summary[-1].message


def test_cli_skips_dotfiles_and_dotdirs(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    table = pa.table({"x": [1]})
    pq.write_table(table, tmp_path / "real.parquet")
    # Dotfiles and dot-directories are stray artefacts from interrupted
    # writes / OS metadata. They must not fail the run.
    (tmp_path / ".tmp.parquet").write_bytes(b"garbage")
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "stale.parquet").write_bytes(b"garbage")

    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(tmp_path)])

    assert rc == 0
    summary = [r for r in caplog.records if "Checked" in r.message]
    assert summary
    assert "Checked 1 files" in summary[-1].message


def test_cli_json_report_shape(
    valid_parquet: pathlib.Path, tmp_path: pathlib.Path,
) -> None:
    bad = tmp_path / "bad.parquet"
    bad.write_bytes(b"")
    report = tmp_path / "report.json"

    rc = main([
        str(valid_parquet), str(bad),
        "--json", str(report),
    ])
    assert rc == 1

    doc = json.loads(report.read_text())
    assert doc["tool"] == "verify_parquet"
    assert doc["deep"] is False
    assert doc["checked"] == 2
    assert doc["failures"] == 1
    assert {entry["path"] for entry in doc["files"]} == {
        str(valid_parquet), str(bad),
    }
    by_path = {entry["path"]: entry for entry in doc["files"]}
    assert by_path[str(valid_parquet)]["ok"] is True
    assert by_path[str(bad)]["ok"] is False
    assert by_path[str(bad)]["error_class"]
    assert by_path[str(bad)]["message"]


def test_cli_jobs_flag_runs_to_completion(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    table = pa.table({"x": [1, 2, 3]})
    for i in range(5):
        pq.write_table(table, tmp_path / f"f{i}.parquet")
    # Sprinkle in a broken file so we exercise both paths concurrently.
    (tmp_path / "broken.parquet").write_bytes(b"")

    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(tmp_path), "-j", "2"])

    assert rc == 1
    summary = [r for r in caplog.records if "Checked" in r.message]
    assert summary
    assert "Checked 6 files, 1 failures" in summary[-1].message


def test_cli_empty_directory_exits_two(tmp_path: pathlib.Path) -> None:
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    assert main([str(empty_dir)]) == 2


def test_cli_mixed_good_and_bad_exits_one(
    valid_parquet: pathlib.Path, tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    bad = tmp_path / "bad.parquet"
    bad.write_bytes(b"")

    with caplog.at_level(logging.ERROR, logger="verify_parquet"):
        rc = main([str(valid_parquet), str(bad)])

    assert rc == 1
    assert any(
        f"FAIL {bad}" in rec.message
        for rec in caplog.records
        if rec.levelno >= logging.ERROR
    )


# Tests that pin each branch of ``main`` (gpf#1475).


class _PoolSpy:
    """Record each ``ThreadPoolExecutor`` that ``main`` makes."""

    def __init__(self) -> None:
        self.max_workers: list[int | None] = []

    def __call__(
        self, max_workers: int | None = None,
    ) -> ThreadPoolExecutor:
        self.max_workers.append(max_workers)
        return ThreadPoolExecutor(max_workers=max_workers)


@pytest.fixture
def pool_spy(monkeypatch: pytest.MonkeyPatch) -> _PoolSpy:
    spy = _PoolSpy()
    monkeypatch.setattr(verify_parquet, "ThreadPoolExecutor", spy)
    return spy


@pytest.fixture
def bad_parquet(tmp_path: pathlib.Path) -> pathlib.Path:
    path = tmp_path / "bad.parquet"
    path.write_bytes(b"")
    return path


@pytest.fixture
def corrupt_multi_parquet(
    multi_rowgroup_parquet: pathlib.Path,
) -> pathlib.Path:
    raw = bytearray(multi_rowgroup_parquet.read_bytes())
    offset = len(raw) // 4
    for i in range(offset, offset + 32):
        raw[i] ^= 0xFF
    multi_rowgroup_parquet.write_bytes(bytes(raw))
    return multi_rowgroup_parquet


def _messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        rec.getMessage() for rec in caplog.records
        if rec.name == "verify_parquet"
    ]


@pytest.mark.parametrize(("jobs", "pools"), [
    ("1", []), ("0", []), ("-3", []), ("2", [2]),
])
def test_cli_jobs_checks_in_order_in_a_pool_only_above_one(
    jobs: str,
    pools: list[int],
    valid_parquet: pathlib.Path,
    bad_parquet: pathlib.Path,
    pool_spy: _PoolSpy,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(valid_parquet), str(bad_parquet), "-j", jobs])

    assert rc == 1
    assert pool_spy.max_workers == pools
    assert _messages(caplog) == [
        f"OK {valid_parquet}",
        (
            f"FAIL {bad_parquet}: ArrowInvalid: "
            "Parquet file size is 0 bytes"
        ),
        "Checked 2 files, 1 failures",
    ]


def test_cli_default_jobs_uses_a_pool_of_capped_cpu_count(
    valid_parquet: pathlib.Path,
    pool_spy: _PoolSpy,
) -> None:
    expected = min(
        os.cpu_count() or 1, verify_parquet.DEFAULT_JOBS_CAP,
    )
    if expected <= 1:
        pytest.skip("the default runs no pool on a host with one CPU")

    rc = main([str(valid_parquet)])

    assert rc == 0
    assert pool_spy.max_workers == [expected]


def test_cli_deep_failure_appends_row_group_to_message_as_is(
    corrupt_multi_parquet: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    expected = verify_parquet_file(str(corrupt_multi_parquet), deep=True)
    assert expected.row_group is not None

    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(corrupt_multi_parquet), "--deep", "-j", "1"])

    assert rc == 1
    assert _messages(caplog) == [
        (
            f"FAIL {corrupt_multi_parquet}: {expected.error_class}: "
            f"{expected.message} (row group {expected.row_group})"
        ),
        "Checked 1 files, 1 failures",
    ]
    error = [
        rec for rec in caplog.records if rec.levelno == logging.ERROR
    ]
    assert len(error) == 1


def test_cli_shallow_check_passes_data_page_corruption(
    corrupt_multi_parquet: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(corrupt_multi_parquet), "-j", "1"])

    assert rc == 0
    assert _messages(caplog) == [
        f"OK {corrupt_multi_parquet}",
        "Checked 1 files, 0 failures",
    ]


def test_cli_missing_path_before_existing_one_exits_two(
    valid_parquet: pathlib.Path, tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    nope = tmp_path / "nope"

    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(nope), str(valid_parquet)])

    assert rc == 2
    assert _messages(caplog) == [f"path does not exist: {nope}"]


def test_cli_missing_paths_log_only_the_first(
    valid_parquet: pathlib.Path, tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    nope1 = tmp_path / "nope1"
    nope2 = tmp_path / "nope2"

    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(valid_parquet), str(nope1), str(nope2)])

    assert rc == 2
    assert _messages(caplog) == [f"path does not exist: {nope1}"]


def test_cli_named_file_is_checked_whatever_its_suffix(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    notes = tmp_path / "notes.txt"
    notes.write_text("notes")

    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(notes), "-j", "1"])

    assert rc == 1
    assert _messages(caplog) == [
        (
            f"FAIL {notes}: ArrowInvalid: Parquet file size is 5 bytes, "
            "smaller than the minimum file footer (8 bytes)"
        ),
        "Checked 1 files, 1 failures",
    ]


def test_cli_path_named_twice_is_checked_twice(
    valid_parquet: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(valid_parquet), str(valid_parquet), "-j", "1"])

    assert rc == 0
    assert _messages(caplog) == [
        f"OK {valid_parquet}",
        f"OK {valid_parquet}",
        "Checked 2 files, 0 failures",
    ]


def test_cli_empty_directories_are_all_named(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    dir1 = tmp_path / "dir1"
    dir2 = tmp_path / "dir2"
    dir1.mkdir()
    dir2.mkdir()

    with caplog.at_level(logging.INFO, logger="verify_parquet"):
        rc = main([str(dir1), str(dir2)])

    assert rc == 2
    assert _messages(caplog) == [
        f"no parquet files found under: {dir1}, {dir2}",
    ]


def test_cli_deep_json_report_keeps_row_group_of_failing_file_only(
    corrupt_multi_parquet: pathlib.Path,
    bad_parquet: pathlib.Path,
    tmp_path: pathlib.Path,
) -> None:
    expected = verify_parquet_file(str(corrupt_multi_parquet), deep=True)
    report = tmp_path / "r.json"

    rc = main([
        str(corrupt_multi_parquet), str(bad_parquet),
        "--deep", "-j", "1", "--json", str(report),
    ])

    assert rc == 1
    doc = json.loads(report.read_text())
    assert doc["deep"] is True
    assert doc["checked"] == 2
    assert doc["failures"] == 2
    by_path = {entry["path"]: entry for entry in doc["files"]}
    assert by_path[str(corrupt_multi_parquet)]["row_group"] == (
        expected.row_group
    )
    assert "row_group" not in by_path[str(bad_parquet)]


def test_cli_json_report_times_the_checks(
    valid_parquet: pathlib.Path, tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    check_times: list[datetime.datetime] = []

    def _check(path: str, *, deep: bool = False) -> FileResult:
        assert deep is False
        check_times.append(datetime.datetime.now(datetime.UTC))
        return FileResult(path=path, ok=True)

    monkeypatch.setattr(verify_parquet, "verify_parquet_file", _check)
    report = tmp_path / "r.json"

    before = datetime.datetime.now(datetime.UTC)
    rc = main([str(valid_parquet), "-j", "1", "--json", str(report)])
    after = datetime.datetime.now(datetime.UTC)

    assert rc == 0
    doc = json.loads(report.read_text())
    started = datetime.datetime.fromisoformat(doc["started"])
    finished = datetime.datetime.fromisoformat(doc["finished"])
    assert len(check_times) == 1
    assert before <= started <= check_times[0] <= finished <= after


def test_cli_json_into_missing_directory_raises_after_logs(
    valid_parquet: pathlib.Path, tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    report = tmp_path / "missing" / "r.json"

    with caplog.at_level(logging.INFO, logger="verify_parquet"), \
            pytest.raises(FileNotFoundError):
        main([str(valid_parquet), "-j", "1", "--json", str(report)])

    assert _messages(caplog) == [
        f"OK {valid_parquet}",
        "Checked 1 files, 0 failures",
    ]


def test_cli_no_paths_exits_through_argparse() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main([])

    assert excinfo.value.code == 2
