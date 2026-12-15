# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
from collections.abc import Callable
from typing import Any

import pytest
from gain.genomic_resources.testing import (
    setup_pedigree,
    setup_vcf,
)

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.studies.study import GenotypeData
from gpf.testing.foobar_import import foobar_gpf
from gpf.testing.import_helpers import vcf_study


@pytest.fixture(
    scope="module",
    params=[
        (False, False),
        (False, True),
        (True, False),
        (True, True),
    ],
    ids=[
        "no_reference-no_bins",
        "no_reference-frequency_bins",
        "reference-no_bins",
        "reference-frequency_bins",
    ],
)
def imported_study(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> GenotypeData:
    include_reference, frequency_bins = request.param
    root_path = tmp_path_factory.mktemp("test_denovo_reference_alt_only")
    genotype_storage = genotype_storage_factory(root_path)
    gpf_instance = foobar_gpf(root_path, genotype_storage)
    ped_path = setup_pedigree(
        root_path / "vcf_data" / "in.ped",
        """
        familyId personId dadId momId sex status role
        f1       mom      0     0     2   1      mom
        f1       dad      0     0     1   1      dad
        f1       ch1      dad   mom   2   2      prb
        """)
    vcf_path = setup_vcf(
        root_path / "vcf_data" / "in.vcf.gz",
        """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##contig=<ID=bar>
#CHROM POS ID REF ALT QUAL FILTER INFO FORMAT mom dad ch1
bar    8   .  A   T   .    .      .    GT     1/1 1/1 0/1
        """)
    project_config_update: dict[str, Any] = {
        "input": {
            "vcf": {
                "denovo_mode": "denovo",
            },
        },
        "processing_config": {
            "include_reference": include_reference,
        },
    }
    if frequency_bins:
        project_config_update["partition_description"] = {
            "frequency_bin": {
                "rare_boundary": 5,
            },
        }

    return vcf_study(
        root_path,
        f"test_denovo_reference_alt_only_{genotype_storage.storage_id}",
        pathlib.Path(ped_path),
        [pathlib.Path(vcf_path)],
        gpf_instance=gpf_instance,
        project_config_update=project_config_update,
    )


@pytest.mark.gs_inmemory(reason="supported for inmemory storage")
@pytest.mark.gs_duckdb_parquet(reason="supported for schema2 duckdb parquet")
def test_denovo_query_finds_denovo_reference(
    imported_study: GenotypeData,
) -> None:
    vs = list(imported_study.query_variants(
        inheritance="denovo", return_reference=True))

    assert len(vs) == 1
    assert vs[0].matched_alleles_indexes == [0]
