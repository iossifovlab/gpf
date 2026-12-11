# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import pathlib
from typing import Any

import pytest
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.genomic_resources.testing import (
    setup_genome,
    setup_pedigree,
    setup_vcf,
)
from gain.utils.regions import Region

from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants.attributes import Inheritance
from gpf.variants.family_variant import FamilyAllele, FamilyVariant
from gpf.variants.variant import SummaryVariant
from gpf.variants_loaders.vcf.loader import SingleVcfLoader, VcfLoader

LOGGER_NAME = "gpf.variants_loaders.vcf.loader"

Result = list[tuple[SummaryVariant, list[FamilyVariant]]]


@pytest.fixture(scope="module")
def root_path(tmp_path_factory: pytest.TempPathFactory) -> pathlib.Path:
    return tmp_path_factory.mktemp("full_variants_iterator")


@pytest.fixture(scope="module")
def genome(root_path: pathlib.Path) -> ReferenceGenome:
    return setup_genome(
        root_path / "genome" / "allChr.fa",
        f"""
        >chr1
        {25 * "ACGT"}
        >chr2
        {25 * "ACGT"}
        """,
    )


@pytest.fixture(scope="module")
def ped_path(root_path: pathlib.Path) -> pathlib.Path:
    return setup_pedigree(root_path / "in.ped", """
    familyId personId dadId momId sex status role
    f1       m1       0     0     2   1      mom
    f1       d1       0     0     1   1      dad
    f1       p1       d1    m1    1   2      prb
    """)


@pytest.fixture(scope="module")
def file_a(root_path: pathlib.Path) -> str:
    return str(setup_vcf(root_path / "a.vcf.gz", """
    ##fileformat=VCFv4.2
    ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
    ##contig=<ID=chr1>
    ##contig=<ID=chr2>
    ##contig=<ID=chr3>
    ##contig=<ID=HLA-A>
    #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1  d1
    chr1   1   .  A   T   .    .      .    GT     0/1 0/0
    chr1   5   .  A   T   .    .      .    GT     0/1 0/0
    chr3   2   .  C   T   .    .      .    GT     0/1 0/0
    chr2   3   .  G   T   .    .      .    GT     0/1 0/0
    """))


@pytest.fixture(scope="module")
def file_b(root_path: pathlib.Path) -> str:
    return str(setup_vcf(root_path / "b.vcf.gz", """
    ##fileformat=VCFv4.2
    ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
    ##contig=<ID=chr1>
    ##contig=<ID=chr2>
    ##contig=<ID=chr3>
    ##contig=<ID=HLA-A>
    #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT p1  m1
    chr1   1   .  A   T   .    .      .    GT     0/1 1/1
    chr1   3   .  G   T   .    .      .    GT     0/1 1/1
    chr2   3   .  G   T   .    .      .    GT     0/1 1/1
    """))


@pytest.fixture(scope="module")
def prefix_file(root_path: pathlib.Path) -> str:
    alts = ",".join("G" + "A" * i for i in range(1, 131))
    return str(setup_vcf(root_path / "prefix.vcf.gz", f"""
    ##fileformat=VCFv4.2
    ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
    ##contig=<ID=1>
    ##contig=<ID=2>
    #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1  d1  p1
    1      1   .  A   T   .    .      .    GT     0/0 0/0 0/1
    1      5   .  A   T   .    .      .    GT     0/1 0/0 0/0
    1      9   .  A   T   .    .      .    GT     0/0 0/0 1/1
    2      3   .  G   {alts} . .      .    GT     0/0 0/0 0/130
    """))


def _families(ped_path: pathlib.Path) -> FamiliesData:
    return FamiliesLoader(str(ped_path)).load()


def _loader(
    ped_path: pathlib.Path,
    files: list[str],
    genome: ReferenceGenome,
    regions: list[Region] | None = None,
    **params: Any,
) -> SingleVcfLoader:
    return SingleVcfLoader(
        _families(ped_path), files, genome,
        regions=regions, params=params)


def _positions(result: Result) -> list[tuple[str, int, int]]:
    return [
        (sv.chromosome, sv.position, sv.summary_index)
        for sv, _ in result
    ]


def _warnings(caplog: pytest.LogCaptureFixture, prefix: str) -> list[str]:
    return [
        rec.getMessage() for rec in caplog.records
        if rec.name == LOGGER_NAME
        and rec.levelno == logging.WARNING
        and rec.getMessage().startswith(prefix)
    ]


def _gt(fv: FamilyVariant) -> list[list[int]]:
    assert fv.gt is not None
    return [[int(v) for v in row] for row in fv.gt]


