# pylint: disable=W0621,C0114,C0116,W0212,W0613
"""Pin the behavior of ``FamiliesLoader.flexible_pedigree_read``."""

import warnings
from io import StringIO
from typing import Any

import pandas as pd
import pytest

from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants.attributes import Role, Sex, Status

HEADER = "familyId\tpersonId\tmomId\tdadId\tsex\tstatus\trole"


def _read(text: str, **kwargs: Any) -> pd.DataFrame:
    return FamiliesLoader.flexible_pedigree_read(StringIO(text), **kwargs)


def _no_header_indices() -> dict[str, int]:
    return {
        "ped_family": 0,
        "ped_person": 1,
        "ped_mom": 2,
        "ped_dad": 3,
        "ped_sex": 4,
        "ped_status": 5,
    }


# --- the standard read -------------------------------------------------


def test_reads_header_file_into_standard_columns() -> None:
    df = _read(f"{HEADER}\nf1\tp1\tm1\td1\tM\t2\tprb\n")

    assert list(df.columns) == [
        "family_id", "person_id", "mom_id", "dad_id",
        "sex", "status", "role", "sample_id",
    ]
    assert df.iloc[0].tolist() == [
        "f1", "p1", "m1", "d1",
        Sex.M, Status.affected, Role.prb, "p1",
    ]


def test_strips_initial_space_of_values() -> None:
    df = _read(f"{HEADER}\nf1\t  p1\t0\t0\tM\t2\tprb\n")

    assert df["person_id"].tolist() == ["p1"]


def test_custom_separator_is_used() -> None:
    text = HEADER.replace("\t", ",") + "\nf1,p1,0,0,M,2,prb\n"

    df = _read(text, ped_sep=",")

    assert df["person_id"].tolist() == ["p1"]


def test_custom_column_names_are_renamed() -> None:
    text = (
        "fam\tpers\tmom\tdad\tgender\tpheno\trel\tsid\n"
        "f1\tp1\t0\t0\tF\t1\tmom\ts1\n"
    )

    df = _read(
        text,
        ped_family="fam", ped_person="pers", ped_mom="mom", ped_dad="dad",
        ped_sex="gender", ped_status="pheno", ped_role="rel",
    )

    assert list(df.columns) == [
        "family_id", "person_id", "mom_id", "dad_id",
        "sex", "status", "role", "sid", "sample_id",
    ]
    assert df.iloc[0]["sex"] == Sex.F
    assert df.iloc[0]["status"] == Status.unaffected
    assert df.iloc[0]["role"] == Role.mom


def test_layout_column_is_not_renamed() -> None:
    df = _read(f"{HEADER}\tlay\nf1\tp1\t0\t0\tM\t2\tprb\t1:2\n",
               ped_layout="lay")

    assert "lay" in df.columns
    assert "layout" not in df.columns
    assert df["lay"].tolist() == ["1:2"]


def test_kwargs_are_ignored() -> None:
    df = _read(f"{HEADER}\nf1\tp1\t0\t0\tM\t2\tprb\n", sep=",", other=1)

    assert df["person_id"].tolist() == ["p1"]


def test_kwargs_sep_does_not_read_a_comma_file() -> None:
    text = HEADER.replace("\t", ",") + "\nf1,p1,0,0,M,2,prb\n"

    with pytest.raises(KeyError, match="personId"):
        _read(text, sep=",")


def test_file_with_only_header_gives_empty_frame() -> None:
    df = _read(f"{HEADER}\n")

    assert len(df) == 0
    assert list(df.columns) == [
        "family_id", "person_id", "mom_id", "dad_id",
        "sex", "status", "role", "sample_id",
    ]


# --- converters --------------------------------------------------------


def test_enums_as_values_gives_integers() -> None:
    df = _read(f"{HEADER}\nf1\tp1\t0\t0\tM\t2\tmom\n", enums_as_values=True)

    assert df.iloc[0]["role"] == 16
    assert df.iloc[0]["sex"] == Sex.to_value("M")
    assert df.iloc[0]["status"] == Status.to_value("2")
    assert df["role"].dtype == "int64"


