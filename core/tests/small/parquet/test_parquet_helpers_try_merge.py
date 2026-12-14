# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import os
import pathlib
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import pytest_mock

from gpf.parquet import helpers
from gpf.parquet.helpers import _try_merge_parquets, merge_parquets

LOGGER_NAME = "gpf.parquet.helpers"


def _table(offset: int = 0) -> pa.Table:
    return pa.table({
        "a": pa.array([offset, offset + 1, offset + 2], type=pa.int64()),
        "b": pa.array(
            [f"v{offset}", f"v{offset + 1}", f"v{offset + 2}"],
            type=pa.string()),
    })


def _write(
    path: pathlib.Path,
    table: pa.Table | None = None,
    *,
    schema: pa.Schema | None = None,
    compression: Any = "snappy",
) -> str:
    if schema is None:
        assert table is not None
        schema = table.schema
    writer = pq.ParquetWriter(str(path), schema, compression=compression)
    if table is not None:
        writer.write_table(table)
    writer.close()
    return str(path)


def _column_compressions(path: str) -> dict[str, str]:
    row_group = pq.ParquetFile(path).metadata.row_group(0)
    return {
        row_group.column(i).path_in_schema: row_group.column(i).compression
        for i in range(row_group.num_columns)
    }


def _messages(
    caplog: pytest.LogCaptureFixture, level: int,
) -> list[str]:
    return [
        rec.getMessage() for rec in caplog.records
        if rec.name == LOGGER_NAME and rec.levelno == level
    ]


def test_only_missing_files_give_no_output_and_no_error(
    tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture,
) -> None:
    in_files = [str(tmp_path / "m1.parquet"), str(tmp_path / "m2.parquet")]
    out_file = str(tmp_path / "out.parquet")

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        merge_parquets(in_files, out_file)

    assert not os.path.exists(out_file)
    warnings = _messages(caplog, logging.WARNING)
    assert warnings == [
        f"missing chunk parquet file: {in_files[0]}",
        f"missing chunk parquet file: {in_files[1]}",
        f"missing chunk parquet file: {in_files[0]}",
        f"missing chunk parquet file: {in_files[1]}",
    ]


def test_missing_file_warns_once_without_delete(
    tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture,
) -> None:
    in_file = _write(tmp_path / "in.parquet", _table())
    missing = str(tmp_path / "missing.parquet")
    out_file = str(tmp_path / "out.parquet")

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        merge_parquets(
            [in_file, missing], out_file, delete_in_files=False)

    assert _messages(caplog, logging.WARNING) == [
        f"missing chunk parquet file: {missing}",
    ]
    assert os.path.exists(in_file)
    assert pq.ParquetFile(out_file).metadata.num_rows == 3


def test_zero_row_group_file_gives_empty_output_with_its_schema(
    tmp_path: pathlib.Path,
) -> None:
    schema = _table().schema
    in_file = _write(tmp_path / "empty.parquet", schema=schema)
    out_file = str(tmp_path / "out.parquet")

    merge_parquets([in_file], out_file)

    merged = pq.ParquetFile(out_file)
    assert merged.schema_arrow == schema
    assert merged.metadata.num_row_groups == 0
    assert merged.metadata.num_rows == 0
    assert not os.path.exists(in_file)


@pytest.mark.parametrize("row_group_size", [3, 50_000])
def test_different_schemas_log_offending_file_and_keep_inputs(
    tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture,
    row_group_size: int,
) -> None:
    first = _write(tmp_path / "first.parquet", _table().slice(0, 1))
    second = _write(
        tmp_path / "second.parquet",
        pa.table({"c": [1.0]}))
    third = _write(tmp_path / "third.parquet", _table(3).slice(0, 1))
    out_file = str(tmp_path / "out.parquet")

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), \
            pytest.raises(pa.ArrowInvalid):
        merge_parquets(
            [first, second, third], out_file, row_group_size=row_group_size)

    assert _messages(caplog, logging.ERROR) == [
        f"invalid chunk parquet file: {second}",
    ]
    assert not os.path.exists(out_file)
    assert os.path.exists(first)
    assert os.path.exists(second)
    assert os.path.exists(third)


def test_compression_comes_from_first_file_with_row_group(
    tmp_path: pathlib.Path,
) -> None:
    empty = _write(tmp_path / "empty.parquet", schema=_table().schema)
    first = _write(
        tmp_path / "first.parquet", _table(),
        compression={"a": "zstd", "b": "none"})
    second = _write(
        tmp_path / "second.parquet", _table(3), compression="gzip")
    out_file = str(tmp_path / "out.parquet")

    merge_parquets([empty, first, second], out_file)

    assert _column_compressions(out_file) == {
        "a": "ZSTD", "b": "UNCOMPRESSED"}


def test_later_uncompressed_columns_do_not_override_first_compression(
    tmp_path: pathlib.Path,
) -> None:
    first = _write(
        tmp_path / "first.parquet", _table(), compression="gzip")
    second = _write(
        tmp_path / "second.parquet", _table(3),
        compression={"a": "zstd", "b": "none"})
    out_file = str(tmp_path / "out.parquet")

    merge_parquets([first, second], out_file)

    assert _column_compressions(out_file) == {
        "a": "GZIP", "b": "GZIP"}


