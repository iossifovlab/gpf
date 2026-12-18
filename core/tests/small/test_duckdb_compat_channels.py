# pylint: disable=C0116
"""The DuckDB compat job installs from the channels of the conda recipe.

``Jenkinsfile.duckdb-compat`` installs ``gpf-core`` into a fresh env
with ``micromamba create --override-channels``. The third-party
dependencies of ``gpf-core`` come from the channels that
``environment.yml`` lists: pysam is on bioconda only. A missing channel
fails the solve in the first stage of the job.
"""
import pathlib
import re

import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
JENKINSFILE = REPO_ROOT / "Jenkinsfile.duckdb-compat"
ENVIRONMENT_YML = REPO_ROOT / "environment.yml"


def _create_channels(text: str) -> list[str]:
    """Return the channels of the ``micromamba create`` command."""
    start = text.index("micromamba create")
    end = text.index("python=", start)
    return re.findall(r"--channel\s+(\S+)", text[start:end])


def test_the_job_installs_from_the_channels_of_environment_yml() -> None:
    channels = _create_channels(JENKINSFILE.read_text())
    third_party = [ch for ch in channels if ch != "${CONDA_DEV_CHANNEL}"]

    expected = yaml.safe_load(ENVIRONMENT_YML.read_text())["channels"]

    assert channels[0] == "${CONDA_DEV_CHANNEL}"
    assert third_party == expected