def test_without_enums_as_values_gives_enums() -> None:
    df = _read(f"{HEADER}\nf1\tp1\t0\t0\tM\t2\tmom\n")

    assert df.iloc[0]["role"] is Role.mom
    assert df.iloc[0]["sex"] is Sex.M
    assert df.iloc[0]["status"] is Status.affected


def test_unknown_role_becomes_role_unknown() -> None:
    df = _read(f"{HEADER}\nf1\tp1\t0\t0\tM\t2\txyz\n")

    assert df.iloc[0]["role"] is Role.unknown


def test_unknown_sex_raises_value_error() -> None:
    with pytest.raises(ValueError, match="unexpected sex name: q"):
        _read(f"{HEADER}\nf1\tp1\t0\t0\tQ\t2\tprb\n")


@pytest.mark.parametrize("value", ["true", "YES", "1", "1.0", "T", "y"])
def test_proband_true_values(value: str) -> None:
    df = _read(f"{HEADER}\tproband\nf1\tp1\t0\t0\tM\t2\tprb\t{value}\n")

    assert df["proband"].tolist() == [True]


@pytest.mark.parametrize("value", ["false", "no", "0", "x"])
def test_proband_false_values(value: str) -> None:
    df = _read(f"{HEADER}\tproband\nf1\tp1\t0\t0\tM\t2\tprb\t{value}\n")

    assert df["proband"].tolist() == [False]


def test_family_tag_label_column_goes_through_str2bool() -> None:
    df = _read(
        f"{HEADER}\ttag_quad_family\n"
        "f1\tp1\t0\t0\tM\t2\tprb\tyes\n"
        "f1\tp2\t0\t0\tF\t1\tmom\tno\n",
    )

    assert df["tag_quad_family"].tolist() == [True, False]


def test_other_columns_are_read_as_strings() -> None:
    df = _read(f"{HEADER}\tage\nf1\t12\t0\t0\tM\t2\tprb\t42\n")

    assert df.iloc[0]["person_id"] == "12"
    assert df.iloc[0]["age"] == "42"


# --- comments ----------------------------------------------------------


def test_comment_line_is_skipped() -> None:
    df = _read(f"# a comment\n{HEADER}\nf1\tp1\t0\t0\tM\t2\tprb\n")

    assert df["person_id"].tolist() == ["p1"]


def test_hash_inside_person_id_cuts_the_line() -> None:
    with pytest.raises(ValueError, match="unexpected sex name: "):
        _read(f"{HEADER}\nf1\tp#1\t0\t0\tM\t2\tprb\n")


# --- string flags ------------------------------------------------------


def test_string_ped_no_role_goes_through_str2bool() -> None:
    df = _read(f"{HEADER}\nf1\tp1\t0\t0\tM\t2\tmom\n", ped_no_role="yes")

    assert df["role"].isna().all()


def test_string_ped_no_role_false() -> None:
    df = _read(f"{HEADER}\nf1\tp1\t0\t0\tM\t2\tmom\n", ped_no_role="no")

    assert df.iloc[0]["role"] is Role.mom


def test_string_ped_no_header_goes_through_str2bool() -> None:
    df = _read(
        "f1\tp1\t0\t0\tM\t2\n", ped_no_header="True",
        **_no_header_indices(),
    )

    assert df["person_id"].tolist() == ["p1"]
    assert df.iloc[0]["sex"] is Sex.M


def test_string_ped_no_header_false_reads_header() -> None:
    df = _read(f"{HEADER}\nf1\tp1\t0\t0\tM\t2\tprb\n", ped_no_header="0")

    assert df["person_id"].tolist() == ["p1"]


# --- no header ---------------------------------------------------------


