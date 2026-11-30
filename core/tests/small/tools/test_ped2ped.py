# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import pathlib
import sys
import textwrap

import pandas as pd
import pytest
from gain.genomic_resources.testing import setup_pedigree
from pytest_mock import MockerFixture

from gpf.pedigrees.loader import FamiliesLoader
from gpf.tools.ped2ped import main

pytestmark = pytest.mark.usefixtures("clean_genomic_context")


@pytest.fixture
def pedigree_path(tmp_path: pathlib.Path) -> pathlib.Path:
    return setup_pedigree(tmp_path / "input" / "trio.ped.txt", textwrap.dedent(
        """
        familyId personId dadId  momId  sex    status role
        f1       f1.dad   0      0      male   1      dad
        f1       f1.mom   0      0      female 1      mom
        f1       f1.prb   f1.dad f1.mom male   2      prb
        """))


def test_default_output_goes_to_current_directory(
    pedigree_path: pathlib.Path,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    monkeypatch.chdir(workdir)

    main([str(pedigree_path)])

    assert sorted(p.name for p in workdir.iterdir()) == ["trio.ped.ped"]
    df = pd.read_csv(workdir / "trio.ped.ped", sep="\t")
    assert df["personId"].tolist() == ["f1.dad", "f1.mom", "f1.prb"]


def test_default_output_overwrites_input_in_current_directory(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_path = setup_pedigree(tmp_path / "x.ped", textwrap.dedent(
        """
        familyId personId dadId  momId  sex  status role
        f1       f1.dad   0      0      1    1      dad
        f1       f1.mom   0      0      2    1      mom
        f1       f1.prb   f1.dad f1.mom 1    2      prb
        """))
    monkeypatch.chdir(tmp_path)

    main(["x.ped"])

    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.ped"]
    df = pd.read_csv(input_path, sep="\t")
    assert "sample_id" in df.columns


def test_dash_output_writes_to_stdout(
    pedigree_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    main([str(pedigree_path), "--output", "-"])

    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0].split("\t")[:3] == ["familyId", "personId", "momId"]
    assert [line.split("\t")[1] for line in lines[1:]] == [
        "f1.dad", "f1.mom", "f1.prb"]


def test_argv_none_reads_sys_argv(
    pedigree_path: pathlib.Path,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_path = tmp_path / "out.ped"
    monkeypatch.setattr(
        sys, "argv",
        ["ped2ped", str(pedigree_path), "--output", str(output_path)])

    main()

    df = pd.read_csv(output_path, sep="\t")
    assert df["personId"].tolist() == ["f1.dad", "f1.mom", "f1.prb"]


def test_output_header_and_value_encodings(
    pedigree_path: pathlib.Path,
    tmp_path: pathlib.Path,
) -> None:
    output_path = tmp_path / "out.ped"

    main([str(pedigree_path), "--output", str(output_path)])

    df = pd.read_csv(output_path, sep="\t")
    columns = df.columns.tolist()
    assert columns.index("momId") < columns.index("dadId")
    assert {
        "sample_id", "layout", "generated", "not_sequenced", "member_index",
    } <= set(columns)
    assert any(column.startswith("tag_") for column in columns)
    assert df["sex"].tolist() == ["M", "F", "M"]
    assert df["status"].tolist() == ["unaffected", "unaffected", "affected"]


def test_family_without_sequenced_members_is_dropped(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    input_path = setup_pedigree(tmp_path / "in.ped", textwrap.dedent(
        """
        familyId personId dadId  momId  sex  status role not_sequenced
        f1       f1.dad   0      0      1    1      dad  False
        f1       f1.mom   0      0      2    1      mom  False
        f1       f1.prb   f1.dad f1.mom 1    2      prb  False
        f2       f2.dad   0      0      1    1      dad  True
        f2       f2.mom   0      0      2    1      mom  True
        f2       f2.prb   f2.dad f2.mom 1    2      prb  True
        """))
    output_path = tmp_path / "out.ped"

    with caplog.at_level(logging.WARNING, logger="ped2ped"):
        main([str(input_path), "--output", str(output_path)])

    df = pd.read_csv(output_path, sep="\t")
    assert df["familyId"].unique().tolist() == ["f1"]
    assert any(
        "family f2 does not contain sequenced members" in record.message
        for record in caplog.records)


def test_broken_family_with_members_stays(
    pedigree_path: pathlib.Path,
    tmp_path: pathlib.Path,
    mocker: MockerFixture,
) -> None:
    families = FamiliesLoader(str(pedigree_path)).load()
    families._broken["f1"] = families["f1"]
    mocker.patch.object(FamiliesLoader, "load", return_value=families)
    output_path = tmp_path / "out.ped"

    main([str(pedigree_path), "--output", str(output_path)])

    df = pd.read_csv(output_path, sep="\t")
    assert df["personId"].tolist() == ["f1.dad", "f1.mom", "f1.prb"]
