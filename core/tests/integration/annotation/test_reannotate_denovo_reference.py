# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
import textwrap

from gain.genomic_resources.testing import setup_pedigree, setup_vcf

from gpf.gpf_instance import GPFInstance
from gpf.studies.study import GenotypeData
from gpf.testing.import_helpers import vcf_study
from gpf.tools.reannotate_instance import cli


def _denovo_reference_study(instance: GPFInstance) -> None:
    """Import a variant whose only de novo allele is the reference."""
    root_path = pathlib.Path(instance.dae_dir)
    ped_path = setup_pedigree(
        root_path / "study" / "pedigree" / "in.ped",
        """
        familyId personId dadId momId sex status role
        f1       mom      0     0     2   1      mom
        f1       dad      0     0     1   1      dad
        f1       ch1      dad   mom   2   2      prb
        """)
    vcf_path = setup_vcf(
        root_path / "study" / "vcf" / "in.vcf.gz",
        """
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=chr1>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT mom dad ch1
        chr1   4   .  T   G   .    .      .    GT     1/1 1/1 0/1
        """)
    vcf_study(
        root_path, "study",
        ped_path, [vcf_path],
        gpf_instance=instance,
        project_config_update={
            "destination": {"storage_type": "schema2"},
            "annotation": [
                {"position_score": {"resource_id": "one"}},
            ],
            "input": {
                "vcf": {
                    "denovo_mode": "denovo",
                },
            },
            "processing_config": {"include_reference": False},
        },
        project_config_overwrite={
            "partition_description": {
                "frequency_bin": {
                    "rare_boundary": 25.0,
                },
            },
        },
    )
    instance.reload()


def _reannotate_instance_with_score_two(
    instance: GPFInstance, work_dir: pathlib.Path,
) -> None:
    """Set a default annotation with resource "two" and reannotate."""
    instance_path = pathlib.Path(instance.dae_dir)
    (instance_path / "annotation.yaml").write_text(
        textwrap.dedent(
            """- position_score:
                    resource_id: two
            """),
    )

    with open(instance_path / "gpf_instance.yaml", "a") as f:
        f.write(
            textwrap.dedent(
                """
                annotation:
                    conf_file: annotation.yaml
                """,
            ),
        )

    cli([
        "-j", "1",  # Single job to avoid using multiprocessing
        "--work-dir", str(work_dir),
        "-i", str(instance_path / "gpf_instance.yaml"),
    ])
    instance.reload()


def _denovo_matched_alleles(study: GenotypeData) -> list[list[int]]:
    return [
        v.matched_alleles_indexes
        for v in study.query_variants(
            inheritance="denovo", return_reference=True)
    ]


def test_reannotate_keeps_denovo_reference(
    t4c8_instance: GPFInstance,
    tmp_path: pathlib.Path,
) -> None:
    _denovo_reference_study(t4c8_instance)

    _reannotate_instance_with_score_two(t4c8_instance, tmp_path)

    study = t4c8_instance.get_genotype_data("study")
    assert all(v.has_attribute("score_two") for v in study.query_variants())
    assert _denovo_matched_alleles(study) == [[0]]
