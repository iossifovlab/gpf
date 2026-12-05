# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import os
import pathlib
import sys
from typing import Any, ClassVar

import pytest

from gpf.tools import draw_pedigree as draw_pedigree_module
from gpf.tools.draw_pedigree import main


def test_draw_pedigree_simple(
    t4c8_study_1_ped: pathlib.Path,
    tmp_path: pathlib.Path,
) -> None:

    input_file = str(t4c8_study_1_ped)
    output_file = str(tmp_path / "output.pdf")
    assert os.path.exists(input_file)

    argv = [
        input_file,
        "-o", output_file,
    ]

    main(argv)

    assert os.path.exists(output_file)


def test_draw_pedigree_reads_sys_argv_when_argv_is_none(
    t4c8_study_1_ped: pathlib.Path,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_file = tmp_path / "out.pdf"
    monkeypatch.setattr(
        sys, "argv",
        ["draw_pedigree", str(t4c8_study_1_ped), "-o", str(output_file)],
    )

    main()

    assert output_file.exists()


@pytest.mark.parametrize(
    "verbose_flags, expected_level",
    [
        ([], logging.WARNING),
        (["-V"], logging.WARNING),
        (["-VV"], logging.INFO),
        (["-VVV"], logging.DEBUG),
    ],
)
def test_draw_pedigree_verbose_flags_set_logging_level(
    t4c8_study_1_ped: pathlib.Path,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    verbose_flags: list[str],
    expected_level: int,
) -> None:
    levels: list[int] = []

    def record_basic_config(**kwargs: Any) -> None:
        levels.append(kwargs["level"])

    monkeypatch.setattr(logging, "basicConfig", record_basic_config)

    main([
        str(t4c8_study_1_ped),
        "-o", str(tmp_path / "out.pdf"),
        *verbose_flags,
    ])

    assert levels == [expected_level]


class FakePDFLayoutDrawer:
    """Record the figures that main saves, instead of writing a PDF."""

    saved_titles: ClassVar[list[list[str]]] = []

    def __init__(self, output: str) -> None:
        self.output = output

    def __enter__(self) -> "FakePDFLayoutDrawer":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def savefig(self, fig: Any) -> None:
        FakePDFLayoutDrawer.saved_titles.append(
            [text.get_text() for text in fig.texts],
        )


@pytest.fixture
def two_families_ped(tmp_path: pathlib.Path) -> pathlib.Path:
    ped_path = tmp_path / "two_families.ped"
    ped_path.write_text(
        "familyId\tpersonId\tdadId\tmomId\tsex\tstatus\trole\n"
        "f1\tf1.mom\t0\t0\t2\t1\tmom\n"
        "f1\tf1.dad\t0\t0\t1\t1\tdad\n"
        "f1\tf1.p1\tf1.dad\tf1.mom\t1\t2\tprb\n"
        "f2\tf2.mom\t0\t0\t2\t1\tmom\n"
        "f2\tf2.dad\t0\t0\t1\t1\tdad\n"
        "f2\tf2.p1\tf2.dad\tf2.mom\t1\t2\tprb\n",
    )
    return ped_path


@pytest.fixture
def fake_pdf_drawer(
    monkeypatch: pytest.MonkeyPatch,
) -> type[FakePDFLayoutDrawer]:
    FakePDFLayoutDrawer.saved_titles = []
    monkeypatch.setattr(
        draw_pedigree_module, "PDFLayoutDrawer", FakePDFLayoutDrawer)
    return FakePDFLayoutDrawer


def test_draw_pedigree_families_mode_draws_one_figure_per_family(
    two_families_ped: pathlib.Path,
    tmp_path: pathlib.Path,
    fake_pdf_drawer: type[FakePDFLayoutDrawer],
) -> None:
    main([
        str(two_families_ped),
        "-o", str(tmp_path / "out.pdf"),
        "--mode", "families",
    ])

    assert fake_pdf_drawer.saved_titles == [["f1"], ["f2"]]


def test_draw_pedigree_report_mode_groups_same_structure_families(
    two_families_ped: pathlib.Path,
    tmp_path: pathlib.Path,
    fake_pdf_drawer: type[FakePDFLayoutDrawer],
) -> None:
    main([
        str(two_families_ped),
        "-o", str(tmp_path / "out.pdf"),
    ])

    assert fake_pdf_drawer.saved_titles == [["f1, f2"]]


def test_draw_pedigree_unknown_mode_raises_assertion_error(
    t4c8_study_1_ped: pathlib.Path,
    tmp_path: pathlib.Path,
) -> None:
    output_file = tmp_path / "out.pdf"

    with pytest.raises(AssertionError):
        main([
            str(t4c8_study_1_ped),
            "-o", str(output_file),
            "--mode", "bogus",
        ])

    assert not output_file.exists()
