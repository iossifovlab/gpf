# pylint: disable=W0621,C0114,C0116,W0212,W0613
import textwrap
from pathlib import Path

import numpy as np
import pytest
from gain.genomic_resources.testing import setup_dae_transmitted
from gain.utils.regions import Region

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.parquet.partition_descriptor import PartitionDescriptor
from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.testing import build_families_data
from gpf.testing.foobar_import import foobar_gpf
from gpf.utils.variant_utils import mat2str
from gpf.variants_loaders.dae.loader import DaeTransmittedLoader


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


@pytest.fixture(scope="session")
def summary_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root_path = tmp_path_factory.mktemp("test_dae_loader_data")
    summary_data, _toomany_data = setup_dae_transmitted(
        root_path,
        textwrap.dedent("""
chr position variant   familyData all.nParCalled all.prcntParCalled all.nAltAlls all.altFreq
foo 10       sub(T->G) TOOMANY    1400           27.03              13           0.49
bar 10       sub(T->C) TOOMANY    1460           29.54              1            0.03
bar 11       sub(A->G) TOOMANY    300            6.07               588          98.00
        """),  # ruff: ignore[line-too-long]
        textwrap.dedent("""
chr position variant   familyData
foo 10       sub(T->G) f1:0000/2222:0||0||0||0/71||38||36||29/0||0||0||0
bar 10       sub(T->C) f1:0110/2112:0||63||67||0/99||56||57||98/0||0||0||0
bar 11       sub(A->G) f1:1121/1101:38||4||83||25/16||23||0||16/0||0||0||0;f2:211/011:13||5||5/0||13||17/0||0||0
        """)  # ruff: ignore[missing-trailing-comma, line-too-long]
    )
    return summary_data


