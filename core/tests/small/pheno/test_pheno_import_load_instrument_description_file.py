# pylint: disable=W0621,C0114,C0116
import gzip
import pathlib
import re

import pytest

from gpf.pheno.common import InstrumentDictionaryConfig
from gpf.pheno.pheno_import import load_instrument_description_file

THREE_ROWS = (
    "instrumentName\tdescription\n"
    "i1\tD1\n"
    "i2\tD2\n"
    "i1\tD3\n"
)


@pytest.fixture
def input_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    (tmp_path / "a.tsv").write_text(THREE_ROWS)
    return tmp_path


def test_last_row_of_an_instrument_wins(input_dir: pathlib.Path) -> None:
    result = load_instrument_description_file(
        str(input_dir), InstrumentDictionaryConfig(path="a.tsv"))

    assert result == {"i1": "D3", "i2": "D2"}


def test_fixed_instrument_collapses_all_rows(input_dir: pathlib.Path) -> None:
    result = load_instrument_description_file(
        str(input_dir),
        InstrumentDictionaryConfig(path="a.tsv", instrument="FIX"),
    )

    assert result == {"FIX": "D3"}


def test_fixed_instrument_does_not_read_the_instrument_column(
    input_dir: pathlib.Path,
) -> None:
    result = load_instrument_description_file(
        str(input_dir),
        InstrumentDictionaryConfig(
            path="a.tsv", instrument="F", instrument_column="nope"),
    )

    assert result == {"F": "D3"}


def test_empty_instrument_falls_through_to_the_column(
    input_dir: pathlib.Path,
) -> None:
    result = load_instrument_description_file(
        str(input_dir),
        InstrumentDictionaryConfig(path="a.tsv", instrument=""),
    )

    assert result == {"i1": "D3", "i2": "D2"}


def test_custom_delimiter_and_column_names(tmp_path: pathlib.Path) -> None:
    (tmp_path / "b.csv").write_text("name,desc\nx,X\n")

    result = load_instrument_description_file(
        str(tmp_path),
        InstrumentDictionaryConfig(
            path="b.csv",
            delimiter=",",
            instrument_column="name",
            description_column="desc",
        ),
    )

    assert result == {"x": "X"}


def test_gzipped_file_with_bom(tmp_path: pathlib.Path) -> None:
    with gzip.open(
        tmp_path / "c.tsv.gz", "wt", encoding="utf-8-sig",
    ) as outfile:
        outfile.write("instrumentName\tdescription\ni9\tD9\n")

    result = load_instrument_description_file(
        str(tmp_path), InstrumentDictionaryConfig(path="c.tsv.gz"))

    assert result == {"i9": "D9"}


def test_header_only_file_gives_empty_dict(tmp_path: pathlib.Path) -> None:
    (tmp_path / "h.tsv").write_text("instrumentName\tdescription\n")

    result = load_instrument_description_file(
        str(tmp_path), InstrumentDictionaryConfig(path="h.tsv"))

    assert result == {}  # pylint: disable=C1803


def test_missing_file_raises_assertion_error(tmp_path: pathlib.Path) -> None:
    missing = (tmp_path / "missing.tsv").absolute()

    with pytest.raises(AssertionError, match=re.escape(str(missing))):
        load_instrument_description_file(
            str(tmp_path), InstrumentDictionaryConfig(path="missing.tsv"))


def test_absolute_path_ignores_input_dir(
    input_dir: pathlib.Path, tmp_path_factory: pytest.TempPathFactory,
) -> None:
    other_dir = tmp_path_factory.mktemp("other")

    result = load_instrument_description_file(
        str(other_dir),
        InstrumentDictionaryConfig(path=str(input_dir / "a.tsv")),
    )

    assert result == {"i1": "D3", "i2": "D2"}


def test_unknown_description_column_raises_key_error(
    input_dir: pathlib.Path,
) -> None:
    with pytest.raises(KeyError, match="nope"):
        load_instrument_description_file(
            str(input_dir),
            InstrumentDictionaryConfig(
                path="a.tsv", description_column="nope"),
        )


def test_wrong_delimiter_raises_key_error(input_dir: pathlib.Path) -> None:
    with pytest.raises(KeyError, match="instrumentName"):
        load_instrument_description_file(
            str(input_dir),
            InstrumentDictionaryConfig(path="a.tsv", delimiter=","),
        )
