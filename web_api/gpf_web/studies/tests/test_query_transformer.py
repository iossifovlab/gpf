# pylint: disable=W0621,C0114,C0116,W0212,W0613
from collections.abc import Iterator
from pathlib import Path

import pytest
from gain.genomic_resources.testing import setup_pedigree, setup_vcf

from gpf.genotype_storage.genotype_storage_registry import (
    get_genotype_storage_factory,
)
from gpf.studies.study import GenotypeData
from gpf.testing.import_helpers import vcf_study
from gpf.testing.t4c8_import import t4c8_gpf
from studies.query_transformer import QueryTransformer, make_query_transformer
from studies.study_wrapper import WDAEStudy


@pytest.fixture(params=[
    ("duckdb", {"base_dir": "storage"}),
    ("inmemory", {"dir": "storage"}),
], ids=["duckdb", "inmemory"])
def variant_type_study(
    tmp_path: Path, request: pytest.FixtureRequest,
) -> Iterator[tuple[QueryTransformer, WDAEStudy, GenotypeData]]:
    storage_type, paths = request.param
    factory = get_genotype_storage_factory(storage_type)
    assert factory is not None
    config = {
        "id": "test_storage",
        "storage_type": storage_type,
        **{key: str(tmp_path / path) for key, path in paths.items()},
    }
    if storage_type == "duckdb":
        config["db"] = "test.duckdb"
    storage = factory(config)
    instance = t4c8_gpf(tmp_path, storage)
    try:
        pedigree = setup_pedigree(tmp_path / "study.ped", """
familyId personId dadId momId sex status role
f1       mom      0     0     2   1      mom
f1       dad      0     0     1   1      dad
f1       child    dad   mom   2   2      prb
        """)
        vcf = setup_vcf(tmp_path / "study.vcf.gz", """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##contig=<ID=chr1>
#CHROM POS ID REF ALT QUAL FILTER INFO FORMAT mom dad child
chr1   54  .  T   C   .    .      .    GT     0/0 0/1 0/1
chr1   122 .  A   AC  .    .      .    GT     0/0 0/1 0/1
        """)
        study = vcf_study(
            tmp_path, "variant_types", pedigree, [vcf], gpf_instance=instance,
        )
        wrapper = WDAEStudy(instance.genotype_storages, study, None)
        yield make_query_transformer(instance), wrapper, study
    finally:
        instance.shutdown()


@pytest.mark.parametrize(
    ("selection", "expected_positions"),
    [({"variantTypes": []}, []), ({}, [54, 122])],
    ids=["empty", "omitted"],
)
def test_variant_type_selection(
    variant_type_study: tuple[QueryTransformer, WDAEStudy, GenotypeData],
    selection: dict[str, list[str]],
    expected_positions: list[int],
) -> None:
    transformer, wrapper, study = variant_type_study

    query = transformer.transform_kwargs(wrapper, **selection)
    family = sorted(v.position for v in study.query_variants(**query))
    summary = sorted(v.position for v in study.query_summary_variants(**query))

    assert ("variant_type" in query) == ("variantTypes" in selection)
    assert family == expected_positions
    assert summary == expected_positions


@pytest.mark.parametrize(
    "affected_status,expected_query",
    [
        (
            ["affected only"],
            "(affected and not unaffected)",
        ),
        (
            ["unaffected only"],
            "(unaffected and not affected)",
        ),
        (
            ["affected and unaffected"],
            "(affected and unaffected)",
        ),
        (
            ["affected only", "unaffected only"],
            "(affected and not unaffected) or (unaffected and not affected)",
        ),
        (
            ["affected only", "affected and unaffected"],
            "(affected and not unaffected) or (affected and unaffected)",
        ),
        (
            ["unaffected only", "affected and unaffected"],
            "(unaffected and not affected) or (affected and unaffected)",
        ),
        (
            ["affected only", "unaffected only", "affected and unaffected"],
            (
                "(affected and not unaffected) or "
                "(unaffected and not affected) or (affected and unaffected)"
            ),
        ),
    ],
)
def test_affected_status(
    affected_status: list[str],
    expected_query: str,
) -> None:
    parents_query = QueryTransformer._affected_status_to_query(affected_status)

    assert parents_query == expected_query
