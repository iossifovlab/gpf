# pylint: disable=C0114,C0116
import argparse
import re
from io import StringIO
from typing import Any

import pytest

from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants.attributes import Role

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


def test_no_header_reports_all_missing_column_options() -> None:
    argv = _parse("--ped-no-header")

    with pytest.raises(ValueError, match="requires explicit numeric indices") \
            as excinfo:
        FamiliesLoader.parse_cli_arguments(argv)

    assert str(excinfo.value) == (
        "--ped-no-header requires explicit numeric indices for: "
        "--ped-family, --ped-person, --ped-mom, --ped-dad, "
        "--ped-sex, --ped-status, --ped-role"
    )


@pytest.mark.parametrize("option", COLUMN_INDEX_ARGS[::2])
def test_no_header_with_a_column_name_names_the_option(option: str) -> None:
    argv = _parse("--ped-no-header", *COLUMN_INDEX_ARGS, option, "not-an-index")

    with pytest.raises(
        ValueError,
        match=re.escape(f"{option} requires a numeric column index"),
    ):
        FamiliesLoader.parse_cli_arguments(argv)


def test_incomplete_mapping_reports_a_supplied_nonnumeric_index() -> None:
    argv = _parse("--ped-no-header", "--ped-family", "fam")

    with pytest.raises(
        ValueError, match="--ped-family requires a numeric column index",
    ):
        FamiliesLoader.parse_cli_arguments(argv)


def test_no_header_leaves_out_column_keys_with_no_value() -> None:
    argv = _namespace(
        ped_no_header="yes", ped_no_role=True,
        ped_family="0", ped_person="1", ped_mom="2", ped_dad="3",
        ped_sex="4", ped_status="5", **VALID_MODES,
    )

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_family"] == 0
    assert "ped_role" not in params
    assert "ped_proband" not in params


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
    argv = _namespace(
        ped_no_header=True, ped_family=value, ped_person="1",
        ped_mom="2", ped_dad="3", ped_sex="4", ped_status="5", ped_role="6",
        **VALID_MODES,
    )

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_family"] == expected


def test_no_role_skips_the_default_role_mapping() -> None:
    argv = _parse("--ped-no-header", "--ped-no-role", *COLUMN_INDEX_ARGS[:12])

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_no_role"] is True
    assert "ped_role" not in params
    assert "ped_proband" not in params


def test_no_role_keeps_an_explicit_role_index() -> None:
    argv = _parse("--ped-no-header", "--ped-no-role", *COLUMN_INDEX_ARGS)

    _, params = FamiliesLoader.parse_cli_arguments(argv)

    assert params["ped_role"] == 6


@pytest.mark.parametrize(
    ("parents", "mom_index", "dad_index"),
    [("mom\tdad", "2", "3"), ("dad\tmom", "3", "2")],
    ids=["mother-first", "father-first"],
)
def test_explicit_headerless_mappings_load_the_correct_parents(
    parents: str, mom_index: str, dad_index: str,
) -> None:
    pedigree = StringIO(
        "f1\tmom\t0\t0\tF\t1\tmom\n"
        "f1\tdad\t0\t0\tM\t1\tdad\n"
        f"f1\tchild\t{parents}\tM\t2\tprb\n",
    )
    argv = _parse(
        "--ped-no-header", *COLUMN_INDEX_ARGS[:14],
        "--ped-mom", mom_index, "--ped-dad", dad_index,
    )

    _, params = FamiliesLoader.parse_cli_arguments(argv)
    families = FamiliesLoader(pedigree, **params).load()

    child = families["f1"].persons["child"]
    assert child.mom_id == "mom"
    assert child.dad_id == "dad"


def test_six_headerless_columns_infer_roles_without_a_role_index() -> None:
    pedigree = StringIO(
        "f1\tmom\t0\t0\tF\t1\n"
        "f1\tdad\t0\t0\tM\t1\n"
        "f1\tchild\tmom\tdad\tM\t2\n",
    )
    argv = _parse("--ped-no-header", "--ped-no-role", *COLUMN_INDEX_ARGS[:12])

    _, params = FamiliesLoader.parse_cli_arguments(argv)
    families = FamiliesLoader(pedigree, **params).load()

    persons = families["f1"].persons
    assert persons["child"].mom_id == "mom"
    assert persons["child"].dad_id == "dad"
    assert {key: person.role for key, person in persons.items()} == {
        "mom": Role.mom, "dad": Role.dad, "child": Role.prb,
    }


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
    ("option", "value", "allowed"),
    [
        ("--ped-file-format", "csv", "simple, pedigree"),
        ("--ped-layout-mode", "x", "generate, load"),
    ],
)
def test_bad_format_or_layout_mode_names_option_and_allowed_values(
    option: str, value: str, allowed: str,
) -> None:
    argv = _parse(option, value)

    with pytest.raises(ValueError, match=re.escape(option)) as excinfo:
        FamiliesLoader.parse_cli_arguments(argv)

    assert str(excinfo.value) == (
        f"{option}: invalid value {value!r}; allowed values: {allowed}")


def test_none_values_without_defaults_report_missing_format() -> None:
    argv = _namespace()

    with pytest.raises(ValueError, match="--ped-file-format"):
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
