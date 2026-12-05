# pylint: disable=C0114,C0116
import argparse
import re
from typing import Any

import pytest

from gpf.pedigrees.loader import FamiliesLoader

COLUMN_KEYS = (
    "ped_family",
    "ped_person",
    "ped_mom",
    "ped_dad",
    "ped_sex",
    "ped_status",
    "ped_role",
    "ped_proband",
)

DEFAULT_PARAMS = {
    "ped_no_header": False,
    "ped_no_role": False,
    "ped_family": "familyId",
    "ped_person": "personId",
    "ped_mom": "momId",
    "ped_dad": "dadId",
    "ped_sex": "sex",
    "ped_status": "status",
    "ped_role": "role",
    "ped_file_format": "pedigree",
    "ped_sep": "\t",
    "ped_proband": None,
    "ped_layout_mode": "generate",
    "ped_tags": True,
}

COLUMN_INDEX_ARGS = (
    "--ped-family", "0",
    "--ped-person", "1",
    "--ped-mom", "2",
    "--ped-dad", "3",
    "--ped-sex", "4",
    "--ped-status", "5",
    "--ped-role", "6",
    "--ped-proband", "7",
)

VALID_MODES = {
    "ped_file_format": "pedigree",
    "ped_layout_mode": "generate",
}


def _parse(*args: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    FamiliesLoader.cli_arguments(parser)
    return parser.parse_args(["families.ped", *args])


def _namespace(**values: Any) -> argparse.Namespace:
    """Build a raw namespace with `None` for each value not given."""
    argv = argparse.Namespace(families="families.ped")
    for key in DEFAULT_PARAMS:
        setattr(argv, key, values.get(key))
    return argv


def test_no_options_fill_in_all_default_column_names() -> None:
    argv = _parse()

    filenames, params = FamiliesLoader.parse_cli_arguments(argv)

    assert filenames == ["families.ped"]
    assert params == DEFAULT_PARAMS


def test_no_header_with_indices_turns_column_options_into_ints() -> None:
    argv = _parse("--ped-no-header", *COLUMN_INDEX_ARGS)

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_no_header"] is True
    assert [params[key] for key in COLUMN_KEYS] == list(range(8))


def test_no_header_keeps_non_column_options_as_given() -> None:
    argv = _parse(
        "--ped-no-header",
        *COLUMN_INDEX_ARGS,
        "--ped-sep", ",",
        "--ped-file-format", "simple",
        "--ped-layout-mode", "load",
        "--ped-no-tags",
    )

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_sep"] == ","
    assert params["ped_file_format"] == "simple"
    assert params["ped_layout_mode"] == "load"
    assert params["ped_tags"] is False


def test_no_header_alone_fails_on_the_default_column_name() -> None:
    # Pins the odd behavior tracked by #1514: the defaults are names.
    argv = _parse("--ped-no-header")

    with pytest.raises(
        ValueError,
        match=re.escape(
            "invalid literal for int() with base 10: 'familyId'"),
    ):
        FamiliesLoader.parse_cli_arguments(argv)


def test_no_header_with_a_column_name_fails() -> None:
    argv = _parse("--ped-no-header", "--ped-family", "fam")

    with pytest.raises(
        ValueError,
        match=re.escape("invalid literal for int() with base 10: 'fam'"),
    ):
        FamiliesLoader.parse_cli_arguments(argv)


def test_no_header_leaves_out_column_keys_with_no_value() -> None:
    # Pins the odd behavior tracked by #1514: the keys are missing.
    argv = _namespace(ped_no_header="yes", ped_family="2", **VALID_MODES)

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_family"] == 2
    assert all(key not in params for key in COLUMN_KEYS[1:])


def test_header_keeps_column_keys_with_no_value_as_none() -> None:
    argv = _namespace(ped_no_header="False", ped_family="2", **VALID_MODES)

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_no_header"] is False
    assert params["ped_family"] == "2"
    assert all(params[key] is None for key in COLUMN_KEYS[1:])


@pytest.mark.parametrize(
    ("value", "expected"),
    [(1.9, 1), (" 3 ", 3)],
)
def test_no_header_converts_the_index_with_int(
    value: object, expected: int,
) -> None:
    argv = _namespace(ped_no_header=True, ped_family=value, **VALID_MODES)

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_family"] == expected


def test_column_index_without_no_header_stays_a_string() -> None:
    argv = _parse("--ped-family", "0")

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_family"] == "0"


def test_no_role_and_proband_are_copied() -> None:
    argv = _parse("--ped-no-role", "--ped-proband", "prb")

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_no_role"] is True
    assert params["ped_proband"] == "prb"


def test_no_tags_turns_tags_off() -> None:
    argv = _parse("--ped-no-tags")

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_tags"] is False


@pytest.mark.parametrize(
    "args",
    [
        ["--ped-file-format", "csv"],
        ["--ped-layout-mode", "x"],
    ],
)
def test_bad_format_or_layout_mode_raises_a_bare_assertion_error(
    args: list[str],
) -> None:
    # Pins the odd behavior tracked by #1514: no parser error.
    argv = _parse(*args)

    with pytest.raises(AssertionError) as excinfo:
        FamiliesLoader.parse_cli_arguments(argv)

    assert str(excinfo.value) == ""


def test_none_values_without_defaults_fail_the_format_assertion() -> None:
    argv = _namespace()

    with pytest.raises(AssertionError):
        FamiliesLoader.parse_cli_arguments(argv)


def test_use_defaults_fills_in_the_none_values() -> None:
    argv = _namespace()

    filenames, params = FamiliesLoader.parse_cli_arguments(
        argv, use_defaults=True)

    assert filenames == ["families.ped"]
    assert params == DEFAULT_PARAMS
    assert vars(argv) == {
        "families": "families.ped",
        **DEFAULT_PARAMS,
    }
