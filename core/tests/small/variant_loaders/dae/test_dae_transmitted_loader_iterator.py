# pylint: disable=W0621,C0114,C0116,W0212,W0613
"""Pin the iteration of DaeTransmittedLoader over summary and TOOMANY files.

Some tests here pin odd behavior on purpose. #1518 tracks its fix, and
that fix changes these tests.
"""
import logging
from pathlib import Path

import pytest
from gain.genomic_resources.testing import setup_dae_transmitted
from gain.utils.regions import Region

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.testing import build_families_data
from gpf.testing.foobar_import import foobar_gpf
from gpf.variants_loaders.dae.loader import DaeTransmittedLoader

LOADER_LOGGER = "gpf.variants_loaders.dae.loader"

SUMMARY_HEADER = (
    "chr position variant   familyData all.nParCalled "
    "all.prcntParCalled all.nAltAlls all.altFreq\n"
)
TOOMANY_HEADER = "chr position variant   familyData\n"

FOO_10_TOOMANY = (
    "foo 10       sub(T->G) "
    "f1:0000/2222:0||0||0||0/71||38||36||29/0||0||0||0\n"
)
BAR_10_TOOMANY = (
    "bar 10       sub(T->C) "
    "f1:0110/2112:0||63||67||0/99||56||57||98/0||0||0||0\n"
)
FOO_10_SUMMARY = (
    "foo 10       sub(T->G) TOOMANY    1400 27.03 13  0.49\n"
)
BAR_10_SUMMARY = (
    "bar 10       sub(T->C) TOOMANY    1460 29.54 1   0.03\n"
)
BAR_11_SUMMARY = (
    "bar 11       sub(A->G) "
    "f2:211/011:13||5||5/0||13||17/0||0||0 300 6.07 588 98.00\n"
)


@pytest.fixture(scope="session")
def gpf_instance(tmp_path_factory: pytest.TempPathFactory) -> GPFInstance:
    root_path = tmp_path_factory.mktemp("test_dae_loader_instance")
    return foobar_gpf(root_path)


@pytest.fixture(scope="session")
def families_data() -> FamiliesData:
    return build_families_data("""
        familyId personId dadId	 momId	sex status role
        f1       m1       0      0      2   1      mom
        f1       d1       0      0      1   1      dad
        f1       p1       d1     m1     2   2      prb
        f1       s1       d1     m1     2   1      sib
        f2       m2       0      0      2   1      mom
        f2       d2       0      0      1   1      dad
        f2       p2       d2     m2     2   2      prb
    """)


def _build_loader(
    root_path: Path,
    summary_lines: str,
    toomany_lines: str,
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
) -> DaeTransmittedLoader:
    summary_path, _toomany_path = setup_dae_transmitted(
        root_path,
        SUMMARY_HEADER + summary_lines,
        TOOMANY_HEADER + toomany_lines,
    )
    return DaeTransmittedLoader(
        families_data,
        str(summary_path),
        genome=gpf_instance.reference_genome,
        regions=None,
    )


def _collect(
    loader: DaeTransmittedLoader,
) -> list[tuple[str, int, int, list[str]]]:
    return [
        (
            sv.chrom,
            sv.position,
            sv.summary_index,
            [fv.family_id for fv in fvs],
        )
        for sv, fvs in loader.full_variants_iterator()
    ]


def _loader_records(
    caplog: pytest.LogCaptureFixture,
) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == LOADER_LOGGER]


def _region_warnings(
    caplog: pytest.LogCaptureFixture,
) -> list[logging.LogRecord]:
    return [
        r for r in _loader_records(caplog)
        if r.levelno == logging.WARNING
        and r.getMessage().startswith("could not find region")
    ]


