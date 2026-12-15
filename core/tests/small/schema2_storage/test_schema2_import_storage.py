# pylint: disable=W0621,C0114,C0116,W0212,W0613
from collections.abc import Generator
from typing import Any

import pyarrow.parquet as pq
import pytest
from gain.genomic_resources.testing import setup_pedigree, setup_vcf

from gpf.schema2_storage.schema2_import_storage import (
    Schema2DatasetLayout,
    create_schema2_dataset_layout,
)
from gpf.testing.acgt_import import acgt_gpf
from gpf.testing.import_helpers import vcf_study


def _import_study(
    tmp_path_factory: pytest.TempPathFactory,
    project_config_update: dict[str, Any] | None = None,
) -> Generator[Schema2DatasetLayout, None, None]:
    root_path = tmp_path_factory.mktemp("import_data")
    gpf_instance = acgt_gpf(root_path)
    ped_path = setup_pedigree(
        root_path / "study" / "pedigree" / "in.ped",
        """
familyId personId dadId momId sex status role
f1.1     mom1     0     0     2   1      mom
f1.1     dad1     0     0     1   1      dad
f1.1     ch1      dad1  mom1  2   2      prb
        """)
    vcf_path = setup_vcf(
        root_path / "study" / "vcf" / "in.vcf.gz",
        """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##contig=<ID=chr1>
##contig=<ID=chr2>
##contig=<ID=chr3>
#CHROM POS  ID REF ALT QUAL FILTER INFO FORMAT mom1 dad1 ch1
chr1   1    .  A   G,TA .    .      .    GT     0/1  0/1  0/0
chr2   1    .  A   G,TA .    .      .    GT     0/1  0/1  0/0
chr3   1    .  A   G,TA .    .      .    GT     0/1  0/1  0/0
        """)
    vcf_study(
        root_path,
        "study", ped_path, [vcf_path],
        gpf_instance=gpf_instance,
        project_config_update=project_config_update,
        project_config_overwrite={"destination": {"storage_type": "schema2"}},
    )
    yield create_schema2_dataset_layout(f"{root_path}/work_dir/study")
    gpf_instance.shutdown()


@pytest.fixture(scope="module")
def import_data(
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[Schema2DatasetLayout, None, None]:
    yield from _import_study(tmp_path_factory)


@pytest.fixture(scope="module")
def import_data_with_reference(
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[Schema2DatasetLayout, None, None]:
    yield from _import_study(
        tmp_path_factory,
        {"processing_config": {"include_reference": True}},
    )


def _read_meta(layout: Schema2DatasetLayout) -> dict[str, str]:
    meta_file = pq.ParquetFile(layout.meta)
    meta = {row["key"]: row["value"]
            for row in meta_file.read().to_pylist()}
    meta_file.close()
    return meta


def test_schema2_import_metadata(import_data: Schema2DatasetLayout) -> None:
    meta_file = pq.ParquetFile(import_data.meta)
    meta = {row["key"]: row["value"]
            for row in meta_file.read().to_pylist()}
    meta_file.close()

    assert "contigs" in meta
    assert meta["contigs"].split(",") == ["chr1=100", "chr2=100", "chr3=100"]
    assert "reference_genome" in meta
    assert meta["reference_genome"] == "genome"
    assert "gene_models" in meta
    assert meta["gene_models"] == "empty_gene_models"


def test_schema2_import_metadata_records_include_reference(
    import_data_with_reference: Schema2DatasetLayout,
) -> None:
    meta = _read_meta(import_data_with_reference)

    assert meta["include_reference"] == "True"


def test_schema2_import_metadata_records_no_include_reference(
    import_data: Schema2DatasetLayout,
) -> None:
    meta = _read_meta(import_data)

    assert meta["include_reference"] == "False"
