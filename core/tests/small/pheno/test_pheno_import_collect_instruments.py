# pylint: disable=C0114,C0116
import pathlib
from typing import Any

import pytest
from gain.genomic_resources.testing import setup_directories

from gpf.pheno.common import InstrumentConfig, PhenoImportConfig
from gpf.pheno.pheno_import import ImportInstrument, collect_instruments


def _collect(
    root: pathlib.Path,
    instrument_files: list[str | InstrumentConfig],
) -> list[ImportInstrument]:
    return collect_instruments(_config(root, instrument_files))


def _config(
    root: pathlib.Path | str,
    instrument_files: list[str | InstrumentConfig],
) -> PhenoImportConfig:
    return PhenoImportConfig(
        id="test",
        input_dir=str(root),
        work_dir="N/A",
        instrument_files=instrument_files,
        pedigree="N/A",
        delimiter=",",
        person_column="person_id",
    )


def _by_name(
    instruments: list[ImportInstrument],
) -> dict[str, ImportInstrument]:
    return {i.name: i for i in instruments}


def test_file_and_directory_entries_add_to_one_instrument(
    tmp_path: pathlib.Path,
) -> None:
    setup_directories(tmp_path, {
        "a.csv": "x", "a.txt": "x", "sub": {"a.csv": "x"},
    })

    result = _collect(tmp_path, ["a.csv", "a.txt", "sub"])

    assert len(result) == 1
    assert result[0].name == "a"
    assert result[0].delimiter == ","
    assert result[0].person_column == "person_id"
    assert set(result[0].files) == {
        tmp_path / "a.csv", tmp_path / "a.txt", tmp_path / "sub" / "a.csv",
    }


def test_directory_entry_walks_into_subdirectories(
    tmp_path: pathlib.Path,
) -> None:
    setup_directories(tmp_path, {
        "d": {"b.csv": "x", "deep": {"c.txt": "x"}},
    })

    result = _by_name(_collect(tmp_path, ["d"]))

    assert set(result) == {"b", "c"}
    assert result["b"].files == [tmp_path / "d" / "b.csv"]
    assert result["c"].files == [tmp_path / "d" / "deep" / "c.txt"]


def test_glob_entry_matches_recursively(tmp_path: pathlib.Path) -> None:
    setup_directories(tmp_path, {
        "g": {"x.csv": "x", "deep": {"y.csv": "x"}, "z.tsv": "x"},
    })

    result = _by_name(_collect(tmp_path, ["g/**/*.*"]))

    assert set(result) == {"x", "y"}
    assert result["y"].files == [tmp_path / "g" / "deep" / "y.csv"]


def test_glob_that_matches_nothing_gives_no_instrument(
    tmp_path: pathlib.Path,
) -> None:
    setup_directories(tmp_path, {"a.csv": "x"})

    assert not _collect(tmp_path, ["nothing/*.csv"])


def test_missing_path_gives_no_instrument(tmp_path: pathlib.Path) -> None:
    setup_directories(tmp_path, {"a.csv": "x"})

    assert not _collect(tmp_path, ["missing.csv"])


def test_directory_skips_files_without_suffixes(
    tmp_path: pathlib.Path,
) -> None:
    setup_directories(tmp_path, {"d": {"README": "x", "a.csv": "x"}})

    result = _collect(tmp_path, ["d"])

    assert result == [ImportInstrument(
        [tmp_path / "d" / "a.csv"], "a", ",", "person_id",
    )]


def test_glob_skips_a_suffixless_directory(
    tmp_path: pathlib.Path,
) -> None:
    setup_directories(tmp_path, {"g": {"sub": {"a.csv": "x"}}})

    result = _collect(tmp_path, ["g/*"])

    assert result == []


def test_first_suffix_decides_which_files_are_kept(
    tmp_path: pathlib.Path,
) -> None:
    setup_directories(tmp_path, {"d": {
        "x.y.csv": "x", "c.csv.gz": "x", "t.tsv": "x",
    }})

    result = _collect(tmp_path, ["d"])

    assert [i.name for i in result] == ["c"]
    assert result[0].files == [tmp_path / "d" / "c.csv.gz"]