def test_missing_toomany_line_ends_the_iterator_in_one_region(
    tmp_path: Path,
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _build_loader(
        tmp_path,
        FOO_10_SUMMARY + BAR_10_SUMMARY + BAR_11_SUMMARY,
        FOO_10_TOOMANY,
        gpf_instance, families_data,
    )

    with caplog.at_level(logging.DEBUG, logger=LOADER_LOGGER):
        result = _collect(loader)

    assert result == [("foo", 10, 0, ["f1"])]
    assert _loader_records(caplog) == []


def test_complete_toomany_file_yields_every_summary_line(
    tmp_path: Path,
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
) -> None:
    loader = _build_loader(
        tmp_path,
        FOO_10_SUMMARY + BAR_10_SUMMARY + BAR_11_SUMMARY,
        FOO_10_TOOMANY + BAR_10_TOOMANY,
        gpf_instance, families_data,
    )

    result = _collect(loader)

    assert result == [
        ("foo", 10, 0, ["f1"]),
        ("bar", 10, 1, ["f1"]),
        ("bar", 11, 2, ["f2"]),
    ]


def test_missing_toomany_line_ends_the_iterator_across_regions(
    tmp_path: Path,
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _build_loader(
        tmp_path,
        FOO_10_SUMMARY + BAR_10_SUMMARY + BAR_11_SUMMARY,
        FOO_10_TOOMANY,
        gpf_instance, families_data,
    )
    loader.reset_regions([Region("foo", 1, 100), Region("bar", 1, 100)])

    with caplog.at_level(logging.DEBUG, logger=LOADER_LOGGER):
        result = _collect(loader)

    assert result == [("foo", 10, 0, ["f1"])]
    assert _loader_records(caplog) == []


def test_region_missing_from_toomany_file_ends_the_iterator(
    tmp_path: Path,
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
) -> None:
    loader = _build_loader(
        tmp_path,
        FOO_10_SUMMARY + BAR_10_SUMMARY + BAR_11_SUMMARY,
        FOO_10_TOOMANY,
        gpf_instance, families_data,
    )
    loader.reset_regions([Region("bar", 1, 100), Region("foo", 1, 100)])

    result = _collect(loader)

    assert result == []


def test_failed_summary_line_is_logged_and_keeps_the_summary_index(
    tmp_path: Path,
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _build_loader(
        tmp_path,
        "foo 10       sub(T->G) garbage    1400 27.03 13  0.49\n"
        + BAR_11_SUMMARY,
        FOO_10_TOOMANY,
        gpf_instance, families_data,
    )

    with caplog.at_level(logging.ERROR, logger=LOADER_LOGGER):
        result = _collect(loader)

    assert result == [("bar", 11, 0, ["f2"])]
    records = _loader_records(caplog)
    assert len(records) == 1
    assert records[0].levelno == logging.ERROR
    assert records[0].getMessage().startswith(
        "unable to process summary line")
    assert records[0].exc_info is not None
    assert records[0].exc_info[0] is ValueError


def test_unknown_region_is_logged_and_the_next_region_is_yielded(
    tmp_path: Path,
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _build_loader(
        tmp_path,
        FOO_10_SUMMARY + BAR_10_SUMMARY + BAR_11_SUMMARY,
        FOO_10_TOOMANY + BAR_10_TOOMANY,
        gpf_instance, families_data,
    )
    loader.reset_regions([Region("baz", 1, 100), Region("bar", 1, 100)])

    with caplog.at_level(logging.WARNING, logger=LOADER_LOGGER):
        result = _collect(loader)

    assert result == [
        ("bar", 10, 0, ["f1"]),
        ("bar", 11, 1, ["f2"]),
    ]
    warnings = _region_warnings(caplog)
    assert len(warnings) == 1
    assert warnings[0].getMessage().startswith(
        "could not find region baz:1-100")


def test_short_summary_line_drops_the_rest_of_its_region(
    tmp_path: Path,
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _build_loader(
        tmp_path,
        "foo 10       sub(T->G)\n"
        "foo 11       sub(T->G) TOOMANY    1400 27.03 13  0.49\n"
        + BAR_11_SUMMARY,
        "foo 11       sub(T->G) "
        "f1:0000/2222:0||0||0||0/71||38||36||29/0||0||0||0\n",
        gpf_instance, families_data,
    )
    loader.reset_regions([Region("foo", 1, 100), Region("bar", 1, 100)])

    with caplog.at_level(logging.WARNING, logger=LOADER_LOGGER):
        result = _collect(loader)

    assert result == [("bar", 11, 0, ["f2"])]
    warnings = _region_warnings(caplog)
    assert len(warnings) == 1
    assert warnings[0].getMessage().startswith(
        "could not find region foo:1-100")
