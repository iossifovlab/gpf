# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
from typing import Any

import pytest
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.genomic_resources.testing import (
    setup_genome,
    setup_pedigree,
    setup_vcf,
)

from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants_loaders.vcf.loader import SingleVcfLoader

VCF_CHR2_ONLY = """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##contig=<ID=chr1>
##contig=<ID=chr2>
#CHROM POS ID REF ALT  QUAL FILTER INFO FORMAT m1  d1  p1
chr2   1   .  A   T    .    .      .    GT     0/1 0/0 0/1
chr2   2   .  A   T    .    .      .    GT     0/0 0/0 0/1
"""

VCF_CHR1_ONLY = """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##contig=<ID=chr1>
##contig=<ID=chr2>
#CHROM POS ID REF ALT  QUAL FILTER INFO FORMAT m2  d2  p2
chr1   1   .  A   T    .    .      .    GT     0/1 0/0 0/1
"""


@pytest.fixture
def genome(tmp_path: pathlib.Path) -> ReferenceGenome:
    return setup_genome(
        tmp_path / "genome" / "allChr.fa",
        f"""
        >chr1
        {25 * "ACGT"}
        >chr2
        {25 * "ACGT"}
        """,
    )


@pytest.fixture
def families(tmp_path: pathlib.Path) -> FamiliesData:
    ped_path = setup_pedigree(
        tmp_path / "study" / "in.ped",
        """
        familyId personId dadId	 momId	sex status role
        f1       m1       0      0      2   1      mom
        f1       d1       0      0      1   1      dad
        f1       p1       d1     m1     1   2      prb
        f2       m2       0      0      2   1      mom
        f2       d2       0      0      1   1      dad
        f2       p2       d2     m2     1   2      prb
        """)
    return FamiliesLoader(str(ped_path)).load()


def _build_loader(
    families: FamiliesData,
    genome: ReferenceGenome,
    vcf_paths: list[pathlib.Path],
    **params: Any,
) -> SingleVcfLoader:
    return SingleVcfLoader(
        families,
        [str(p) for p in vcf_paths],
        genome,
        params={
            "vcf_include_reference_genotypes": True,
            "vcf_include_unknown_family_genotypes": True,
            "vcf_include_unknown_person_genotypes": True,
            **params,
        },
    )


def test_tbi_index_lists_only_contigs_with_records(
    tmp_path: pathlib.Path,
    families: FamiliesData,
    genome: ReferenceGenome,
) -> None:
    vcf_path = setup_vcf(tmp_path / "study" / "in.vcf.gz", VCF_CHR2_ONLY)
    assert pathlib.Path(f"{vcf_path}.tbi").exists()

    loader = _build_loader(families, genome, [vcf_path])

    assert loader.chromosomes == ["chr2"]


def test_csi_index_lists_only_contigs_with_records(
    tmp_path: pathlib.Path,
    families: FamiliesData,
    genome: ReferenceGenome,
) -> None:
    vcf_path = setup_vcf(
        tmp_path / "study" / "in.vcf.gz", VCF_CHR2_ONLY, csi=True)
    assert pathlib.Path(f"{vcf_path}.csi").exists()
    assert not pathlib.Path(f"{vcf_path}.tbi").exists()

    loader = _build_loader(families, genome, [vcf_path])

    assert loader.chromosomes == ["chr2"]


def test_plain_vcf_lists_each_header_contig(
    tmp_path: pathlib.Path,
    families: FamiliesData,
    genome: ReferenceGenome,
) -> None:
    vcf_path = setup_vcf(tmp_path / "study" / "in.vcf", VCF_CHR2_ONLY)

    loader = _build_loader(families, genome, [vcf_path])

    assert loader.chromosomes == ["chr1", "chr2"]


def test_gz_vcf_without_index_lists_each_header_contig(
    tmp_path: pathlib.Path,
    families: FamiliesData,
    genome: ReferenceGenome,
) -> None:
    vcf_path = setup_vcf(tmp_path / "study" / "in.vcf.gz", VCF_CHR2_ONLY)
    pathlib.Path(f"{vcf_path}.tbi").unlink()

    loader = _build_loader(families, genome, [vcf_path])

    assert loader.chromosomes == ["chr1", "chr2"]


def test_add_chrom_prefix_is_applied_to_index_contigs(
    tmp_path: pathlib.Path,
    families: FamiliesData,
    genome: ReferenceGenome,
) -> None:
    vcf_path = setup_vcf(tmp_path / "study" / "in.vcf.gz", VCF_CHR2_ONLY)

    loader = _build_loader(
        families, genome, [vcf_path], add_chrom_prefix="X")

    assert loader.chromosomes == ["Xchr2"]


def test_broken_tbi_index_falls_back_to_header_contigs(
    tmp_path: pathlib.Path,
    families: FamiliesData,
    genome: ReferenceGenome,
) -> None:
    vcf_path = setup_vcf(tmp_path / "study" / "in.vcf.gz", VCF_CHR2_ONLY)
    loader = _build_loader(families, genome, [vcf_path])
    pathlib.Path(f"{vcf_path}.tbi").write_bytes(b"not an index")

    assert loader.chromosomes == ["chr1", "chr2"]


def test_tbi_index_is_preferred_over_csi_index(
    tmp_path: pathlib.Path,
    families: FamiliesData,
    genome: ReferenceGenome,
) -> None:
    vcf_path = setup_vcf(
        tmp_path / "study" / "in.vcf.gz", VCF_CHR2_ONLY, csi=True)
    loader = _build_loader(families, genome, [vcf_path])
    # A broken .tbi next to a valid .csi: the property opens the .tbi,
    # pysam fails, and the header contigs come back.
    pathlib.Path(f"{vcf_path}.tbi").write_bytes(b"not an index")

    assert loader.chromosomes == ["chr1", "chr2"]


def test_only_the_first_file_is_read(
    tmp_path: pathlib.Path,
    families: FamiliesData,
    genome: ReferenceGenome,
) -> None:
    first = setup_vcf(tmp_path / "study" / "in_1.vcf.gz", VCF_CHR2_ONLY)
    second = setup_vcf(tmp_path / "study" / "in_2.vcf.gz", VCF_CHR1_ONLY)

    loader = _build_loader(families, genome, [first, second])

    assert loader.chromosomes == ["chr2"]
