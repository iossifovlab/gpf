import argparse
import logging
import sys
import time

from gain.utils.verbosity_configuration import VerbosityConfiguration

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.pheno.pheno_data import PhenotypeData, PhenotypeGroup, PhenotypeStudy
from gpf.studies.study import GenotypeData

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
    """Select the study IDs from the value of ``--studies``."""
    if studies_arg:
        studies = studies_arg.split(",")
        logger.info("generating common reports for: %s", studies)
    else:
        studies = all_studies
        logger.info(
            "generating common reports for all studies: %s", studies)
    return studies


def _build_study_report(
    gpf_instance: GPFInstance,
    study_id: str,
    available_studies: list[str],
    all_studies: list[str],
    *,
    force: bool,
) -> None:
    """Build and save the common report of one study."""
    if study_id not in all_studies:
        logger.error("study %s not found! skipping...", study_id)
        return

    study: GenotypeData | PhenotypeData
    if study_id in available_studies:
        study = gpf_instance.get_genotype_data(study_id)
        if study.is_remote:
            return
    else:
        study = gpf_instance.get_phenotype_data(study_id)
        if not isinstance(study, (PhenotypeStudy, PhenotypeGroup)):
            return

    study.build_and_save(force=force)


def main(
    argv: list[str] | None = None, *,
    gpf_instance: GPFInstance | None = None,
) -> None:
    """Command line tool to generate dataset statistics."""
    args = _parse_args(argv)

    start = time.time()
    if gpf_instance is None:
        gpf_instance = GPFInstance.build()

    available_studies = [
        study.study_id for study in gpf_instance.get_all_genotype_data()
    ]
    all_studies = available_studies + gpf_instance.get_phenotype_data_ids()

    if args.show_studies:
        for study_id in all_studies:
            logger.warning("study: %s", study_id)
        return

    elapsed = time.time() - start
    logger.info(
        "started common reports generation after %.2f sec", elapsed)
    for study_id in _select_study_ids(args.studies, all_studies):
        _build_study_report(
            gpf_instance, study_id, available_studies, all_studies,
            force=args.force,
        )