def test_no_header_uses_indices_in_any_order() -> None:
    df = _read(
        "M\tp1\tf1\t0\t0\t2\n", ped_no_header=True,
        ped_sex=0, ped_person=1, ped_family=2, ped_mom=3, ped_dad=4,
        ped_status=5,
    )

    assert list(df.columns) == [
        "sex", "person_id", "family_id", "mom_id", "dad_id",
        "status", "sample_id",
    ]
    assert df.iloc[0]["family_id"] == "f1"
    assert df.iloc[0]["sex"] is Sex.M


def test_no_header_with_sample_id_index_keeps_given_sample_id() -> None:
    df = _read(
        "f1\tp1\t0\t0\tM\t2\ts1\n", ped_no_header=True,
        ped_sample_id=6, **_no_header_indices(),
    )

    assert df["sample_id"].tolist() == ["s1"]


def test_no_header_with_sample_id_index_and_empty_sample_id_raises() -> None:
    with pytest.raises(AttributeError, match="personId"):
        _read(
            "f1\tp1\t0\t0\tM\t2\t\n", ped_no_header=True,
            ped_sample_id=6, **_no_header_indices(),
        )


def test_no_header_str_parameter_drops_out_of_header(
    capsys: pytest.CaptureFixture[str],
) -> None:
    indices: dict[str, Any] = _no_header_indices()
    indices["ped_status"] = "5"

    with pytest.raises(
            ValueError, match=r"^pedigree file missing columns status$"):
        _read("f1\tp1\t0\t0\tM\n", ped_no_header=True, **indices)

    assert capsys.readouterr().out == "pedigree file missing columns status\n"


def test_no_header_without_int_parameters_raises() -> None:
    with pytest.raises(ValueError, match="not enough values to unpack"):
        _read("f1\tp1\t0\t0\tM\t2\n", ped_no_header=True)


# --- warnings ----------------------------------------------------------


def test_extra_field_shows_parser_warning() -> None:
    with pytest.warns(
            pd.errors.ParserWarning,
            match="Length of header or names does not match"):
        _read(f"{HEADER}\nf1\tp1\t0\t0\tM\t2\tmom\textra\n")


def test_normal_file_gives_no_warning() -> None:
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        _read(f"{HEADER}\nf1\tp1\t0\t0\tM\t2\tmom\n")

    assert recorded == []


# --- sample ids --------------------------------------------------------


def test_missing_sample_id_column_gets_person_ids() -> None:
    df = _read(
        f"{HEADER}\n"
        "f1\tp1\t0\t0\tM\t2\tprb\n"
        "f1\tp2\t0\t0\tF\t1\tmom\n",
    )

    assert df.columns[-1] == "sample_id"
    assert df["sample_id"].tolist() == ["p1", "p2"]


def test_empty_sample_id_gets_person_id() -> None:
    df = _read(
        f"{HEADER}\tsample_id\n"
        "f1\tp1\t0\t0\tM\t2\tprb\t\n"
        "f1\tp2\t0\t0\tF\t1\tmom\ts2\n",
    )

    assert df["sample_id"].tolist() == ["p1", "s2"]


def test_flags_fill_sample_ids() -> None:
    df = _read(
        f"{HEADER}\tsample_id\tgenerated\tnot_sequenced\n"
        "f1\tp1\t0\t0\tM\t2\tprb\t\tTrue\tFalse\n"
        "f1\tp2\t0\t0\tF\t1\tmom\t\tFalse\tTrue\n"
        "f1\tp3\t0\t0\tF\t1\tsib\t\tFalse\tFalse\n"
        "f1\tp4\t0\t0\tM\t1\tdad\ts4\tTrue\tTrue\n",
    )

    sample_ids = df["sample_id"].tolist()
    assert pd.isna(sample_ids[0])
    assert pd.isna(sample_ids[1])
    assert sample_ids[2:] == ["p3", "s4"]


