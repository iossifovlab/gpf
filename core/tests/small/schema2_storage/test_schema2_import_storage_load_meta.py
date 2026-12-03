# pylint: disable=W0621,C0114,C0116
import math
import pathlib
import types
from typing import cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from gpf.import_tools.import_tools import ImportProject
from gpf.parquet.parquet_writer import append_meta_to_parquet
from gpf.schema2_storage.schema2_import_storage import Schema2ImportStorage


def _project(parquet_dir: str | None) -> ImportProject:
    stub = types.SimpleNamespace(
        study_id="study_1",
        get_parquet_dataset_dir=lambda: parquet_dir,
    )
    return cast(ImportProject, stub)


def _meta_path(tmp_path: pathlib.Path) -> pathlib.Path:
    return tmp_path / "meta" / "meta.parquet"


def test_load_meta_returns_key_value_pairs(tmp_path: pathlib.Path) -> None:
    append_meta_to_parquet(str(_meta_path(tmp_path)), ["a", "b"], ["1", "2"])

    result = Schema2ImportStorage.load_meta(_project(str(tmp_path)))

    assert result == {"a": "1", "b": "2"}


def test_load_meta_repeated_key_keeps_last_value(
    tmp_path: pathlib.Path,
) -> None:
    meta = str(_meta_path(tmp_path))
    append_meta_to_parquet(meta, ["a", "b"], ["1", "2"])
    append_meta_to_parquet(meta, ["a"], ["9"])

    result = Schema2ImportStorage.load_meta(_project(str(tmp_path)))

    assert result == {"a": "9", "b": "2"}


def test_load_meta_empty_meta_file_returns_empty_dict(
    tmp_path: pathlib.Path,
) -> None:
    append_meta_to_parquet(str(_meta_path(tmp_path)), [], [])

    result = Schema2ImportStorage.load_meta(_project(str(tmp_path)))

    assert isinstance(result, dict)
    assert len(result) == 0


def test_load_meta_null_value_comes_back_as_nan(
    tmp_path: pathlib.Path,
) -> None:
    meta = _meta_path(tmp_path)
    meta.parent.mkdir(parents=True)
    pq.write_table(
        pa.table({"key": ["k", "n"], "value": ["v", None]}), str(meta))

    result = Schema2ImportStorage.load_meta(_project(str(tmp_path)))

    assert list(result) == ["k", "n"]
    assert result["k"] == "v"
    null_value = cast(object, result["n"])
    assert isinstance(null_value, float)
    assert math.isnan(null_value)


def test_load_meta_missing_value_column_raises_key_error(
    tmp_path: pathlib.Path,
) -> None:
    meta = _meta_path(tmp_path)
    meta.parent.mkdir(parents=True)
    pq.write_table(pa.table({"key": ["k"]}), str(meta))

    with pytest.raises(KeyError, match="value"):
        Schema2ImportStorage.load_meta(_project(str(tmp_path)))


def test_load_meta_missing_meta_file_raises_file_not_found(
    tmp_path: pathlib.Path,
) -> None:
    with pytest.raises(FileNotFoundError):
        Schema2ImportStorage.load_meta(_project(str(tmp_path)))


def test_load_meta_no_parquet_dir_raises_literal_message() -> None:
    with pytest.raises(ValueError, match="parquet dataset not stored") as err:
        Schema2ImportStorage.load_meta(_project(None))

    assert str(err.value) == (
        "parquet dataset not stored: {project.study_id}")


@pytest.mark.parametrize("processing_config", [
    {},
    {"parquet_dataset_dir": "/no/such/parquet/dataset"},
])
def test_real_project_parquet_dir_is_never_none(
    tmp_path: pathlib.Path,
    processing_config: dict[str, str],
) -> None:
    # The None arm of load_meta is dead for a real ImportProject: without
    # an existing processing parquet dir it falls back to work_dir/study_id.
    project = ImportProject(
        {"id": "study_1", "processing_config": processing_config},
        base_input_dir=str(tmp_path),
        genomic_context=None,
    )

    parquet_dir = project.get_parquet_dataset_dir()

    assert parquet_dir == str(tmp_path / "study_1" / "study_1")
    with pytest.raises(FileNotFoundError):
        Schema2ImportStorage.load_meta(project)
