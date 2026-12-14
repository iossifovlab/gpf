# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import pathlib
import textwrap
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import pytest_mock

from gpf.parquet.partition_descriptor import PartitionDescriptor
from gpf.parquet.schema2 import merge_parquet

OUTPUT = "merged_region_bin_foo_0.parquet"
PARTITION = [("region_bin", "foo_0")]


@pytest.fixture
def part_desc() -> PartitionDescriptor:
    content = textwrap.dedent("""
        region_bin:
            chromosomes: foo
            region_length: 8
    """)
    return PartitionDescriptor.parse_string(content, "yaml")


@pytest.fixture
def spy(mocker: pytest_mock.MockerFixture) -> pytest_mock.MockType:
    return mocker.spy(merge_parquet, "merge_parquets")


def write_parquet(path: pathlib.Path, values: list[int]) -> None:
    pq.write_table(pa.table({"v": values}), str(path))


def read_values(path: pathlib.Path) -> list[int | None]:
    return pq.read_table(str(path)).column("v").to_pylist()


def merge(
    part_desc: PartitionDescriptor,
    variants_dir: pathlib.Path | str,
    *,
    partition: list[tuple[str, str]] | None = None,
    **kwargs: Any,
) -> None:
    with pytest.deprecated_call():
        merge_parquet.merge_variants_parquets(
            part_desc, str(variants_dir),
            PARTITION if partition is None else partition,
            **kwargs,
        )


def input_names(spy: pytest_mock.MockType) -> list[str]:
    return [pathlib.Path(fn).name for fn in spy.call_args.args[0]]


def test_merges_all_files_sorted_by_path(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
    mocker: pytest_mock.MockerFixture,
) -> None:
    write_parquet(tmp_path / "a.parquet", [1])
    write_parquet(tmp_path / "b.parquet", [2])
    # fs_utils.glob returns sorted paths, so reverse them: the test then
    # fails when merge_variants_parquets does not sort the paths itself.
    glob = merge_parquet.fs_utils.glob
    mocker.patch.object(
        merge_parquet.fs_utils, "glob",
        side_effect=lambda pattern: sorted(glob(pattern), reverse=True),
    )

    merge(part_desc, tmp_path)

    assert input_names(spy) == ["a.parquet", "b.parquet"]
    assert spy.call_args.args[1] == str(tmp_path / OUTPUT)
    assert read_values(tmp_path / OUTPUT) == [1, 2]
    assert not (tmp_path / "a.parquet").exists()
    assert not (tmp_path / "b.parquet").exists()


def test_each_call_emits_a_deprecation_warning_naming_replacement(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
) -> None:
    with pytest.deprecated_call(
        match=(r"Use gpf\.parquet\.schema2\.merge_parquet"
               r"\.merge_parquet_directory"),
    ):
        merge_parquet.merge_variants_parquets(
            part_desc, str(tmp_path), PARTITION)


@pytest.mark.parametrize("variants_type, merged, kept", [
    ("summary",
     ["summary_a.parquet", "summary_b.parquet"], ["family_a.parquet"]),
    ("family", ["family_a.parquet"], ["summary_a.parquet",
                                      "summary_b.parquet"]),
])
def test_variants_type_filters_by_file_name_prefix(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
    variants_type: str,
    merged: list[str],
    kept: list[str],
) -> None:
    write_parquet(tmp_path / "summary_a.parquet", [1])
    write_parquet(tmp_path / "summary_b.parquet", [2])
    write_parquet(tmp_path / "family_a.parquet", [3])

    merge(part_desc, tmp_path, variants_type=variants_type)

    assert input_names(spy) == merged
    for name in kept:
        assert (tmp_path / name).exists()
    for name in merged:
        assert not (tmp_path / name).exists()


def test_empty_directory_is_not_an_error(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
) -> None:
    merge(part_desc, tmp_path)

    assert spy.call_count == 0
    assert not (tmp_path / OUTPUT).exists()


def test_missing_directory_is_not_an_error(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
) -> None:
    missing = tmp_path / "missing"

    merge(part_desc, missing)

    assert spy.call_count == 0
    assert not missing.exists()


def test_glob_does_not_recurse_into_subdirectories(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
) -> None:
    (tmp_path / "sub").mkdir()
    write_parquet(tmp_path / "sub" / "c.parquet", [9])
    write_parquet(tmp_path / "a.parquet", [1])

    merge(part_desc, tmp_path)

    assert input_names(spy) == ["a.parquet"]
    assert (tmp_path / "sub" / "c.parquet").exists()
    assert read_values(tmp_path / OUTPUT) == [1]


