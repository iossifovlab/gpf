"""Regression tests for study-wide summary counts and family filters."""

import pathlib
from collections.abc import Callable, Iterator

import pytest
from gain.genomic_resources.testing import setup_pedigree, setup_vcf

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.studies.study import GenotypeData
from gpf.testing.foobar_import import foobar_gpf
from gpf.testing.import_helpers import vcf_study


@pytest.fixture(name="two_trio_study")
def fixture_two_trio_study(
    tmp_path: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> Iterator[GenotypeData]:
    """Load two trios whose probands carry the same de novo allele."""
    storage = genotype_storage_factory(tmp_path)
    instance = foobar_gpf(tmp_path, storage)
    pedigree = setup_pedigree(tmp_path / "input" / "trios.ped", """
        familyId personId dadId momId sex status role
        f1       m1       0     0     2   1      mom
        f1       d1       0     0     1   1      dad
        f1       p1       d1    m1    1   2      prb
        f2       m2       0     0     2   1      mom
        f2       d2       0     0     1   1      dad
        f2       p2       d2    m2    1   1      prb
    """)
    vcf = setup_vcf(tmp_path / "input" / "trios.vcf.gz", """
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=foo>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1  d1  p1  m2  d2  p2
        foo    3   .  A   C   .    .      .    GT     0/0 0/0 0/1 0/0 0/0 0/1
    """)
    try:
        yield vcf_study(
            tmp_path, "trios", pedigree, [vcf], gpf_instance=instance)
    finally:
        instance.shutdown()


@pytest.mark.gs_inmemory
def test_family_allele_has_study_summary_at_load(
    two_trio_study: GenotypeData,
) -> None:
    """Read the study-wide summary attributes before any summary query."""
    variant, = two_trio_study.query_variants(family_ids=["f1"])
    allele, = variant.alt_alleles

    assert allele.get_attribute("family_variants_count") == 2
    assert allele.get_attribute("family_alleles_count") == 2
    assert allele.get_attribute("seen_in_status") == 3
    assert allele.get_attribute("seen_as_denovo") is True


@pytest.mark.gs_inmemory
@pytest.mark.gs_duckdb_parquet
def test_family_count_filter_is_independent_of_summary_query(
    two_trio_study: GenotypeData,
) -> None:
    """Apply the same study-wide count thresholds before and after a query."""
    def filtered_rows(
        minimum_count: int,
    ) -> list[tuple[str, str, int, str | None, str | None]]:
        return [
            (variant.family_id, allele.chromosome, allele.position,
             allele.reference, allele.alternative)
            for variant in two_trio_study.query_variants(
                family_ids=["f1"],
                real_attr_filter=[
                    ("family_variants_count", (minimum_count, None)),
                ])
            for allele in variant.alt_alleles
        ]

    before = filtered_rows(2)
    excluded_before = filtered_rows(3)
    summary, = two_trio_study.query_summary_variants()
    after = filtered_rows(2)
    excluded_after = filtered_rows(3)

    assert before == after == [("f1", "foo", 3, "A", "C")]
    assert excluded_before == excluded_after == []
    assert summary.get_attribute("family_variants_count") == [2]
