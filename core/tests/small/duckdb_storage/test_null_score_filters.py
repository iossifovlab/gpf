# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
import textwrap
from collections.abc import Iterator

import pytest
from gain.genomic_resources.repository_ids import GR_CONF_FILE_NAME
from gain.genomic_resources.testing import (
    convert_to_tab_separated,
    setup_directories,
    setup_pedigree,
    setup_vcf,
)

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.genotype_storage.genotype_storage_registry import (
    get_genotype_storage_factory,
)
from gpf.inmemory_storage.inmemory_genotype_storage import (
    InmemoryGenotypeStorage,
)
from gpf.studies.study import GenotypeData
from gpf.testing.alla_import import alla_gpf
from gpf.testing.import_helpers import vcf_study


@pytest.fixture(params=["inmemory", "duckdb_parquet"])
def storage(
    tmp_path: pathlib.Path, request: pytest.FixtureRequest,
) -> GenotypeStorage:
    if request.param == "duckdb_parquet":
        return get_genotype_storage_factory("duckdb_parquet")({
            "id": "parquet",
            "storage_type": "duckdb_parquet",
            "base_dir": str(tmp_path / "storage"),
        })
    return InmemoryGenotypeStorage({
        "id": "inmemory",
        "storage_type": "inmemory",
        "dir": str(tmp_path / "storage"),
    })


@pytest.fixture
def study_with_nan_score(
    tmp_path: pathlib.Path,
    storage: GenotypeStorage,
) -> Iterator[GenotypeData]:
    """Score the alleles at chr1:1-4 with 0.1, NaN, NA and 0.4."""
    setup_directories(
        tmp_path / "alla_gpf", {
            "allele_score": {
                GR_CONF_FILE_NAME: textwrap.dedent("""
                    type: allele_score
                    allele_score_mode: alleles
                    table:
                      filename: data.txt
                      reference:
                        name: reference
                      alternative:
                        name: alternative
                    scores:
                    - id: freq
                      type: float
                      desc: ""
                      name: freq
                """),
                "data.txt": convert_to_tab_separated("""
                    chrom  pos_begin  reference  alternative freq
                    chr1   1          A          C           0.1
                    chr1   2          A          C           NaN
                    chr1   3          A          C           NA
                    chr1   4          A          C           0.4
                """),
            },
        })
    setup_directories(
        tmp_path / "gpf_instance", {
            "gpf_instance.yaml": textwrap.dedent("""
                instance_id: "test_instance"
                annotation:
                  conf_file: 'annotation.yaml'
            """),
            "annotation.yaml": textwrap.dedent("""
                - allele_score:
                    resource_id: allele_score
            """),
        },
    )
    gpf_instance = alla_gpf(tmp_path, storage)
    ped_path = setup_pedigree(
        tmp_path / "vcf_data" / "in.ped",
        """
        familyId  personId  dadId  momId  sex  status  role
        f1        mom1      0      0      2    1       mom
        f1        dad1      0      0      1    1       dad
        f1        ch1       dad1   mom1   2    2       prb
        """)
    vcf_path = setup_vcf(
        tmp_path / "vcf_data" / "in.vcf.gz",
        """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
#CHROM POS ID REF ALT QUAL FILTER INFO FORMAT mom1 dad1 ch1
chr1   1   .  A   C   .    .      .    GT     0/0  0/1  0/1
chr1   2   .  A   C   .    .      .    GT     0/0  0/1  0/1
chr1   3   .  A   C   .    .      .    GT     0/0  0/1  0/1
chr1   4   .  A   C   .    .      .    GT     0/0  0/1  0/1
        """)
    yield vcf_study(
        tmp_path, "nan_score", pathlib.Path(ped_path),
        [pathlib.Path(vcf_path)], gpf_instance=gpf_instance)
    gpf_instance.shutdown()


@pytest.mark.parametrize(("ranges", "positions"), [
    ((None, None), [1, 4]),
    ((None, 1.0), [1, 4]),
    ((0.0, None), [1, 4]),
])
def test_nan_score_counts_as_null_in_a_real_attribute_filter(
    study_with_nan_score: GenotypeData,
    ranges: tuple[float | None, float | None],
    positions: list[int],
) -> None:
    variants = study_with_nan_score.query_variants(
        real_attr_filter=[("freq", ranges)])

    assert sorted(v.position for v in variants) == positions


def test_nan_score_counts_as_null_in_a_summary_query(
    study_with_nan_score: GenotypeData,
) -> None:
    variants = study_with_nan_score.query_summary_variants(
        real_attr_filter=[("freq", (None, None))])

    assert sorted(v.position for v in variants) == [1, 4]
