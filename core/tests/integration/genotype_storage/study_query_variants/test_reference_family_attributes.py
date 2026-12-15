# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
import textwrap
from collections.abc import Callable

import pytest
from gain.genomic_resources.testing import setup_dae_transmitted, setup_pedigree
from gain.utils.regions import Region

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.studies.study import GenotypeData
from gpf.testing.foobar_import import foobar_gpf
from gpf.testing.import_helpers import dae_study


@pytest.fixture(scope="module")
def imported_study(
    tmp_path_factory: pytest.TempPathFactory,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> GenotypeData:
    root_path = tmp_path_factory.mktemp("test_reference_family_attributes")
    genotype_storage = genotype_storage_factory(root_path)
    gpf_instance = foobar_gpf(root_path, genotype_storage)
    ped_path = setup_pedigree(
        root_path / "study_data" / "in.ped",
        """
        familyId personId dadId	 momId	sex status role
        f1       m1       0      0      2   1      mom
        f1       d1       0      0      1   1      dad
        f1       p1       d1     m1     2   2      prb
        f1       s1       d1     m1     2   1      sib
        """)
    summary_path, _ = setup_dae_transmitted(
        root_path / "transmitted_data" / "in.tsv",
        textwrap.dedent("""
chr position variant   familyData all.nParCalled all.prcntParCalled all.nAltAlls all.altFreq
bar 10       sub(T->C) TOOMANY    1460           29.54              1            0.03
        """),  # ruff: ignore[line-too-long]
        textwrap.dedent("""
chr position variant   familyData
bar 10       sub(T->C) f1:0110/2112:0||63||67||0/99||56||57||98/0||0||0||0
        """),
    )
    return dae_study(
        root_path,
        "test_reference_family_attributes", ped_path, [summary_path],
        gpf_instance=gpf_instance,
        project_config_update={
            "input": {
                "dae": {
                    "include_reference_genotypes": True,
                },
            },
            "processing_config": {
                "include_reference": True,
            },
        })


@pytest.mark.gs_inmemory(reason="supported for inmemory storage")
@pytest.mark.gs_duckdb_parquet(reason="supported for schema2 duckdb parquet")
def test_reference_family_allele_keeps_read_counts(
    imported_study: GenotypeData,
) -> None:
    vs = list(imported_study.query_variants(
        regions=[Region("bar", 10, 10)], return_reference=True))

    assert len(vs) == 1
    v = vs[0]
    ref_read_counts = v.ref_allele.get_attribute("read_counts")
    assert ref_read_counts is not None
    assert len(v.family_alt_alleles) == 1
    assert ref_read_counts == \
        v.family_alt_alleles[0].get_attribute("read_counts")
