"""Reference allele frequency after import and filtering."""
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from gain.genomic_resources.testing import setup_pedigree, setup_vcf

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.studies.study import GenotypeData
from gpf.testing.foobar_import import foobar_gpf
from gpf.testing.import_helpers import vcf_study


@pytest.fixture(scope="module", name="reference_vcf")
def fixture_reference_vcf(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, Path]:
    """Provide one VCF for both genotype storage backends."""
    root = tmp_path_factory.mktemp("reference_vcf")
    pedigree = setup_pedigree(
        root / "input.ped",
        """
familyId personId dadId momId sex status role
f1       m1       0     0     2   1      mom
f1       d1       0     0     1   1      dad
f1       p1       d1    m1    2   2      prb
        """)
    vcf = setup_vcf(
        root / "input.vcf.gz",
        """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##contig=<ID=foo>
#CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1  d1  p1
foo    13  .  G   C   .    .      .    GT     0/1 0/0 0/0
foo    14  .  C   T   .    .      .    GT     0/1 0/1 0/0
        """)
    return pedigree, vcf


@pytest.fixture(name="reference_study")
def fixture_reference_study(
    tmp_path: Path,
    reference_vcf: tuple[Path, Path],
    genotype_storage_factory: Callable[[Path], GenotypeStorage],
) -> Iterator[GenotypeData]:
    """Import the fixture VCF with reference alleles enabled."""
    pedigree, vcf = reference_vcf
    instance = foobar_gpf(tmp_path, genotype_storage_factory(tmp_path))
    yield vcf_study(
        tmp_path, "reference_frequency", pedigree, [vcf],
        gpf_instance=instance,
        project_config_update={
            "input": {"vcf": {"include_reference_genotypes": True}},
            "processing_config": {"include_reference": True},
        },
    )
    instance.shutdown()


@pytest.mark.gs_inmemory
@pytest.mark.gs_duckdb_parquet
def test_frequency_filter_returns_reference_allele_with_its_frequency(
    reference_study: GenotypeData,
) -> None:
    """Keep the matching reference allele and its exact frequency."""
    variants = reference_study.query_variants(
        return_reference=True,
        frequency_filter=[("af_allele_freq", (70.0, 80.0))],
    )

    assert [
        (v.family_id, v.chromosome, v.position, v.reference, v.alternative,
         v.matched_alleles_indexes, v.ref_allele.frequency)
        for v in variants
    ] == [("f1", "foo", 13, "G", "C", [0], 75.0)]


@pytest.mark.gs_inmemory
@pytest.mark.gs_duckdb_parquet
def test_summary_frequency_filter_returns_reference_allele_with_frequency(
    reference_study: GenotypeData,
) -> None:
    """Keep the matching summary reference allele and its frequency."""
    variants = reference_study.query_summary_variants(
        return_reference=True,
        frequency_filter=[("af_allele_freq", (70.0, 80.0))],
    )

    assert [
        (v.chromosome, v.position,
         [(a.allele_index, a.frequency) for a in v.alleles
          if a.allele_index in v.matched_alleles_indexes])
        for v in variants
    ] == [("foo", 13, [(0, 75.0)])]
