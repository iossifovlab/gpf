# pylint: disable=W0621,C0114,C0116,W0212,W0613
"""Pin the behavior of ``cli`` of build_ur_synonymous_enrichment_background."""
import logging
import pathlib
import sys
from collections.abc import Generator, Iterable
from types import SimpleNamespace
from typing import Any

import pytest
from gain.genomic_resources.testing import (
    setup_pedigree,
    setup_vcf,
)

from gpf.enrichment_tool import build_ur_synonymous_enrichment_background
from gpf.enrichment_tool.build_ur_synonymous_enrichment_background import cli
from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.studies.study import GenotypeData
from gpf.testing.import_helpers import setup_dataset, vcf_study
from gpf.testing.t4c8_import import t4c8_gpf

LOGGER_NAME = "build_ur_synonymous_enrichment_background"


def _gene(symbol: str | None, effect: str = "synonymous") -> SimpleNamespace:
    return SimpleNamespace(symbol=symbol, effect=effect)


def _allele(*genes: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(effects=SimpleNamespace(genes=list(genes)))


def _variant(*alleles: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(alt_alleles=list(alleles))


class StubStudy:
    """A study that records the keyword arguments of ``query_variants``."""

    def __init__(
        self,
        variants: Iterable[Any] = (),
        *,
        is_group: bool = False,
    ) -> None:
        self.variants = list(variants)
        self.is_group = is_group
        self.query_kwargs: list[dict[str, Any]] = []

    def query_variants(self, **kwargs: Any) -> Iterable[Any]:
        self.query_kwargs.append(kwargs)
        return iter(self.variants)


class StubInstance:
    """An instance that records the IDs it is asked for."""

    def __init__(self, study: StubStudy | None) -> None:
        self.study = study
        self.requested: list[str] = []

    def get_genotype_data(self, study_id: str) -> StubStudy | None:
        self.requested.append(study_id)
        return self.study


def _run(
    tmp_path: pathlib.Path,
    instance: StubInstance,
    *extra: str,
) -> pathlib.Path:
    output = tmp_path / "out.tsv"
    cli(["s1", "-o", str(output), *extra], instance)  # type: ignore[arg-type]
    return output


def _patch_build(
    monkeypatch: pytest.MonkeyPatch,
    instance: StubInstance | None,
) -> list[tuple[Any, ...]]:
    """Make ``GPFInstance.build`` return ``instance``; record its calls."""
    build_calls: list[tuple[Any, ...]] = []

    def fake_build(*args: Any, **kwargs: Any) -> StubInstance | None:
        build_calls.append((args, kwargs))
        return instance

    monkeypatch.setattr(
        build_ur_synonymous_enrichment_background.GPFInstance,
        "build", fake_build)
    return build_calls


def _progress_records(
    caplog: pytest.LogCaptureFixture,
) -> list[logging.LogRecord]:
    return [
        r for r in caplog.records if r.getMessage().startswith("Processed")]


def test_counts_each_gene_once_per_allele_uppercased(
    tmp_path: pathlib.Path,
) -> None:
    study = StubStudy([
        _variant(_allele(
            _gene("abc"), _gene("ABC"), _gene("x", "missense"))),
        _variant(_allele(_gene("abc")), _allele(_gene("def"))),
        _variant(_allele(_gene("zz", "missense"))),
        _variant(),
    ])

    output = _run(tmp_path, StubInstance(study))

    assert output.read_text() == "gene\tgene_weight\nABC\t2\nDEF\t1\n"


def test_two_alleles_of_one_variant_count_the_gene_twice(
    tmp_path: pathlib.Path,
) -> None:
    study = StubStudy([
        _variant(_allele(_gene("g1")), _allele(_gene("g1"))),
    ])

    output = _run(tmp_path, StubInstance(study))

    assert output.read_text() == "gene\tgene_weight\nG1\t2\n"


def test_output_keeps_first_appearance_order(tmp_path: pathlib.Path) -> None:
    study = StubStudy([
        _variant(_allele(_gene("zeta"))),
        _variant(_allele(_gene("alpha"))),
        _variant(_allele(_gene("zeta"))),
        _variant(_allele(_gene("mid"))),
    ])

    output = _run(tmp_path, StubInstance(study))

    assert output.read_text() == (
        "gene\tgene_weight\nZETA\t2\nALPHA\t1\nMID\t1\n")


def test_allele_without_effect_genes_counts_nothing(
    tmp_path: pathlib.Path,
) -> None:
    study = StubStudy([_variant(_allele())])

    output = _run(tmp_path, StubInstance(study))

    assert output.read_text() == "gene\tgene_weight\n"


def test_empty_query_writes_only_the_header(tmp_path: pathlib.Path) -> None:
    output = _run(tmp_path, StubInstance(StubStudy()))

    assert output.read_text() == "gene\tgene_weight\n"


def test_query_uses_default_parents_called(tmp_path: pathlib.Path) -> None:
    study = StubStudy()

    _run(tmp_path, StubInstance(study))

    assert study.query_kwargs == [{
        "effect_types": ["synonymous"],
        "inheritance": "mendelian or missing",
        "ultra_rare": True,
        "frequency_filter": [("af_parents_called_count", (600, None))],
    }]


def test_query_uses_given_parents_called(tmp_path: pathlib.Path) -> None:
    study = StubStudy()

    _run(tmp_path, StubInstance(study), "--parents-called", "13")

    assert study.query_kwargs[0]["frequency_filter"] == [
        ("af_parents_called_count", (13, None))]


def test_unknown_study_raises_and_writes_nothing(
    tmp_path: pathlib.Path,
) -> None:
    with pytest.raises(ValueError, match=r"^Study 's1' not found$"):
        _run(tmp_path, StubInstance(None))

    assert not (tmp_path / "out.tsv").exists()


def test_group_raises_and_writes_nothing(tmp_path: pathlib.Path) -> None:
    study = StubStudy([_variant(_allele(_gene("g")))], is_group=True)

    with pytest.raises(ValueError, match=r"^Study 's1' is a group$"):
        _run(tmp_path, StubInstance(study))

    assert not study.query_kwargs
    assert not (tmp_path / "out.tsv").exists()


def test_allele_with_no_effects_raises_assertion(
    tmp_path: pathlib.Path,
) -> None:
    study = StubStudy([_variant(SimpleNamespace(effects=None))])

    with pytest.raises(AssertionError):
        _run(tmp_path, StubInstance(study))


def test_synonymous_effect_without_symbol_raises_assertion(
    tmp_path: pathlib.Path,
) -> None:
    study = StubStudy([_variant(_allele(_gene(None)))])

    with pytest.raises(AssertionError):
        _run(tmp_path, StubInstance(study))


def test_other_effect_without_symbol_adds_nothing(
    tmp_path: pathlib.Path,
) -> None:
    study = StubStudy([_variant(_allele(_gene(None, "missense")))])

    output = _run(tmp_path, StubInstance(study))

    assert output.read_text() == "gene\tgene_weight\n"


def test_progress_is_logged_at_each_thousand_variants(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    study = StubStudy(
        _variant(_allele(_gene("g")), _allele(_gene("h")))
        for _ in range(2500))
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    _run(tmp_path, StubInstance(study))

    progress = [
        (r.name, r.levelno, r.getMessage()) for r in _progress_records(caplog)]
    assert progress == [
        (LOGGER_NAME, logging.INFO, "Processed 1000 variants"),
        (LOGGER_NAME, logging.INFO, "Processed 2000 variants"),
    ]


def test_no_progress_below_a_thousand_variants(
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    study = StubStudy(_variant(_allele(_gene("g"))) for _ in range(999))
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    _run(tmp_path, StubInstance(study))

    assert not _progress_records(caplog)


def test_defaults_read_sys_argv_and_build_the_instance(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instance = StubInstance(StubStudy([_variant(_allele(_gene("g")))]))
    build_calls = _patch_build(monkeypatch, instance)
    monkeypatch.setattr(
        sys, "argv", ["prog", "sX", "--parents-called", "7"])
    monkeypatch.chdir(tmp_path)

    cli()

    assert build_calls == [((), {})]
    assert instance.requested == ["sX"]
    assert instance.study is not None
    assert instance.study.query_kwargs[0]["frequency_filter"] == [
        ("af_parents_called_count", (7, None))]
    assert (tmp_path / "ur_synonymous_background.tsv").read_text() == (
        "gene\tgene_weight\nG\t1\n")


def test_bad_argument_exits_before_building_the_instance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    build_calls = _patch_build(monkeypatch, None)
    instance = StubInstance(StubStudy())

    with pytest.raises(SystemExit) as excinfo:
        cli(["s1", "--parents-called", "x"])

    assert excinfo.value.code == 2
    assert not build_calls

    with pytest.raises(SystemExit) as excinfo:
        cli(["s1", "--parents-called", "x"],
            instance)  # type: ignore[arg-type]

    assert excinfo.value.code == 2
    assert not instance.requested


@pytest.fixture
def t4c8_instance(
    tmp_path: pathlib.Path,
) -> Generator[GPFInstance, None, None]:
    instance = t4c8_gpf(tmp_path)
    yield instance
    instance.shutdown()


@pytest.fixture
def t4c8_study_1(t4c8_instance: GPFInstance) -> GenotypeData:
    root_path = pathlib.Path(t4c8_instance.dae_dir)
    ped_path = setup_pedigree(
        root_path / "study_1" / "pedigree" / "in.ped",
        """
familyId personId dadId momId sex status role
f1.1     mom1     0     0     2   1      mom
f1.1     dad1     0     0     1   1      dad
f1.1     ch1      dad1  mom1  2   2      prb
        """)
    vcf_path1 = setup_vcf(
        root_path / "study_1" / "vcf" / "in.vcf.gz",
        """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##contig=<ID=chr1>
#CHROM POS  ID REF ALT QUAL FILTER INFO FORMAT mom1 dad1 ch1
chr1   54   .  T   C   .    .      .    GT     0/1  0/0  0/1
        """)
    return vcf_study(
        root_path,
        "study_1", ped_path, [vcf_path1],
        gpf_instance=t4c8_instance,
    )


def test_real_instance_unknown_study_raises(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
) -> None:
    output = tmp_path / "out.tsv"

    with pytest.raises(ValueError, match=r"^Study 'nope' not found$"):
        cli(["nope", "-o", str(output)], t4c8_instance)

    assert not output.exists()


def test_real_instance_dataset_raises_as_group(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_1: GenotypeData,
) -> None:
    setup_dataset("ds1", t4c8_instance, t4c8_study_1)
    output = tmp_path / "out.tsv"

    with pytest.raises(ValueError, match=r"^Study 'ds1' is a group$"):
        cli(["ds1", "-o", str(output)], t4c8_instance)

    assert not output.exists()
