import argparse
import logging
import sys
import time

from gain.utils.verbosity_configuration import VerbosityConfiguration

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.pheno.pheno_data import PhenotypeGroup, PhenotypeStudy

logger = logging.getLogger("generate_common_reports")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Parse the command line arguments and set the verbosity."""
    description = "Generate common reports tool"
    parser = argparse.ArgumentParser(description=description)
    VerbosityConfiguration.set_arguments(parser)

    parser.add_argument(
        "--show-studies",
        help="This option will print available "
        "studies and groups names",
        default=False,
        action="store_true",
    )
    parser.add_argument(
        "--studies",
        help="Specify studies and groups "
        "names for generating common report. Default to all query objects.",
        default=None,
        action="store",
    )
    parser.add_argument(
        "--force",
        help="Force generation of common reports even if they are already "
        "cached.",
        default=False,
        action="store_true",
    )

    if argv is None:
        argv = sys.argv[1:]

    args = parser.parse_args(argv)
    VerbosityConfiguration.set(args)
    return args


def _select_study_ids(
    studies_arg: str | None, all_studies: list[str],
) -> list[str]:
    """Select the distinct study IDs from the value of ``--studies``."""
    if studies_arg:
        studies = list(dict.fromkeys(
            study_id.strip() for study_id in studies_arg.split(",")))
        logger.info("generating common reports for: %s", studies)
    else:
        studies = list(dict.fromkeys(all_studies))
        logger.info(
            "generating common reports for all studies: %s", studies)
    return studies


def _build_study_report(
    gpf_instance: GPFInstance,
    study_id: str,
    genotype_ids: list[str],
    phenotype_ids: list[str],
    *,
    force: bool,
) -> bool:
    """Build and save the common reports of one ID.

    An ID can name both a genotype study and phenotype data. Each of them
    has its own report, and a skip of one does not skip the other.

    Return False if the ID is unknown.
    """
    if study_id not in genotype_ids and study_id not in phenotype_ids:
        logger.error("study %s not found! skipping...", study_id)
        return False

    if study_id in genotype_ids:
        genotype_data = gpf_instance.get_genotype_data(study_id)
        if not genotype_data.is_remote:
            genotype_data.build_and_save(force=force)

    if study_id in phenotype_ids:
        phenotype_data = gpf_instance.get_phenotype_data(study_id)
        if isinstance(phenotype_data, (PhenotypeStudy, PhenotypeGroup)):
            phenotype_data.build_and_save(force=force)

    return True


def build_study_report(
    gpf_instance: GPFInstance, study_id: str, *,
    force: bool = False,
) -> bool:
    """Build and save the common reports of exactly the given study ID.

    In-process callers use this function instead of ``main``: it does not
    parse the ID and does not exit. Return False if the ID is unknown.
    """
    return _build_study_report(
        gpf_instance, study_id,
        gpf_instance.get_genotype_data_ids(),
        gpf_instance.get_phenotype_data_ids(),
        force=force,
    )


def main(
    argv: list[str] | None = None, *,
    gpf_instance: GPFInstance | None = None,
) -> None:
    """Command line tool to generate dataset statistics.

    Exit with code 1 after the last ID if at least one ID is unknown.
    """
    args = _parse_args(argv)

    start = time.time()
    if gpf_instance is None:
        gpf_instance = GPFInstance.build()

    genotype_ids = gpf_instance.get_genotype_data_ids()
    phenotype_ids = gpf_instance.get_phenotype_data_ids()
    all_studies = genotype_ids + phenotype_ids

    if args.show_studies:
        for study_id in all_studies:
            logger.warning("study: %s", study_id)
        return

    elapsed = time.time() - start
    logger.info(
        "started common reports generation after %.2f sec", elapsed)
    has_unknown_id = False
    for study_id in _select_study_ids(args.studies, all_studies):
        if not _build_study_report(
            gpf_instance, study_id, genotype_ids, phenotype_ids,
            force=args.force,
        ):
            has_unknown_id = True

    if has_unknown_id:
        sys.exit(1)
