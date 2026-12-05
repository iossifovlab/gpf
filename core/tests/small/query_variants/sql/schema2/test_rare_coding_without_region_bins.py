"""Regression coverage for rare coding queries without region bins."""

from pathlib import Path
from typing import Any

from gain.genomic_resources.testing import setup_pedigree, setup_vcf

from gpf.duckdb_storage.duckdb2_variants import DuckDb2Variants
from gpf.gpf_instance import GPFInstance
from gpf.studies.study import GenotypeDataStudy
from gpf.testing.import_helpers import vcf_study


def test_rare_coding_query_without_region_bins(
    tmp_path: Path, t4c8_instance: GPFInstance,
) -> None:
    """Return the rare frameshift in one batch for both query types."""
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
chr1   54  .  T   C   .    .      .    GT     0/0 0/1 0/0
chr1   119 .  A   AC  .    .      .    GT     0/1 0/1 0/0
chr1   122 .  A   AC  .    .      .    GT     0/0 0/1 0/0
    """)
    study = vcf_study(
        tmp_path, "no_region_bins", pedigree, [vcf],
        gpf_instance=t4c8_instance,
        project_config_update={
            "partition_description": {
                "coding_bin": {"coding_effect_types": ["frame-shift"]},
                "frequency_bin": {"rare_boundary": 25.0},
            },
        },
    )
    assert isinstance(study, GenotypeDataStudy)
    assert isinstance(study.backend, DuckDb2Variants)
    builder = study.backend.query_builder
    query: dict[str, Any] = {
        "effect_types": ["frame-shift"],
        "frequency_filter": [("af_allele_freq", (None, 25.0))],
    }

    batches = builder.calc_batched_heuristics(builder.calc_heuristics(**query))
    family = list(study.query_variants(**query))
    summary = list(study.query_summary_variants(**query))

    assert len(batches) == 1
    assert [
        (v.family_id, v.chromosome, v.position, v.reference, v.alternative)
        for v in family
    ] == [
        ("f1", "chr1", 122, "A", "AC"),
    ]
    assert [
        (v.chromosome, v.position, v.reference, v.alternative) for v in summary
    ] == [
        ("chr1", 122, "A", "AC"),
    ]
