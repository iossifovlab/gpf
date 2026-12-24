import argparse
import logging
import sys

from gain.utils.verbosity_configuration import VerbosityConfiguration

from gpf import __version__
from gpf.gpf_instance import GPFInstance

logger = logging.getLogger("gp_exporter")


def cli_export(
    argv: list[str] | None = None,
    gpf_instance: GPFInstance | None = None,
) -> None:
    """CLI for exporting GP data."""
    if argv is None:
        argv = sys.argv[1:]

    desc = "Tool for export of Gene Profiles"
    parser = argparse.ArgumentParser(description=desc)
    parser.add_argument(
        "--version", action="store_true", default=False,
        help="Prints GPF version and exits.")
    VerbosityConfiguration.set_arguments(parser)
    parser.add_argument(
        "--gpf", "-G", type=str, default=None,
        help="Path to GPF instance configuration file.")
    parser.add_argument(
        "--output", "-o", type=str, default=None,
        help="Output file name to store exported data.")

    args = parser.parse_args(argv)

    if args.version:
        print(f"GPF version: {__version__}")
        sys.exit(0)

    VerbosityConfiguration.set(args)
    if gpf_instance is None:
        gpf_instance = GPFInstance.build(args.gpf)
    logger.info(
        "working with GPF instance from %s", gpf_instance.dae_dir)

    if not gpf_instance.get_gp_configuration():
        logger.error("missing GP configuration; no GP to export")
        sys.exit(1)

    page = 1
    rows = list(gpf_instance.query_gp_statistics(page))
    if not rows:
        logger.error("the gene profile DB is empty; no GP to export")
        sys.exit(1)

    if args.output is None:
        outfile = sys.stdout
    else:
        # pylint: disable=consider-using-with
        outfile = open(args.output, "wt", encoding="utf8")  # ruff: ignore[open-file-with-context-handler]

    try:
        header = "\t".join(rows[0].keys())
        outfile.write(header)
        outfile.write("\n")

        while rows:
            for row in rows:
                line = "\t".join(
                    "" if value is None else str(value)
                    for value in row.values()
                )
                outfile.write(line)
                outfile.write("\n")
            logger.debug("page %s exported", page)
            page += 1
            rows = list(gpf_instance.query_gp_statistics(page))
    finally:
        if args.output is not None:
            outfile.close()
