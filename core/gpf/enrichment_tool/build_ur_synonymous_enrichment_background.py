import argparse
import logging
import sys
from collections import Counter
from collections.abc import Iterable

import pandas as pd
from gain.utils.verbosity_configuration import VerbosityConfiguration

from gpf.gpf_instance import GPFInstance
from gpf.studies.study import GenotypeData
from gpf.variants.family_variant import FamilyVariant

logger = logging.getLogger("build_ur_synonymous_enrichment_background")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Parse the arguments and set the verbosity of the loggers."""
    if argv is None:
        argv = sys.argv[1:]
    description = (
        "Command line tool to create UR synonymous enrichment "
        "background."
    )
    parser = argparse.ArgumentParser(description=description)
    VerbosityConfiguration.set_arguments(parser)

    parser.add_argument(
        dest="study_id",
        type=str,
        help="Specifies the study ID to use for building the background")

    parser.add_argument(
        "--parents-called", type=int, default=600,
        help="Minimal number of parents called")

    parser.add_argument(
        "-o", "--output", type=str, default="ur_synonymous_background.tsv",
        help="Output filename to store the create enrichment background")

    args = parser.parse_args(argv)
    VerbosityConfiguration.set(args)
    return args


def _get_study(
    gpf_instance: GPFInstance | None,
    study_id: str,
) -> GenotypeData:
    """Find the study; refuse an unknown study and a group."""
    if gpf_instance is None:
        gpf_instance = GPFInstance.build()

    study = gpf_instance.get_genotype_data(study_id)
    if study is None:
        raise ValueError(f"Study '{study_id}' not found")
    if study.is_group:
        raise ValueError(f"Study '{study_id}' is a group")
    return study


def _collect_affected_genes(
    variants: Iterable[FamilyVariant],
) -> list[set[str]]:
    """Collect the synonymous genes of each alt allele, uppercased."""
    affected_genes = []
    for count, v in enumerate(variants):
        for aa in v.alt_alleles:
            assert aa.effects is not None
            allele_gene_set = set()
            for ge in aa.effects.genes:
                if ge.effect == "synonymous":
                    assert ge.symbol is not None
                    allele_gene_set.add(ge.symbol.upper())

            affected_genes.append(allele_gene_set)
        if (count + 1) % 1000 == 0:
            logger.info("Processed %s variants", count + 1)
    return affected_genes


def _count_genes(affected_genes: list[set[str]]) -> dict[str, int]:
    """Count each gene once for each gene set that holds it."""
    gene_counts: dict[str, int] = Counter()

    for allele_gene_set in affected_genes:
        for gene in allele_gene_set:
            gene_counts[gene] += 1
    return gene_counts


def cli(
    argv: list[str] | None = None,
    gpf_instance: GPFInstance | None = None,
) -> None:
    """Command line tool to create UR synonymous enrichment background."""
    args = _parse_args(argv)
    study = _get_study(gpf_instance, args.study_id)

    vs = study.query_variants(
        effect_types=["synonymous"],
        inheritance="mendelian or missing",
        ultra_rare=True,
        frequency_filter=[
            ("af_parents_called_count", (args.parents_called, None))],
    )

    gene_counts = _count_genes(_collect_affected_genes(vs))

    df = pd.DataFrame.from_records(
        list(gene_counts.items()), columns=["gene", "gene_weight"])
    df.to_csv(args.output, index=False, sep="\t")
