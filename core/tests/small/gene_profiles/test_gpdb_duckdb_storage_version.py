# pylint: disable=W0621,C0114,C0116,W0212,W0613
"""Gene profile databases keep the DuckDB storage version v1.0.0.

The deployed instances hold gene profile databases that DuckDB 1.x
wrote. gpf reads and writes them on DuckDB 1.5 and on DuckDB 2, and
each file that gpf writes stays readable by DuckDB 1.5.
"""
import pathlib
import shutil

import box

from gpf.gene_profile.db import GeneProfileDB, GeneProfileDBWriter
from gpf.gene_profile.statistic import GPStatistic
from tests.duckdb_storage_version import (
    DUCKDB_1_STORAGE_VERSION,
    storage_version,
)

FIXTURES_DIR = pathlib.Path(__file__).parent / "fixtures"
GPDB_WRITTEN_BY_DUCKDB_1_5 = (
    FIXTURES_DIR / "gpdb_written_by_duckdb_1_5.duckdb"
)


def test_the_fixture_has_the_duckdb_1_storage_version() -> None:
    assert storage_version(GPDB_WRITTEN_BY_DUCKDB_1_5) == \
        DUCKDB_1_STORAGE_VERSION


def test_gene_profile_db_reads_a_file_that_duckdb_1_wrote(
    gp_config: box.Box,
) -> None:
    gpdb = GeneProfileDB(gp_config, str(GPDB_WRITTEN_BY_DUCKDB_1_5))

    gp = gpdb.get_gp("CHD8")

    assert gp is not None
    assert gp.variant_counts["iossifov_2014"]["autism"][
        "denovo_missense"] == {"count": 21, "rate": 2}


def test_gene_profile_db_writer_writes_to_a_file_that_duckdb_1_wrote(
    tmp_path: pathlib.Path,
    gp_config: box.Box,
    sample_gp: GPStatistic,
) -> None:
    dbfile = tmp_path / "gpdb.duckdb"
    shutil.copyfile(GPDB_WRITTEN_BY_DUCKDB_1_5, dbfile)
    sample_gp.gene_symbol = "CHD7"

    GeneProfileDBWriter(gp_config, str(dbfile)).insert_gp(sample_gp)

    gp = GeneProfileDB(gp_config, str(dbfile)).get_gp("CHD7")
    assert gp is not None
    assert gp.gene_symbol == "CHD7"
    assert storage_version(dbfile) == DUCKDB_1_STORAGE_VERSION


def test_gene_profile_db_writer_creates_a_file_with_duckdb_1_storage(
    tmp_path: pathlib.Path,
    gp_config: box.Box,
) -> None:
    dbfile = tmp_path / "gpdb.duckdb"

    GeneProfileDBWriter(gp_config, str(dbfile))

    assert storage_version(dbfile) == DUCKDB_1_STORAGE_VERSION
