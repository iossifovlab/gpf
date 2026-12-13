# pylint: disable=W0621,C0114,C0116,W0212,W0613
import os
import pathlib
from collections.abc import Generator

import pytest
from gain.genomic_resources.testing import (
    setup_pedigree,
    setup_vcf,
)
from gain.utils.regions import Region

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.testing.import_helpers import vcf_study
from gpf.testing.t4c8_import import t4c8_gpf
from gpf.variants_loaders.parquet.loader import ParquetLoader

PEDIGREE = """
familyId personId dadId momId sex status role
f1.1     mom1     0     0     2   1      mom
f1.1     dad1     0     0     1   1      dad
f1.1     ch1      dad1  mom1  2   2      prb
f1.3     mom3     0     0     2   1      mom
f1.3     dad3     0     0     1   1      dad
f1.3     ch3      dad3  mom3  2   2      prb
"""

CHR1_0_FILES = sorted(
    f"region_bin=chr1_0/frequency_bin={fbin}/coding_bin={cbin}/"
    f"merged_region_bin_chr1_0_frequency_bin_{fbin}_coding_bin_{cbin}.parquet"
    for fbin, cbin in [(1, 0), (2, 0), (3, 0), (3, 1)]
)
CHR1_1_FILES = sorted(
    f"region_bin=chr1_1/frequency_bin={fbin}/coding_bin={cbin}/"
    f"merged_region_bin_chr1_1_frequency_bin_{fbin}_coding_bin_{cbin}.parquet"
    for fbin, cbin in [(1, 1), (2, 1)]
)