@pytest.fixture(scope="session")
def summary_data_with_prefix(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root_path = tmp_path_factory.mktemp("test_dae_loader_data")
    summary_data, _toomany_data = setup_dae_transmitted(
        root_path,
        textwrap.dedent("""
chr    position variant   familyData all.nParCalled all.prcntParCalled all.nAltAlls all.altFreq
chrfoo 10       sub(T->G) TOOMANY    1400           27.03              13           0.49
chrbar 10       sub(T->C) TOOMANY    1460           29.54              1            0.03
chrbar 11       sub(A->G) TOOMANY    300            6.07               588          98.00
        """),  # ruff: ignore[line-too-long]
        textwrap.dedent("""
chr    position variant   familyData
chrfoo 10       sub(T->G) f1:0000/2222:0||0||0||0/71||38||36||29/0||0||0||0
chrbar 10       sub(T->C) f1:0110/2112:0||63||67||0/99||56||57||98/0||0||0||0
chrbar 11       sub(A->G) f1:1121/1101:38||4||83||25/16||23||0||16/0||0||0||0;f2:211/011:13||5||5/0||13||17/0||0||0
        """)  # ruff: ignore[missing-trailing-comma, line-too-long]
    )
    return summary_data


@pytest.fixture
def chrom_mapping_del(
    tmp_path: Path,
) -> Path:
    mapping_path = tmp_path / "chrom_mapping.txt"
    with open(mapping_path, "w") as f:
        f.write("chrfoo\tfoo\n")
        f.write("chrbar\tbar\n")
    return mapping_path


@pytest.fixture
def chrom_mapping_add(
    tmp_path: Path,
) -> Path:
    mapping_path = tmp_path / "chrom_mapping.txt"
    with open(mapping_path, "w") as f:
        f.write("foo\tchrfoo\n")
        f.write("bar\tchrbar\n")
    return mapping_path


@pytest.fixture(scope="session")
def dae_transmitted(
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
    summary_data: Path,
) -> DaeTransmittedLoader:
    return DaeTransmittedLoader(
        families_data,
        str(summary_data),
        genome=gpf_instance.reference_genome,
        regions=None,
    )


def test_dae_transmitted_loader_simple(
    dae_transmitted: DaeTransmittedLoader,
) -> None:
    read_counts = None
    for fv in dae_transmitted.family_variants_iterator():
        assert fv.gt is not None
        print(fv, mat2str(fv.best_state), mat2str(fv.gt))
        for fa in fv.alt_alleles:
            read_counts = fa.get_attribute("read_counts")
            assert read_counts is not None
    assert np.all(
        read_counts == "13 5 5/0 13 17/0 0 0")


def test_chromosomes_have_adjusted_chrom(
    gpf_instance: GPFInstance, families_data: FamiliesData,
    summary_data_with_prefix: Path,
) -> None:
    variants_loader = DaeTransmittedLoader(
        families_data,
        str(summary_data_with_prefix),
        genome=gpf_instance.reference_genome,
        params={"del_chrom_prefix": "chr"},
        regions=None,
    )

    assert set(variants_loader.chromosomes) == {"foo", "bar"}


def test_variants_have_adjusted_chrom(
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
    summary_data_with_prefix: Path,
) -> None:
    variants_loader = DaeTransmittedLoader(
        families_data,
        str(summary_data_with_prefix),
        genome=gpf_instance.reference_genome,
        params={"del_chrom_prefix": "chr"},
        regions=None,
    )

    variants = list(variants_loader.full_variants_iterator())
    assert len(variants) > 0
    for summary_variant, _ in variants:
        assert summary_variant.chromosome in {"foo", "bar"}


def test_variants_have_adjusted_chrom_with_chrom_mapping(
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
    summary_data_with_prefix: Path,
    chrom_mapping_del: Path,
) -> None:
    variants_loader = DaeTransmittedLoader(
        families_data,
        str(summary_data_with_prefix),
        genome=gpf_instance.reference_genome,
        params={"chrom_mapping": str(chrom_mapping_del)},
        regions=None,
    )

    variants = list(variants_loader.full_variants_iterator())
    assert len(variants) > 0
    for summary_variant, _ in variants:
        assert summary_variant.chromosome in {"foo", "bar"}


def test_reset_regions_with_adjusted_chrom(
    gpf_instance: GPFInstance, families_data: FamiliesData,
    summary_data_with_prefix: Path,
) -> None:
    variants_loader = DaeTransmittedLoader(
        families_data,
        str(summary_data_with_prefix),
        genome=gpf_instance.reference_genome,
        params={"del_chrom_prefix": "chr"},
        regions=None,
    )

    regions = [Region.from_str("bar:10-11")]

    variants_loader.reset_regions(regions)

    variants = list(variants_loader.full_variants_iterator())
    assert len(variants) == 2
    unique_chroms = np.unique([sv.chromosome for sv, _ in variants])
    assert unique_chroms is not None
    assert (unique_chroms == ["bar"]).all()


def test_reset_regions_with_chrom_map(
    gpf_instance: GPFInstance, families_data: FamiliesData,
    summary_data_with_prefix: Path,
    chrom_mapping_del: Path,
) -> None:
    variants_loader = DaeTransmittedLoader(
        families_data,
        str(summary_data_with_prefix),
        genome=gpf_instance.reference_genome,
        params={"chrom_mapping": str(chrom_mapping_del)},
        regions=None,
    )

    regions = [Region.from_str("bar:10-11")]

    variants_loader.reset_regions(regions)

    variants = list(variants_loader.full_variants_iterator())
    assert len(variants) == 2
    unique_chroms = np.unique([sv.chromosome for sv, _ in variants])
    assert unique_chroms is not None
    assert (unique_chroms == ["bar"]).all()


def test_end_position(
    gpf_instance: GPFInstance, families_data: FamiliesData, summary_data: Path,
) -> None:
    variants_loader = DaeTransmittedLoader(
        families_data,
        str(summary_data),
        genome=gpf_instance.reference_genome,
        params={"add_chrom_prefix": "chr"},
        regions=None,
    )
    variants = list(variants_loader.full_variants_iterator())
    for sv, _fvs in variants:
        assert sv.position is not None
        assert sv.end_position is not None
        assert sv.position == sv.end_position


def test_reference_allele_freq_is_a_percent(
    dae_transmitted: DaeTransmittedLoader,
) -> None:
    sv, = dae_transmitted.fetch_summary_variants(
        region=Region("foo", 10, 10))

    assert sv.alleles[0].get_attribute("af_allele_freq") == \
        pytest.approx(100.0 * 2787 / 2800)
    assert sv.alleles[1].get_attribute("af_allele_freq") == \
        pytest.approx(0.49)


def test_common_reference_allele_goes_to_common_frequency_bin(
    dae_transmitted: DaeTransmittedLoader,
) -> None:
    sv, = dae_transmitted.fetch_summary_variants(
        region=Region("foo", 10, 10))
    partition_descriptor = PartitionDescriptor(rare_boundary=5)

    partition = partition_descriptor.summary_partition(
        sv.alleles[0], seen_as_denovo=False)

    assert ("frequency_bin", "3") in partition


@pytest.mark.parametrize(
    "region, expected", [
        (None, 3),
        (Region("foo", 10, 10), 1),
        (Region("bar", 10, 10), 1),
        (Region("bar", 10, 11), 2),
    ],
)
def test_fetch_variants(
    dae_transmitted: DaeTransmittedLoader,
    region: Region | None,
    expected: int,
) -> None:
    variants = list(dae_transmitted.fetch(region=region))
    assert len(variants) == expected


@pytest.mark.parametrize(
    "region, expected", [
        (None, 3),
        (Region("foo", 10, 10), 1),
        (Region("bar", 10, 10), 1),
        (Region("bar", 10, 11), 2),
    ],
)
def test_fetch_summary_variants(
    dae_transmitted: DaeTransmittedLoader,
    region: Region | None,
    expected: int,
) -> None:
    variants = list(dae_transmitted.fetch_summary_variants(region=region))
    assert len(variants) == expected


@pytest.mark.parametrize(
    "region, expected", [
        (None, 4),
        (Region("foo", 10, 10), 1),
        (Region("bar", 10, 10), 1),
        (Region("bar", 10, 11), 3),
    ],
)
def test_fetch_family_variants(
    dae_transmitted: DaeTransmittedLoader,
    region: Region | None,
    expected: int,
) -> None:
    variants = list(dae_transmitted.fetch_family_variants(region=region))
    assert len(variants) == expected


@pytest.mark.parametrize(
    "region, expected", [
        (None, 4),
        (Region("foo", 10, 10), 1),
        (Region("bar", 10, 10), 1),
        (Region("bar", 10, 11), 3),
    ],
)
def test_fetch_family_variants_with_chrom_mapping(
    gpf_instance: GPFInstance,
    families_data: FamiliesData,
    summary_data_with_prefix: Path,
    chrom_mapping_del: Path,
    region: Region | None,
    expected: int,
) -> None:
    variants_loader = DaeTransmittedLoader(
        families_data,
        str(summary_data_with_prefix),
        genome=gpf_instance.reference_genome,
        params={"chrom_mapping": str(chrom_mapping_del)},
        regions=None,
    )

    variants = list(variants_loader.fetch_family_variants(region=region))
    assert len(variants) == expected