@pytest.mark.parametrize("other", ["a.parquet", "z.parquet"])
def test_leftover_output_is_dropped_from_the_inputs(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
    other: str,
) -> None:
    write_parquet(tmp_path / OUTPUT, [7])
    write_parquet(tmp_path / other, [1])

    merge(part_desc, tmp_path)

    assert input_names(spy) == [other]
    assert read_values(tmp_path / OUTPUT) == [1]


def test_file_url_merge_preserves_output_with_only_current_parts(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
) -> None:
    output = tmp_path / OUTPUT
    write_parquet(output, [7])
    write_parquet(tmp_path / "a.parquet", [1])
    write_parquet(tmp_path / "b.parquet", [2])

    merge(part_desc, tmp_path.as_uri())

    assert output.exists()
    assert read_values(output) == [1, 2]
    assert not (tmp_path / "a.parquet").exists()
    assert not (tmp_path / "b.parquet").exists()


def test_leftover_output_alone_gives_no_merge(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
) -> None:
    write_parquet(tmp_path / OUTPUT, [7])

    merge(part_desc, tmp_path)

    assert spy.call_count == 0
    assert read_values(tmp_path / OUTPUT) == [7]


def test_variants_type_glob_does_not_match_the_leftover_output(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
) -> None:
    write_parquet(tmp_path / OUTPUT, [7])
    write_parquet(tmp_path / "summary_a.parquet", [1])

    merge(part_desc, tmp_path, variants_type="summary")

    assert input_names(spy) == ["summary_a.parquet"]
    assert read_values(tmp_path / OUTPUT) == [1]


@pytest.mark.parametrize("variants_type, look_alike", [
    ("summary", f"summary_{OUTPUT}"),
    (None, f"x{OUTPUT}"),
])
def test_file_with_output_name_as_suffix_is_an_input(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
    variants_type: str | None,
    look_alike: str,
) -> None:
    write_parquet(tmp_path / look_alike, [5])

    merge(part_desc, tmp_path, variants_type=variants_type)

    assert input_names(spy) == [look_alike]
    assert read_values(tmp_path / OUTPUT) == [5]
    assert not (tmp_path / look_alike).exists()


def test_empty_partition_gives_merged_parquet(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
) -> None:
    write_parquet(tmp_path / "a.parquet", [1])

    merge(part_desc, tmp_path, partition=[])

    assert spy.call_args.args[1] == str(tmp_path / "merged.parquet")
    assert read_values(tmp_path / "merged.parquet") == [1]


@pytest.mark.parametrize("kwargs, expected", [
    ({}, 50_000),
    ({"row_group_size": 3}, 3),
])
def test_row_group_size_reaches_merge_parquets(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
    kwargs: dict[str, Any],
    expected: int,
) -> None:
    write_parquet(tmp_path / "a.parquet", [1])

    merge(part_desc, tmp_path, **kwargs)

    assert spy.call_args.kwargs == {"row_group_size": expected}


def test_broken_input_raises_and_keeps_the_inputs(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
) -> None:
    write_parquet(tmp_path / "a.parquet", [1])
    (tmp_path / "b.parquet").write_text("not a parquet file")

    with pytest.raises(OSError, match="invalid input parquet file"):
        merge(part_desc, tmp_path)

    assert (tmp_path / "a.parquet").exists()
    assert (tmp_path / "b.parquet").exists()
    assert not (tmp_path / OUTPUT).exists()


def test_relative_variants_dir_drops_the_leftover_output(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    spy: pytest_mock.MockType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "variants").mkdir()
    write_parquet(tmp_path / "variants" / OUTPUT, [7])
    write_parquet(tmp_path / "variants" / "a.parquet", [1])
    monkeypatch.chdir(tmp_path)

    merge(part_desc, "variants")

    assert input_names(spy) == ["a.parquet"]
    assert read_values(tmp_path / "variants" / OUTPUT) == [1]


def test_logs_merge_at_info_only_when_merging(
    tmp_path: pathlib.Path,
    part_desc: PartitionDescriptor,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=merge_parquet.__name__)
    merge(part_desc, tmp_path)
    assert not [
        r for r in caplog.records if r.getMessage().startswith("Merging")]

    write_parquet(tmp_path / "a.parquet", [1])
    write_parquet(tmp_path / "b.parquet", [2])
    merge(part_desc, tmp_path)

    assert [
        (r.levelno, r.getMessage()) for r in caplog.records
        if r.getMessage().startswith("Merging")
    ] == [(logging.INFO, f"Merging 2 files in {tmp_path}")]