def test_no_row_group_gives_snappy_and_default_version(
    tmp_path: pathlib.Path, mocker: pytest_mock.MockerFixture,
) -> None:
    in_file = _write(
        tmp_path / "empty.parquet", schema=_table().schema,
        compression="gzip")
    out_file = str(tmp_path / "out.parquet")
    spy = mocker.spy(helpers.pq, "ParquetWriter")

    merge_parquets([in_file], out_file)

    assert spy.call_count == 1
    assert spy.call_args.kwargs["compression"] == "SNAPPY"
    assert spy.call_args.kwargs["version"] is None


def test_keep_inputs_and_parquet_version(tmp_path: pathlib.Path) -> None:
    in_file = _write(tmp_path / "in.parquet", _table())
    out_file = str(tmp_path / "out.parquet")

    merge_parquets(
        [in_file, in_file], out_file,
        delete_in_files=False, parquet_version="1.0")

    assert os.path.exists(in_file)
    merged = pq.ParquetFile(out_file)
    assert merged.metadata.num_rows == 6
    assert merged.metadata.format_version == "1.0"


def test_same_file_twice_with_delete_warns_on_second_delete(
    tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture,
) -> None:
    in_file = _write(tmp_path / "in.parquet", _table())
    out_file = str(tmp_path / "out.parquet")

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        merge_parquets([in_file, in_file], out_file)

    assert pq.ParquetFile(out_file).metadata.num_rows == 6
    assert not os.path.exists(in_file)
    assert _messages(caplog, logging.WARNING) == [
        f"missing chunk parquet file: {in_file}",
    ]


def test_row_count_for_flush_spans_input_files(
    tmp_path: pathlib.Path,
) -> None:
    in_files = [
        _write(tmp_path / f"p{i}.parquet", _table(3 * i))
        for i in range(3)
    ]
    out_file = str(tmp_path / "out.parquet")

    merge_parquets(in_files, out_file, row_group_size=4)

    metadata = pq.ParquetFile(out_file).metadata
    assert [
        metadata.row_group(i).num_rows
        for i in range(metadata.num_row_groups)
    ] == [6, 3]
    merged = pq.read_table(out_file)
    assert merged.column("a").to_pylist() == list(range(9))


def _broken_inputs(tmp_path: pathlib.Path) -> list[str]:
    good = _write(tmp_path / "good.parquet", _table())
    broken = tmp_path / "broken.parquet"
    broken.write_text("This is not a parquet file.")
    return [good, str(broken)]


def test_invalid_file_in_loop_logs_error_and_leaves_partial_output(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
    mocker: pytest_mock.MockerFixture,
) -> None:
    in_files = _broken_inputs(tmp_path)
    out_file = str(tmp_path / "out.parquet")
    mocker.patch(
        "gpf.parquet.helpers._collect_in_files_compression",
        return_value="SNAPPY")

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), \
            pytest.raises(pa.ArrowInvalid):
        _try_merge_parquets(in_files, out_file, delete_in_files=True)

    assert _messages(caplog, logging.ERROR) == [
        f"invalid chunk parquet file: {in_files[1]}",
    ]
    assert os.path.exists(out_file)
    assert all(os.path.exists(f) for f in in_files)


def test_invalid_file_in_loop_merge_parquets_removes_output(
    tmp_path: pathlib.Path, mocker: pytest_mock.MockerFixture,
) -> None:
    in_files = _broken_inputs(tmp_path)
    out_file = str(tmp_path / "out.parquet")
    mocker.patch(
        "gpf.parquet.helpers._collect_in_files_compression",
        return_value="SNAPPY")

    with pytest.raises(pa.ArrowInvalid):
        merge_parquets(in_files, out_file)

    assert not os.path.exists(out_file)
    assert all(os.path.exists(f) for f in in_files)


def test_corrupt_data_page_raises_oserror_without_log(
    tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture,
) -> None:
    in_file = _write(
        tmp_path / "in.parquet", _table(), compression="none")
    data = bytearray(pathlib.Path(in_file).read_bytes())
    first_page = pq.ParquetFile(in_file).metadata.row_group(0) \
        .column(0).data_page_offset
    for i in range(first_page, first_page + 8):
        data[i] = 0xFF
    pathlib.Path(in_file).write_bytes(bytes(data))
    out_file = str(tmp_path / "out.parquet")

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), \
            pytest.raises(OSError, match="deserialize thrift"):
        merge_parquets([in_file], out_file)

    assert _messages(caplog, logging.ERROR) == []
    assert not os.path.exists(out_file)
    assert os.path.exists(in_file)


def test_zero_byte_file_raises_arrow_invalid(
    tmp_path: pathlib.Path,
) -> None:
    in_file = tmp_path / "zero.parquet"
    in_file.write_bytes(b"")
    out_file = str(tmp_path / "out.parquet")

    with pytest.raises(pa.ArrowInvalid, match="size is 0 bytes"):
        merge_parquets([str(in_file)], out_file)

    assert not os.path.exists(out_file)
    assert in_file.exists()


def test_file_url_paths_work(tmp_path: pathlib.Path) -> None:
    in_files = [
        "file://" + _write(tmp_path / f"p{i}.parquet", _table(3 * i))
        for i in range(2)
    ]
    out_file = "file://" + str(tmp_path / "out.parquet")

    merge_parquets(in_files, out_file)

    merged = pq.read_table(str(tmp_path / "out.parquet"))
    assert merged.column("a").to_pylist() == list(range(6))
    assert not os.path.exists(tmp_path / "p0.parquet")
    assert not os.path.exists(tmp_path / "p1.parquet")
