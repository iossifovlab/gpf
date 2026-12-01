# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import pathlib
import textwrap

import pytest
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.genomic_resources.testing import setup_pedigree, setup_vcf

from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants_loaders.vcf.loader import SingleVcfLoader

LOGGER_NAME = "gpf.variants_loaders.vcf.loader"


@pytest.fixture
def families(tmp_path: pathlib.Path) -> FamiliesData:
    ped_path = setup_pedigree(tmp_path / "in.ped", """
    familyId personId dadId momId sex status role sample_id
    f1       m1       0     0     2   1      mom  s_m1
    f1       d1       0     0     1   1      dad  d1
    f1       p1       d1    m1    1   2      prb  p1
    f1       s1       d1    m1    2   1      sib  s1
    f2       m2       0     0     2   1      mom  m2
    f2       p2       0     m2    1   2      prb  p2
    """)
    return FamiliesLoader(str(ped_path)).load()


def _vcf(path: pathlib.Path, samples: list[str]) -> str:
    gts = " ".join("0/0" for _ in samples)
    content = textwrap.dedent(f"""
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=chr1>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT {" ".join(samples)}
        chr1   1   .  A   T   .    .      .    GT     {gts}
    """)
    return str(setup_vcf(path, content))


@pytest.fixture
def file_a(tmp_path: pathlib.Path) -> str:
    return _vcf(tmp_path / "a.vcf.gz", ["s_m1", "d1", "xx"])


@pytest.fixture
def file_b(tmp_path: pathlib.Path) -> str:
    return _vcf(tmp_path / "b.vcf.gz", ["d1", "p1", "m2", "p2"])


@pytest.fixture
def files_ab(file_a: str, file_b: str) -> list[str]:
    return [file_a, file_b]


@pytest.fixture
def redefine_calls(monkeypatch: pytest.MonkeyPatch) -> list[FamiliesData]:
    calls: list[FamiliesData] = []
    original = FamiliesData.redefine

    def wrapper(self: FamiliesData) -> None:
        calls.append(self)
        original(self)

    monkeypatch.setattr(FamiliesData, "redefine", wrapper)
    return calls


def _build(
    families: FamiliesData,
    files: list[str],
    genome: ReferenceGenome,
    mode: str,
    caplog: pytest.LogCaptureFixture,
) -> SingleVcfLoader:
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    return SingleVcfLoader(
        families, files, genome,
        params={"vcf_pedigree_mode": mode},
    )


def _messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        rec.getMessage() for rec in caplog.records
        if rec.name == LOGGER_NAME
    ]


def _records(
    caplog: pytest.LogCaptureFixture, prefix: str,
) -> list[logging.LogRecord]:
    return [
        rec for rec in caplog.records
        if rec.name == LOGGER_NAME and rec.getMessage().startswith(prefix)
    ]


def _not_sequenced(families: FamiliesData) -> set[str]:
    return {
        p.person_id for p in families.persons.values() if p.not_sequenced
    }


def test_fixed_mode_counts_missing_and_marks_nobody(
    families: FamiliesData, file_a: str, acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture, redefine_calls: list[FamiliesData],
) -> None:
    loader = _build(families, [file_a], acgt_genome, "fixed", caplog)

    messages = _messages(caplog)
    assert "vcf samples not found in pedigree: 1; {'xx'}" in messages
    assert "people stats: Counter({'missing': 4})" in messages
    assert _not_sequenced(families) == set()
    assert redefine_calls == []
    assert loader.families is families