def _inheritance(fv: FamilyVariant, allele: int = 1) -> list[Inheritance]:
    fa = fv.alleles[allele]
    assert isinstance(fa, FamilyAllele)
    return fa.inheritance_in_members


def test_single_file_skips_chromosome_missing_from_genome(
    ped_path: pathlib.Path, file_a: str, genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _loader(ped_path, [file_a], genome)

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        result = list(loader._full_variants_iterator_impl())

    assert _positions(result) == [
        ("chr1", 1, 0), ("chr1", 5, 1), ("chr2", 3, 3),
    ]
    skipped = _warnings(caplog, "chromosome chr3 not found")
    assert len(skipped) == 1
    assert skipped[0].startswith(
        "chromosome chr3 not found in the reference genome")


@pytest.mark.usefixtures("file_b")
def test_batches_continue_after_the_last_emitted_summary_index(
    ped_path: pathlib.Path, file_a: str,
    genome: ReferenceGenome,
) -> None:
    loader = VcfLoader(
        _families(ped_path),
        [str(pathlib.Path(file_a).parent / "[vc].vcf.gz")],
        genome, params={"vcf_vcsubst": "a;b"})

    result = list(loader.full_variants_iterator())

    assert [sv.summary_index for sv, _ in result] == [0, 1, 3, 4, 5, 6]


@pytest.mark.parametrize("first_batch_rows, expected_indexes", [
    (("chr1 1 . A T . . . GT 0/0 0/0 0/1\n"
      "chr3 2 . A T . . . GT 0/0 0/0 0/1"), [0, 2]),
    ("chr3 2 . A T . . . GT 0/0 0/0 0/1", [1]),
])
def test_batches_continue_after_trailing_skipped_records(
    ped_path: pathlib.Path, tmp_path: pathlib.Path,
    first_batch_rows: str, expected_indexes: list[int],
) -> None:
    genome = setup_genome(tmp_path / "genome.fa", ">chr1\nACGTACGT")
    header = """
    ##fileformat=VCFv4.2
    ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
    ##contig=<ID=chr1>
    ##contig=<ID=chr3>
    #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1 d1 p1
    """.rstrip()
    setup_vcf(tmp_path / "a.vcf.gz", header + "\n" + first_batch_rows)
    setup_vcf(tmp_path / "b.vcf.gz", header + """
    chr1 3 . G T . . . GT 0/0 0/0 0/1
    """)
    loader = VcfLoader(
        _families(ped_path), [str(tmp_path / "[vc].vcf.gz")],
        genome, params={"vcf_vcsubst": "a;b"})

    result = list(loader.full_variants_iterator())

    assert [sv.summary_index for sv, _ in result] == expected_indexes


def test_default_fill_mode_yields_no_family_variant_for_unknown_sample(
    ped_path: pathlib.Path, file_a: str, genome: ReferenceGenome,
) -> None:
    loader = _loader(ped_path, [file_a], genome)

    result = list(loader._full_variants_iterator_impl())

    assert [fvs for _, fvs in result] == [[], [], []]
    for sv, _ in result:
        assert [a.get_attribute("af_allele_count") for a in sv.alleles] \
            == [0, 0]


def test_reference_fill_mode_fills_missing_sample_with_reference(
    ped_path: pathlib.Path, file_a: str, genome: ReferenceGenome,
) -> None:
    loader = _loader(
        ped_path, [file_a], genome,
        vcf_multi_loader_fill_in_mode="reference")

    result = list(loader._full_variants_iterator_impl())

    assert [[fv.family_id for fv in fvs] for _, fvs in result] == \
        [["f1"], ["f1"], ["f1"]]
    sv, fvs = result[0]
    assert _gt(fvs[0]) == [[0, 0, 0], [1, 0, 0]]
    assert [a.get_attribute("af_allele_count") for a in sv.alleles] == [3, 1]


def test_two_files_merge_retained_sites_in_header_order(
    ped_path: pathlib.Path, file_a: str, file_b: str,
    genome: ReferenceGenome,
) -> None:
    loader = _loader(ped_path, [file_a, file_b], genome)

    result = list(loader.full_variants_iterator())

    assert _positions(result) == [
        ("chr1", 1, 0), ("chr1", 3, 1), ("chr1", 5, 2),
        ("chr2", 3, 4),
    ]


def test_two_files_shared_sample_takes_genotype_of_first_file(
    ped_path: pathlib.Path, file_a: str, file_b: str,
    genome: ReferenceGenome, caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _loader(ped_path, [file_a, file_b], genome)
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)

    result = list(loader._full_variants_iterator_impl())

    _, fvs = result[0]
    assert _gt(fvs[0]) == [[0, 0, 0], [1, 0, 1]]
    assert "sample m1 already in genotypes; skipping" in [
        rec.getMessage() for rec in caplog.records
    ]


def test_merge_follows_header_with_chr2_before_chr1(
    ped_path: pathlib.Path, tmp_path: pathlib.Path,
    genome: ReferenceGenome,
) -> None:
    header = """
    ##fileformat=VCFv4.2
    ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
    ##contig=<ID=chr2>
    ##contig=<ID=chr1>
    #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1  d1  p1
    """.rstrip()
    first = setup_vcf(tmp_path / "first.vcf.gz", header + """
    chr2   5   .  A   T   .    .      .    GT     0/0 0/0 0/1
    chr1   9   .  A   T   .    .      .    GT     0/0 0/0 0/1
    """)
    second = setup_vcf(tmp_path / "second.vcf.gz", header + """
    chr1   3   .  G   T   .    .      .    GT     0/0 0/0 0/1
    chr1   9   .  A   T   .    .      .    GT     0/0 0/0 0/1
    """)
    loader = _loader(ped_path, [str(first), str(second)], genome)

    result = list(loader.full_variants_iterator())

    assert _positions(result) == [
        ("chr2", 5, 0), ("chr1", 3, 1), ("chr1", 9, 2),
    ]


def test_initial_summary_index_shifts_indexes(
    ped_path: pathlib.Path, file_a: str, file_b: str,
    genome: ReferenceGenome,
) -> None:
    loader = _loader(ped_path, [file_a, file_b], genome)

    result = list(loader._full_variants_iterator_impl(10))

    assert [sv.summary_index for sv, _ in result] == [10, 11, 12, 14]


def test_region_limits_the_records(
    ped_path: pathlib.Path, file_a: str, file_b: str,
    genome: ReferenceGenome,
) -> None:
    loader = _loader(
        ped_path, [file_a, file_b], genome, regions=[Region("chr1")])

    result = list(loader._full_variants_iterator_impl())

    assert [(sv.chromosome, sv.position) for sv, _ in result] == [
        ("chr1", 1), ("chr1", 3), ("chr1", 5),
    ]


def test_summary_index_continues_across_regions(
    ped_path: pathlib.Path, file_a: str, genome: ReferenceGenome,
) -> None:
    loader = _loader(
        ped_path, [file_a], genome,
        regions=[Region("chr1"), Region("chr2")])

    result = list(loader._full_variants_iterator_impl(4))

    assert _positions(result) == [
        ("chr1", 1, 4), ("chr1", 5, 5), ("chr2", 3, 6),
    ]


def test_constructor_drops_hla_region_without_warning(
    ped_path: pathlib.Path, file_a: str, file_b: str,
    genome: ReferenceGenome, caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _loader(
        ped_path, [file_a, file_b], genome,
        regions=[Region("HLA-A", 1, 10), Region("chr2")])

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        result = list(loader._full_variants_iterator_impl())

    assert [(sv.chromosome, sv.position) for sv, _ in result] == [
        ("chr2", 3),
    ]
    assert _warnings(caplog, "skipping odd chromosomal region") == []


def test_assigned_hla_region_is_skipped_with_warning(
    ped_path: pathlib.Path, file_a: str, file_b: str,
    genome: ReferenceGenome, caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _loader(ped_path, [file_a, file_b], genome)
    loader.regions = [Region("HLA-A", 1, 10), Region("chr2")]

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        result = list(loader._full_variants_iterator_impl())

    assert [(sv.chromosome, sv.position) for sv, _ in result] == [
        ("chr2", 3),
    ]
    assert _warnings(caplog, "skipping odd chromosomal region") == [
        "skipping odd chromosomal region: HLA-A:1-10",
    ]


def test_iterator_yields_before_it_advances(
    ped_path: pathlib.Path, file_a: str, genome: ReferenceGenome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loader = _loader(ped_path, [file_a], genome)
    handed_out: list[int] = []
    original_build = loader._build_vcf_iterators

    def counting(records: Any) -> Any:
        for record in records:
            handed_out[0] += 1
            yield record

    def build_counting_iterators(region: Region | None) -> list[Any]:
        iterators = original_build(region)
        handed_out[:] = [0]
        return [counting(it) for it in iterators]

    monkeypatch.setattr(
        loader, "_build_vcf_iterators", build_counting_iterators)
    iterator = loader._full_variants_iterator_impl()

    first, _ = next(iterator)
    read_at_first_yield = handed_out[0]
    second, _ = next(iterator)
    read_at_second_yield = handed_out[0]

    assert (first.chromosome, first.position) == ("chr1", 1)
    assert read_at_first_yield == 1
    assert (second.chromosome, second.position) == ("chr1", 5)
    assert read_at_second_yield == 2


def test_add_chrom_prefix_adjusts_chromosomes(
    ped_path: pathlib.Path, prefix_file: str, genome: ReferenceGenome,
) -> None:
    loader = _loader(
        ped_path, [prefix_file], genome, add_chrom_prefix="chr")

    result = list(loader._full_variants_iterator_impl())

    assert [(sv.chromosome, sv.position) for sv, _ in result] == [
        ("chr1", 1), ("chr1", 5), ("chr1", 9), ("chr2", 3),
    ]
    for sv, fvs in result:
        assert {a.chromosome for a in sv.alleles} == {sv.chromosome}
        assert {fv.chromosome for fv in fvs} <= {sv.chromosome}


def test_add_chrom_prefix_region_is_unadjusted(
    ped_path: pathlib.Path, prefix_file: str, genome: ReferenceGenome,
) -> None:
    loader = _loader(
        ped_path, [prefix_file], genome,
        regions=[Region("chr2", 1, 5)], add_chrom_prefix="chr")

    result = list(loader._full_variants_iterator_impl())

    assert [(sv.chromosome, sv.position) for sv, _ in result] == [
        ("chr2", 3),
    ]


def test_more_than_127_alt_alleles_warns_and_keeps_all(
    ped_path: pathlib.Path, prefix_file: str, genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _loader(
        ped_path, [prefix_file], genome,
        regions=[Region("chr2", 1, 5)], add_chrom_prefix="chr")

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        result = list(loader.full_variants_iterator())

    sv, fvs = result[0]
    assert [a.alternative for a in sv.alt_alleles] == [
        "G" + "A" * i for i in range(1, 131)
    ]
    assert [a.allele_index for a in sv.alt_alleles] == list(range(1, 131))
    assert len(fvs) == 1
    assert _gt(fvs[0]) == [[0, 0, 0], [0, 0, 130]]
    assert len(_warnings(
        caplog,
        "variant has 130 alternative alleles (more than 127); "
        "all alleles are retained: ")) == 1


@pytest.mark.parametrize("alt_count", [1, 127])
def test_no_threshold_warning_for_at_most_127_alt_alleles(
    ped_path: pathlib.Path, tmp_path: pathlib.Path, genome: ReferenceGenome,
    caplog: pytest.LogCaptureFixture, alt_count: int,
) -> None:
    alts = ",".join("A" + "G" * i for i in range(1, alt_count + 1))
    path = setup_vcf(tmp_path / "threshold.vcf.gz", f"""
    ##fileformat=VCFv4.2
    ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
    ##contig=<ID=chr1>
    #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1  d1  p1
    chr1   1   .  A   {alts} . .      .    GT     0/0 0/0 0/{alt_count}
    """)
    loader = _loader(ped_path, [str(path)], genome)

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        result = list(loader.full_variants_iterator())

    assert len(result[0][0].alt_alleles) == alt_count
    assert _warnings(caplog, "") == []


def test_default_denovo_mode_gives_possible_denovo(
    ped_path: pathlib.Path, prefix_file: str, genome: ReferenceGenome,
) -> None:
    loader = _loader(
        ped_path, [prefix_file], genome, add_chrom_prefix="chr")

    result = list(loader._full_variants_iterator_impl())

    _, fvs = result[0]
    assert _inheritance(fvs[0])[2] == Inheritance.possible_denovo


def test_denovo_mode_gives_denovo(
    ped_path: pathlib.Path, prefix_file: str, genome: ReferenceGenome,
) -> None:
    loader = _loader(
        ped_path, [prefix_file], genome, add_chrom_prefix="chr",
        vcf_denovo_mode="denovo")

    result = list(loader._full_variants_iterator_impl())

    _, fvs = result[0]
    assert _inheritance(fvs[0])[2] == Inheritance.denovo


def test_ignore_denovo_mode_drops_only_family_variants(
    ped_path: pathlib.Path, prefix_file: str, genome: ReferenceGenome,
) -> None:
    loader = _loader(
        ped_path, [prefix_file], genome, add_chrom_prefix="chr",
        vcf_denovo_mode="ignore")

    result = list(loader._full_variants_iterator_impl())

    assert [(sv.position, len(fvs)) for sv, fvs in result] == [
        (1, 0), (5, 1), (9, 0), (3, 0),
    ]


def test_ignore_omission_mode_drops_only_family_variants(
    ped_path: pathlib.Path, prefix_file: str, genome: ReferenceGenome,
) -> None:
    loader = _loader(
        ped_path, [prefix_file], genome, add_chrom_prefix="chr",
        vcf_omission_mode="ignore")

    result = list(loader._full_variants_iterator_impl())

    assert [(sv.position, len(fvs)) for sv, fvs in result] == [
        (1, 1), (5, 1), (9, 0), (3, 1),
    ]