def test_conf_falls_back_to_import_config_values(
    tmp_path: pathlib.Path,
) -> None:
    result = _collect(tmp_path, [InstrumentConfig(path="q.r.csv")])

    assert result == [ImportInstrument(
        [tmp_path / "q.r.csv"], "q", ",", "person_id",
    )]


def test_conf_set_values_are_used(tmp_path: pathlib.Path) -> None:
    result = _collect(tmp_path, [InstrumentConfig(
        path="q.csv", instrument="Q", delimiter="\t", person_column="pc",
    )])

    assert result == [ImportInstrument(
        [tmp_path / "q.csv"], "Q", "\t", "pc",
    )]


def test_conf_keeps_empty_strings(tmp_path: pathlib.Path) -> None:
    result = _collect(tmp_path, [InstrumentConfig(
        path="q.csv", delimiter="", person_column="",
    )])

    assert result == [ImportInstrument([tmp_path / "q.csv"], "q", "", "")]


def test_conf_with_missing_file_still_gives_instrument(
    tmp_path: pathlib.Path,
) -> None:
    result = _collect(tmp_path, [InstrumentConfig(path="no/such.csv")])

    assert result == [ImportInstrument(
        [tmp_path / "no" / "such.csv"], "such", ",", "person_id",
    )]


def test_conf_path_is_absolute_for_relative_input_dir(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    result = collect_instruments(_config(
        "in", [InstrumentConfig(path="q.csv")]))

    assert result[0].files == [tmp_path / "in" / "q.csv"]


def test_str_and_named_conf_share_one_instrument(
    tmp_path: pathlib.Path,
) -> None:
    setup_directories(tmp_path, {"a.csv": "x", "a.txt": "x"})

    result = _collect(tmp_path, [
        "a.csv",
        InstrumentConfig(path="a.txt", instrument="a", delimiter="\t"),
    ])

    assert result == [ImportInstrument(
        [tmp_path / "a.csv", tmp_path / "a.txt"], "a", ",", "person_id",
    )]


@pytest.mark.parametrize("overrides", [
    {}, {"delimiter": "\t", "person_column": "other_id"},
])
def test_conf_without_instrument_preserves_earlier_instrument(
    tmp_path: pathlib.Path,
    overrides: dict[str, str],
) -> None:
    setup_directories(tmp_path, {"a.csv": "x", "a.txt": "x"})

    result = _collect(tmp_path, [
        "a.csv", InstrumentConfig(path="a.txt", **overrides),
    ])

    assert result == [ImportInstrument(
        [tmp_path / "a.csv", tmp_path / "a.txt"], "a", ",", "person_id",
    )]


def test_two_named_confs_share_one_instrument_and_first_sets_delimiter(
    tmp_path: pathlib.Path,
) -> None:
    result = _collect(tmp_path, [
        InstrumentConfig(path="a.csv", instrument="n", delimiter=";"),
        InstrumentConfig(path="b.csv", instrument="n", delimiter="\t"),
    ])

    assert result == [ImportInstrument(
        [tmp_path / "a.csv", tmp_path / "b.csv"], "n", ";", "person_id",
    )]


def test_instruments_keep_order_of_first_insertion(
    tmp_path: pathlib.Path,
) -> None:
    setup_directories(tmp_path, {"b.csv": "x", "a.csv": "x"})

    result = _collect(tmp_path, [
        "b.csv", InstrumentConfig(path="z.csv"), "a.csv",
    ])

    assert [i.name for i in result] == ["b", "z", "a"]


def test_invalid_entry_type_raises_type_error(
    tmp_path: pathlib.Path,
) -> None:
    config = _config(tmp_path, [])
    bad: list[Any] = [42]
    config.instrument_files = bad

    with pytest.raises(
        TypeError,
        match="Encountered invalid type while processing instrument "
              "configurations - <class 'int'>",
    ):
        collect_instruments(config)