def test_missing_samples_log_is_info(
    families: FamiliesData, file_a: str, acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _build(families, [file_a], acgt_genome, "fixed", caplog)

    records = _records(caplog, "vcf samples not found in pedigree")
    assert [r.levelno for r in records] == [logging.INFO]


def test_no_missing_samples_logs_no_missing_line(
    families: FamiliesData, file_b: str, acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _build(families, [file_b], acgt_genome, "fixed", caplog)

    assert _records(caplog, "vcf samples not found in pedigree") == []


def test_count_logs_are_info_and_in_order(
    families: FamiliesData, file_a: str, acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _build(families, [file_a], acgt_genome, "fixed", caplog)

    prefixes = (
        "vcf samples (all)", "vcf samples (set)", "pedigree samples (all)",
        "vcf samples not found in pedigree", "vcf samples (matched)",
        "people stats",
    )
    records = [
        rec for rec in caplog.records
        if rec.name == LOGGER_NAME
        and rec.getMessage().startswith(prefixes)
    ]
    assert [r.getMessage() for r in records] == [
        "vcf samples (all): 3",
        "vcf samples (set): 3",
        "pedigree samples (all): 6",
        "vcf samples not found in pedigree: 1; {'xx'}",
        "vcf samples (matched): 2",
        "people stats: Counter({'missing': 4})",
    ]
    assert {r.levelno for r in records} == {logging.INFO}


def test_union_mode_marks_missing_persons_in_order(
    families: FamiliesData, file_a: str, acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture, redefine_calls: list[FamiliesData],
) -> None:
    loader = _build(families, [file_a], acgt_genome, "union", caplog)

    marked = _records(caplog, "person ")
    assert [r.getMessage() for r in marked] == [
        "person p1 marked as 'not_sequenced';",
        "person s1 marked as 'not_sequenced';",
        "person m2 marked as 'not_sequenced';",
        "person p2 marked as 'not_sequenced';",
    ]
    assert {r.levelno for r in marked} == {logging.INFO}
    assert _not_sequenced(families) == {"p1", "s1", "m2", "p2"}
    assert redefine_calls == [families]
    assert loader.families is families


def test_union_mode_logs_stats_then_changed_persons(
    families: FamiliesData, file_a: str, acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _build(families, [file_a], acgt_genome, "union", caplog)

    messages = _messages(caplog)
    stats = messages.index("people stats: Counter({'not_sequenced': 4})")
    changed = messages.index(
        f"persons changed to not_sequenced 4 in ['{file_a}']")
    last_marked = messages.index("person p2 marked as 'not_sequenced';")
    assert last_marked < stats < changed
    records = _records(caplog, "persons changed to not_sequenced")
    assert [r.levelno for r in records] == [logging.INFO]


def test_two_files_warn_about_shared_samples(
    families: FamiliesData, file_a: str, file_b: str,
    acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _build(families, [file_a, file_b], acgt_genome, "fixed", caplog)

    warnings = _records(caplog, "vcf samples present in multiple batches")
    assert [r.getMessage() for r in warnings] == [
        "vcf samples present in multiple batches: {'d1'}",
    ]
    assert [r.levelno for r in warnings] == [logging.WARNING]
    messages = _messages(caplog)
    assert "vcf samples (all): 6" in messages
    assert "vcf samples (set): 6" in messages


def test_single_file_does_not_warn_about_shared_samples(
    families: FamiliesData, file_a: str, acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _build(families, [file_a], acgt_genome, "fixed", caplog)

    assert _records(caplog, "vcf samples present in multiple batches") == []


@pytest.mark.parametrize("mode", ["intersection", "union", "unknown_mode"])
def test_two_files_non_fixed_modes_mark_only_s1(
    families: FamiliesData, files_ab: list[str],
    acgt_genome: ReferenceGenome, mode: str,
    caplog: pytest.LogCaptureFixture, redefine_calls: list[FamiliesData],
) -> None:
    loader = _build(families, files_ab, acgt_genome, mode, caplog)

    assert _not_sequenced(families) == {"s1"}
    assert redefine_calls == [families]
    assert "people stats: Counter({'not_sequenced': 1})" in _messages(caplog)
    assert loader.families is families


def test_already_not_sequenced_person_is_not_counted_in_union(
    families: FamiliesData, file_a: str, file_b: str,
    acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture, redefine_calls: list[FamiliesData],
) -> None:
    families.persons["f1", "s1"].set_attr("not_sequenced", value=True)

    _build(families, [file_a, file_b], acgt_genome, "union", caplog)

    messages = _messages(caplog)
    assert "people stats: Counter()" in messages
    assert _records(caplog, "person ") == []
    assert _records(caplog, "persons changed to not_sequenced") == []
    assert redefine_calls == []


def test_already_not_sequenced_person_is_not_counted_in_fixed(
    families: FamiliesData, file_a: str, acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture, redefine_calls: list[FamiliesData],
) -> None:
    families.persons["f1", "s1"].set_attr("not_sequenced", value=True)

    _build(families, [file_a], acgt_genome, "fixed", caplog)

    assert "people stats: Counter({'missing': 3})" in _messages(caplog)
    assert redefine_calls == []


def test_generated_persons_count_as_generated_even_with_a_sample(
    families: FamiliesData, file_a: str, acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture, redefine_calls: list[FamiliesData],
) -> None:
    families.persons["f1", "p1"].set_attr("generated", value=True)
    families.persons["f1", "d1"].set_attr("generated", value=True)

    _build(families, [file_a], acgt_genome, "union", caplog)

    assert (
        "people stats: Counter({'not_sequenced': 3, 'generated': 2})"
        in _messages(caplog)
    )
    marked = [r.getMessage() for r in _records(caplog, "person ")]
    assert marked == [
        "person s1 marked as 'not_sequenced';",
        "person m2 marked as 'not_sequenced';",
        "person p2 marked as 'not_sequenced';",
    ]
    assert redefine_calls == [families]


def test_matches_on_sample_id_not_person_id(
    families: FamiliesData, file_a: str, acgt_genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _build(families, [file_a], acgt_genome, "union", caplog)

    assert families.persons["f1", "m1"].not_sequenced is False
    assert families.persons["f1", "d1"].not_sequenced is False