@pytest.fixture(scope="module")
def regions_instance(
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[GPFInstance, None, None]:
    root_path = tmp_path_factory.mktemp("parquet_loader_regions_instance")
    instance = t4c8_gpf(root_path)
    yield instance
    instance.shutdown()


@pytest.fixture(scope="module")
def nonpartitioned_study(regions_instance: GPFInstance) -> str:
    root_path = pathlib.Path(regions_instance.dae_dir)
    ped_path = setup_pedigree(
        root_path / "study_np" / "pedigree" / "in.ped", PEDIGREE)
    vcf_path = setup_vcf(
        root_path / "study_np" / "vcf" / "in.vcf.gz",
        """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##contig=<ID=chr1>
##contig=<ID=chr2>
##contig=<ID=chr3>
#CHROM POS  ID REF ALT QUAL FILTER INFO FORMAT mom1 dad1 ch1 mom3 dad3 ch3
chr1   54   .  T   C   .    .      .    GT     0/1  0/0  0/1 0/0  0/0  0/0
chr1   119  .  A   G,C .    .      .    GT     0/0  0/2  0/2 0/1  0/2  0/1
chr1   122  .  A   C   .    .      .    GT     0/0  1/0  0/0 0/0  0/0  0/0
        """)
    vcf_study(
        root_path,
        "study_np", ped_path, [vcf_path],
        gpf_instance=regions_instance,
        project_config_overwrite={"destination": {"storage_type": "schema2"}},
    )
    return f"{root_path}/work_dir/study_np"


@pytest.fixture(scope="module")
def partitioned_study(regions_instance: GPFInstance) -> str:
    root_path = pathlib.Path(regions_instance.dae_dir)
    ped_path = setup_pedigree(
        root_path / "study_pt" / "pedigree" / "in.ped", PEDIGREE)
    vcf_path = setup_vcf(
        root_path / "study_pt" / "vcf" / "in.vcf.gz",
        """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##contig=<ID=chr1>
##contig=<ID=chr2>
##contig=<ID=chr3>
#CHROM POS  ID REF ALT  QUAL FILTER INFO FORMAT mom1 dad1 ch1 mom3 dad3 ch3
chr1   4    .  T   G,TA .    .      .    GT     0/1  0/1  0/0 0/1  0/2  0/2
chr1   54   .  T   C    .    .      .    GT     0/1  0/1  0/1 0/1  0/0  0/1
chr1   90   .  G   C,GA .    .      .    GT     0/1  0/2  0/2 0/1  0/2  0/1
chr1   100  .  T   G,TA .    .      .    GT     0/1  0/1  0/0 0/2  0/2  0/0
chr1   119  .  A   G,C  .    .      .    GT     0/0  0/2  0/2 0/1  0/2  0/1
chr1   122  .  A   C,AC .    .      .    GT     0/1  0/1  0/1 0/2  0/2  0/2
        """)
    project_config_update = {
        "partition_description": {
            "region_bin": {
                "chromosomes": ["chr1"],
                "region_length": 100,
            },
            "frequency_bin": {
                "rare_boundary": 25.0,
            },
            "coding_bin": {
                "coding_effect_types": [
                    "frame-shift",
                    "noStart",
                    "missense",
                    "synonymous",
                ],
            },
            "family_bin": {
                "family_bin_size": 2,
            },
        },
    }
    vcf_study(
        root_path,
        "study_pt", ped_path, [vcf_path],
        gpf_instance=regions_instance,
        project_config_update=project_config_update,
        project_config_overwrite={"destination": {"storage_type": "schema2"}},
    )
    return f"{root_path}/work_dir/study_pt"


def _relative_filenames(loader: ParquetLoader, study_path: str) -> list[str]:
    summary_dir = os.path.join(study_path, "summary")
    return [
        os.path.relpath(filename, summary_dir)
        for filename in loader.filenames
    ]


def _positions(loader: ParquetLoader) -> list[int]:
    return [sv.position for sv, _ in loader.full_variants_iterator()]


def test_partitioned_without_regions_reads_every_summary_file(
    regions_instance: GPFInstance,
    partitioned_study: str,
) -> None:
    loader = ParquetLoader(
        partitioned_study, genome=regions_instance.reference_genome)

    full_variants = list(loader.full_variants_iterator())

    assert _relative_filenames(loader, partitioned_study) == sorted(
        CHR1_0_FILES + CHR1_1_FILES)
    assert loader.regions == [None]
    assert [sv.position for sv, _ in full_variants] == [
        4, 54, 90, 100, 119, 122]
    assert [len(fvs) for _, fvs in full_variants] == [2] * 6


def test_nonpartitioned_without_regions_reads_the_summary_file(
    regions_instance: GPFInstance,
    nonpartitioned_study: str,
) -> None:
    loader = ParquetLoader(
        nonpartitioned_study, genome=regions_instance.reference_genome)

    full_variants = list(loader.full_variants_iterator())

    assert _relative_filenames(loader, nonpartitioned_study) == [
        "merged.parquet"]
    assert loader.regions == [None]
    assert [sv.position for sv, _ in full_variants] == [54, 119, 122]


@pytest.mark.parametrize(
    "regions, expected_files, expected_positions", [
        pytest.param(
            [Region("chr1", 1, 50)], CHR1_0_FILES, [4],
            id="one_region_first_bin"),
        pytest.param(
            [Region("chr1", 150, 200)], CHR1_1_FILES, [],
            id="one_region_second_bin"),
        pytest.param(
            [Region("chr1", 1, 50), Region("chr1", 50, 80)],
            CHR1_0_FILES, [4, 54],
            id="two_regions_same_bin_share_files"),
        pytest.param(
            [Region("chr1", 1, 50), Region("chr1", 150, 200)],
            sorted(CHR1_0_FILES + CHR1_1_FILES), [4],
            id="two_regions_two_bins"),
        pytest.param(
            [Region("chr1", 110, 130), Region("chr1", 1, 50),
             Region("chr1", 50, 80)],
            CHR1_1_FILES + CHR1_0_FILES, [119, 122, 4, 54],
            id="reverse_bin_order_with_shared_files"),
    ],
)
def test_partitioned_regions_select_region_bin_files(
    regions_instance: GPFInstance,
    partitioned_study: str,
    regions: list[Region],
    expected_files: list[str],
    expected_positions: list[int],
) -> None:
    loader = ParquetLoader(
        partitioned_study,
        genome=regions_instance.reference_genome,
        regions=regions,
    )

    assert _relative_filenames(loader, partitioned_study) == expected_files
    assert loader.regions == regions
    assert _positions(loader) == expected_positions


@pytest.mark.parametrize(
    "regions, expected_files, expected_positions", [
        pytest.param(
            [Region("chr1", 1, 60)], ["merged.parquet"], [54],
            id="one_region"),
        pytest.param(
            [Region("chr1", 1, 60), Region("chr1", 100, 130)],
            ["merged.parquet"], [54, 119, 122],
            id="two_regions_share_the_file"),
    ],
)
def test_nonpartitioned_regions_list_each_file_once(
    regions_instance: GPFInstance,
    nonpartitioned_study: str,
    regions: list[Region],
    expected_files: list[str],
    expected_positions: list[int],
) -> None:
    loader = ParquetLoader(
        nonpartitioned_study,
        genome=regions_instance.reference_genome,
        regions=regions,
    )

    assert _relative_filenames(loader, nonpartitioned_study) == (
        expected_files)
    assert loader.regions == regions
    assert _positions(loader) == expected_positions


@pytest.mark.parametrize("study_fixture", [
    "partitioned_study", "nonpartitioned_study",
])
def test_empty_regions_give_no_files_and_no_variants(
    regions_instance: GPFInstance,
    request: pytest.FixtureRequest,
    study_fixture: str,
) -> None:
    study_path = request.getfixturevalue(study_fixture)

    loader = ParquetLoader(
        study_path,
        genome=regions_instance.reference_genome,
        regions=[],
    )

    assert loader.filenames == []
    assert len(loader.regions) == 0
    assert _positions(loader) == []


@pytest.mark.parametrize("regions, expected_positions", [
    ([Region("chr2", 1, 50)], []),
    ([Region("chr2", 1, 50), Region("chr1", 1, 89)], [4, 54]),
])
def test_partitioned_regions_skip_unknown_contigs(
    regions_instance: GPFInstance,
    partitioned_study: str,
    regions: list[Region],
    expected_positions: list[int],
) -> None:
    loader = ParquetLoader(
        partitioned_study,
        genome=regions_instance.reference_genome,
        regions=regions,
    )

    positions = _positions(loader)

    assert positions == expected_positions


def test_nonpartitioned_region_outside_contigs_is_kept(
    regions_instance: GPFInstance,
    nonpartitioned_study: str,
) -> None:
    regions = [Region("chr2", 1, 60)]

    loader = ParquetLoader(
        nonpartitioned_study,
        genome=regions_instance.reference_genome,
        regions=regions,
    )

    assert _relative_filenames(loader, nonpartitioned_study) == [
        "merged.parquet"]
    assert loader.regions == regions
    assert _positions(loader) == []


@pytest.mark.parametrize("study_fixture, expected_files", [
    ("partitioned_study", CHR1_1_FILES),
    ("nonpartitioned_study", ["merged.parquet"]),
])
def test_mixed_hla_selection_lists_only_known_region_files(
    regions_instance: GPFInstance,
    request: pytest.FixtureRequest,
    study_fixture: str,
    expected_files: list[str],
) -> None:
    study_path = request.getfixturevalue(study_fixture)

    loader = ParquetLoader(
        study_path,
        genome=regions_instance.reference_genome,
        regions=[Region("HLA", 1, 60), Region("chr1", 110, 130)],
    )

    assert _relative_filenames(loader, study_path) == expected_files
    assert loader.regions == [Region("chr1", 110, 130)]
    assert _positions(loader) == [119, 122]


@pytest.mark.parametrize("study_fixture", [
    "partitioned_study", "nonpartitioned_study",
])
def test_hla_region_contributes_no_files(
    regions_instance: GPFInstance,
    request: pytest.FixtureRequest,
    study_fixture: str,
) -> None:
    study_path = request.getfixturevalue(study_fixture)

    loader = ParquetLoader(
        study_path,
        genome=regions_instance.reference_genome,
        regions=[Region("HLA", 1, 50)],
    )

    assert loader.filenames == []
    assert not loader.regions
    assert _positions(loader) == []


def test_fetch_resets_regions_but_not_filenames(
    regions_instance: GPFInstance,
    partitioned_study: str,
) -> None:
    loader = ParquetLoader(
        partitioned_study,
        genome=regions_instance.reference_genome,
        regions=[Region("chr1", 1, 50)],
    )

    positions = [
        sv.position
        for sv in loader.fetch_summary_variants(Region("chr1", 100, 130))
    ]

    assert positions == [100, 119, 122]
    assert loader.regions == [Region("chr1", 100, 130)]
    assert _relative_filenames(loader, partitioned_study) == CHR1_0_FILES
