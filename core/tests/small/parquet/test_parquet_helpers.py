# pylint: disable=W0621,C0114,C0116,W0212,W0613
import os
import pathlib

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fsspec.implementations.memory import MemoryFileSystem
from pyarrow.fs import PyFileSystem

from gpf.parquet.helpers import merge_parquets, url_to_pyarrow_fs


def test_merge_parquets_memory_inputs_in_order(
    tmp_path: pathlib.Path,
) -> None:
    fs = MemoryFileSystem()
    in_files = [f"memory://{tmp_path}/p{i}.parquet" for i in range(2)]
    for i, in_file in enumerate(in_files):
        with fs.open(in_file, "wb") as stream:
            pq.write_table(pa.table({"a": [i]}), stream)
    out_file = str(tmp_path / "merged.parquet")

    merge_parquets(in_files, out_file)

    assert pq.read_table(out_file).to_pydict() == {"a": [0, 1]}
    assert all(not fs.exists(in_file) for in_file in in_files)


def test_url_to_pyarrow_fs() -> None:
    filename = "path/to/some/file.txt"
    fs, path = url_to_pyarrow_fs(filename)
    assert fs is None
    assert path == filename


def test_url_to_pyarrow_fs_s3_url() -> None:
    filename = "s3://bucket/file.txt"
    fs, path = url_to_pyarrow_fs(filename)
    assert isinstance(fs, PyFileSystem)
    assert path == "bucket/file.txt"


@pytest.mark.parametrize("row_group_size, expected", [
    (50_000, 1),
    (2, 3),
    (3, 2),
    (4, 2),
    (5, 1),
])
def test_merge_parquets(
    tmp_path: pathlib.Path,
    row_group_size: int, expected: int,
) -> None:
    full_data = pd.DataFrame({
        "n_legs": [2, 2, 4, 4, 5, 100],
        "animal": [
            "Flamingo", "Parrot", "Dog", "Horse", "Brittle stars", "Centipede",
        ],
    })

    in_files = []
    table = None
    for i in range(0, len(full_data), 2):
        table = pa.table(full_data.iloc[i:i + 2])
        in_files.append(str(tmp_path / f"p{i}.parquet"))
        writer = pq.ParquetWriter(
            in_files[-1],
            table.schema,
        )
        writer.write_table(table)
        writer.close()

    assert table is not None

    out_file = str(tmp_path / "merged.parquet")
    merge_parquets(in_files, out_file, row_group_size=row_group_size)

    merged = pq.ParquetFile(out_file)
    assert merged.schema_arrow == table.schema
    data = merged.read().to_pandas()
    assert (data == full_data).all().all()

    # assert input files get deleted
    for in_file in in_files:
        assert not os.path.exists(in_file)

    assert merged.num_row_groups == expected


def test_merge_parquets_single_file(tmp_path: pathlib.Path) -> None:
    table = pa.table({
        "n_legs": [2, 2, 4, 4, 5, 100],
        "animal": [
            "Flamingo", "Parrot", "Dog", "Horse", "Brittle stars", "Centipede",
        ],
    })
    in_file = str(tmp_path / "in.parquet")
    writer = pq.ParquetWriter(
        in_file, table.schema,
    )
    writer.write_table(table)
    writer.close()

    out_file = str(tmp_path / "out.parquet")
    merge_parquets([in_file], out_file)

    merged = pq.ParquetFile(out_file)
    assert merged.schema_arrow == table.schema
    data = merged.read().to_pandas()
    assert (data == table.to_pandas()).all().all()


def test_merge_parquets_no_files() -> None:
    with pytest.raises(OSError, match="no input files provided for merging"):
        merge_parquets([], "out.parquet")
    assert not os.path.exists("out.parquet")


def test_merge_parquets_broken_input_file(tmp_path: pathlib.Path) -> None:
    table = pa.table({
        "n_legs": [2, 2, 4, 4, 5, 100],
        "animal": [
            "Flamingo", "Parrot", "Dog", "Horse", "Brittle stars", "Centipede",
        ],
    })
    writer = pq.ParquetWriter(
        str(tmp_path / "p1.parquet"),
        table.schema,
    )
    writer.write_table(table)
    writer.close()

    with open(str(tmp_path / "p2.parquet"), "wt") as file:
        file.write("This is not a parquet file.")

    in_files = [str(tmp_path / "p1.parquet"), str(tmp_path / "p2.parquet")]
    out_file = str(tmp_path / "merged.parquet")
    with pytest.raises(pa.ArrowInvalid):
        merge_parquets(in_files, out_file)

    # assert no partial output file is left behind in case of error
    assert not os.path.exists(out_file)


def test_merge_parquets_missing_input_file(tmp_path: pathlib.Path) -> None:
    table = pa.table({
        "n_legs": [2, 2, 4, 4, 5, 100],
        "animal": [
            "Flamingo", "Parrot", "Dog", "Horse", "Brittle stars", "Centipede",
        ],
    })
    writer = pq.ParquetWriter(
        str(tmp_path / "p1.parquet"), table.schema, version="1.0")
    writer.write_table(table)
    writer.close()

    in_files = [
        str(tmp_path / "p1.parquet"),
        str(tmp_path / "p2.parquet"),
        str(tmp_path / "p3.parquet")]
    out_file = str(tmp_path / "merged.parquet")
    merge_parquets(in_files, out_file)

    # assert no partial output file is left behind in case of error
    assert os.path.exists(out_file)
