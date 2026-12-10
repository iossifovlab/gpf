# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
from collections.abc import Callable, Generator

import pytest
from gain.genomic_resources.testing import (
    setup_pedigree,
    setup_vcf,
)
from gain.utils.regions import Region

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.studies.study import GenotypeData
from gpf.testing.alla_import import alla_gpf
from gpf.testing.import_helpers import setup_dataset, vcf_study
from gpf.variants.attributes import Status


@pytest.fixture(scope="module")
def imported_dataset(
    tmp_path_factory: pytest.TempPathFactory,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> Generator[GenotypeData, None, None]:
    root_path = tmp_path_factory.mktemp(
        "test_summary_variants_seen_as_denovo")
    gpf_instance = alla_gpf(root_path, genotype_storage_factory(root_path))
    ped_path1 = setup_pedigree(
        root_path / "study_1" / "in.ped",
        """
        familyId personId dadId	 momId	sex status role
        f1       m1       0      0      2   1      mom
        f1       d1       0      0      1   1      dad
        f1       p1       d1     m1     1   2      prb
        f1       s1       d1     m1     1   1      sib
        """)
    vcf_path1 = setup_vcf(
        root_path / "study_1" / "in.vcf.gz",
        """
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=chr1>
        #CHROM POS ID REF ALT  QUAL FILTER INFO FORMAT m1  d1  p1  s1
        chr1   1   .  A   T    .    .      .    GT     0/1 0/0 0/1 0/0
        chr1   2   .  A   T    .    .      .    GT     0/0 0/0 0/1 0/0
        chr1   3   .  A   T    .    .      .    GT     1/0 0/0 0/0 0/1
        chr1   4   .  A   T    .    .      .    GT     0/0 0/0 0/0 0/1
        chr1   5   .  A   T    .    .      .    GT     0/0 0/0 0/1 0/1
        chr1   6   .  A   T    .    .      .    GT     0/0 0/0 0/1 0/0
        chr1   7   .  A   T    .    .      .    GT     1/0 0/0 0/0 0/1
        chr1   8   .  A   T    .    .      .    GT     0/0 1/0 0/0 0/1
        chr1   9   .  A   T    .    .      .    GT     0/0 0/0 0/1 0/0
        """)
    study1 = vcf_study(
        root_path,
        "study_1", ped_path1, [vcf_path1],
        gpf_instance=gpf_instance)

    ped_path2 = setup_pedigree(
        root_path / "study_2" / "in.ped",
        """
        familyId personId dadId	 momId	sex status role
        f1       m1       0      0      2   1      mom
        f1       d1       0      0      1   1      dad
        f1       p1       d1     m1     1   2      prb
        f1       s1       d1     m1     1   1      sib
        """)
    vcf_path2 = setup_vcf(
        root_path / "study_2" / "in.vcf.gz",
        """
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=chr1>
        #CHROM POS ID REF ALT  QUAL FILTER INFO FORMAT m1  d1  p1  s1
        chr1   1   .  A   T    .    .      .    GT     0/1 0/0 0/1 0/0
        chr1   2   .  A   T    .    .      .    GT     0/0 0/0 0/1 0/0
        chr1   3   .  A   T    .    .      .    GT     1/0 0/0 0/0 0/1
        chr1   4   .  A   T    .    .      .    GT     0/0 0/0 0/0 0/1
        chr1   5   .  A   T    .    .      .    GT     0/1 0/0 0/1 0/0
        chr1   6   .  A   T    .    .      .    GT     0/0 1/0 0/1 0/0
        chr1   7   .  A   T    .    .      .    GT     0/0 0/0 0/0 0/1
        chr1   8   .  A   T    .    .      .    GT     0/0 0/0 0/0 0/1
        chr1   9   .  A   T    .    .      .    GT     0/1 0/0 0/0 0/1
        """)

    study2 = vcf_study(
        root_path,
        "study_2", ped_path2, [vcf_path2],
        gpf_instance=gpf_instance)

    yield setup_dataset(
        "ds1", gpf_instance, study1, study2,
        dataset_config_update=f"conf_dir: {root_path}",
    )
    gpf_instance.shutdown()


@pytest.mark.parametrize("region,seen_as_denovo", [
    (Region("chr1", 1, 1), False),
    (Region("chr1", 2, 2), True),
    (Region("chr1", 3, 3), False),
    (Region("chr1", 4, 4), True),
    (Region("chr1", 5, 5), True),
    (Region("chr1", 6, 6), True),
    (Region("chr1", 7, 7), True),
    (Region("chr1", 8, 8), True),
])
def test_summary_variants_seen_as_denovo_single_allele(
    region: Region,
    seen_as_denovo: bool,
    imported_dataset: GenotypeData,
) -> None:

    svs = list(imported_dataset.query_summary_variants(regions=[region]))
    assert len(svs) == 1
    assert len(svs[0].alt_alleles) == 1
    aa = svs[0].alleles[1]
    assert aa.get_attribute("seen_as_denovo") == seen_as_denovo


@pytest.mark.gs_inmemory
def test_dataset_summary_queries_preserve_study_summaries(
    imported_dataset: GenotypeData,
) -> None:
    regions = [Region("chr1", 9, 9)]
    study1, study2 = imported_dataset.studies

    def summary_attributes(study: GenotypeData) -> tuple[int, int, bool]:
        variant, = study.query_summary_variants(regions=regions)
        allele, = variant.alt_alleles
        return (
            allele.get_attribute("family_variants_count"),
            allele.get_attribute("seen_in_status"),
            allele.get_attribute("seen_as_denovo"),
        )

    affected = Status.affected.value
    unaffected = Status.unaffected.value

    first = summary_attributes(imported_dataset)
    second = summary_attributes(imported_dataset)
    study_summaries = summary_attributes(study1), summary_attributes(study2)

    assert first == second == (2, affected | unaffected, True)
    assert study_summaries == ((1, affected, True), (1, unaffected, False))