def test_flags_with_one_generated_row_gives_missing_sample_id() -> None:
    df = _read(
        f"{HEADER}\tsample_id\tgenerated\tnot_sequenced\n"
        "f1\tp1\t0\t0\tM\t2\tprb\t\tTrue\tFalse\n",
    )

    assert pd.isna(df.iloc[0]["sample_id"])


def test_generated_without_not_sequenced_raises_on_empty_sample_id() -> None:
    with pytest.raises(AttributeError, match="not_sequenced"):
        _read(
            f"{HEADER}\tsample_id\tgenerated\n"
            "f1\tp1\t0\t0\tM\t2\tprb\t\tFalse\n",
        )


def test_generated_without_not_sequenced_given_sample_id_is_kept() -> None:
    df = _read(
        f"{HEADER}\tsample_id\tgenerated\n"
        "f1\tp1\t0\t0\tM\t2\tprb\ts1\tFalse\n",
    )

    assert df["sample_id"].tolist() == ["s1"]


def test_not_sequenced_without_generated_raises_on_empty_sample_id() -> None:
    with pytest.raises(AttributeError, match="generated"):
        _read(
            f"{HEADER}\tsample_id\tnot_sequenced\n"
            "f1\tp1\t0\t0\tM\t2\tprb\t\tFalse\n",
        )


def test_custom_sample_id_column_raises() -> None:
    with pytest.raises(AttributeError, match="sample_id"):
        _read(f"{HEADER}\tsid\nf1\tp1\t0\t0\tM\t2\tprb\ts1\n",
              ped_sample_id="sid")


# --- generated and not_sequenced ---------------------------------------


def test_false_flags_become_none() -> None:
    df = _read(
        f"{HEADER}\tgenerated\tnot_sequenced\n"
        "f1\tp1\t0\t0\tM\t2\tprb\tTrue\tFalse\n"
        "f1\tp2\t0\t0\tF\t1\tmom\tFalse\tyes\n",
    )

    assert df["generated"].tolist() == [True, None]
    assert df["not_sequenced"].tolist() == [None, True]
    assert df["sample_id"].tolist() == ["p1", "p2"]


def test_custom_generated_column_is_not_renamed() -> None:
    df = _read(
        f"{HEADER}\tgen\nf1\tp1\t0\t0\tM\t2\tprb\tno\n",
        ped_generated="gen",
    )

    assert "generated" not in df.columns
    assert df["gen"].tolist() == [None]


# --- ped_no_role -------------------------------------------------------


def test_no_role_replaces_file_roles_with_nan() -> None:
    df = _read(
        f"{HEADER}\n"
        "f1\tp1\t0\t0\tM\t2\tprb\n"
        "f1\tp2\t0\t0\tF\t1\tmom\n",
        ped_no_role=True,
    )

    assert df["role"].dtype == "float64"
    assert df["role"].isna().all()
    assert list(df.columns).index("role") == 6


def test_no_role_adds_role_as_last_column() -> None:
    df = _read(
        "familyId\tpersonId\tmomId\tdadId\tsex\tstatus\n"
        "f1\tp1\t0\t0\tM\t2\n",
        ped_no_role=True,
    )

    assert df.columns[-1] == "role"
    assert df["role"].dtype == "float64"
    assert df["role"].isna().all()


# --- required columns --------------------------------------------------


def test_missing_required_column_prints_and_raises(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(
            ValueError, match=r"^pedigree file missing columns status$"):
        _read(
            "familyId\tpersonId\tmomId\tdadId\tsex\n"
            "f1\tp1\t0\t0\tM\n",
        )

    assert capsys.readouterr().out == "pedigree file missing columns status\n"


def test_role_column_is_not_required() -> None:
    df = _read(
        "familyId\tpersonId\tmomId\tdadId\tsex\tstatus\n"
        "f1\tp1\t0\t0\tM\t2\n",
    )

    assert "role" not in df.columns
    assert df["person_id"].tolist() == ["p1"]
