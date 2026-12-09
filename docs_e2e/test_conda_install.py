"""Unit tests for docs_e2e.conda_install.

These run in plain Python: no conda env, no mamba, no GPF imports.
"""

from docs_e2e.conda_install import (
    find_download_failure,
    install_failure_message,
)

FILELOCK_URL = (
    "https://conda.anaconda.org/conda-forge/noarch/"
    "filelock-4.4.1-pyh5ded981_0.conda"
)
FILELOCK_404_LINE = (
    "RuntimeError: Multi-download failed. Reason: Transfer finalized, "
    f"status: 404 [{FILELOCK_URL}] 1694 bytes"
)
SOLVE_FAILURE_STDERR = (
    "error    libmamba Could not solve for environment specs\n"
    "    The following package could not be installed\n"
    "    \u2514\u2500 gpf-web is not installable because it requires\n"
    "       \u2514\u2500 gain-core, which does not exist "
    "(perhaps a missing channel).\n"
    "critical libmamba Could not solve for environment specs: "
    "nothing provides gain-core needed by gpf-web\n"
)
TODAYS_PREFIX = "mamba create gpf-web failed:"


def test_finds_the_url_of_a_404_line_in_stderr():
    stderr = f"Transaction\n\n{FILELOCK_404_LINE}\n"

    urls = find_download_failure("", stderr)

    assert urls == [FILELOCK_URL]


def test_finds_the_url_of_a_404_line_in_stdout():
    stdout = f"Transaction\n\n{FILELOCK_404_LINE}\n"

    urls = find_download_failure(stdout, "")

    assert urls == [FILELOCK_URL]


def test_finds_the_url_of_a_multi_download_failed_line_with_503():
    url = (
        "https://conda.anaconda.org/bioconda/noarch/"
        "pysam-0.23.0-py312h47d5410_0.conda"
    )
    stderr = (
        "RuntimeError: Multi-download failed. Reason: Transfer finalized, "
        f"status: 503 [{url}] 512 bytes\n"
    )

    urls = find_download_failure("", stderr)

    assert urls == [url]


def test_finds_the_url_of_a_download_error_with_429():
    url = "https://conda.anaconda.org/conda-forge/linux-64/repodata.json"
    stderr = (
        "error    libmamba Download error (22) HTTP response code said "
        f"error [{url}]\n"
        "    The requested URL returned error: 429\n"
    )

    urls = find_download_failure("", stderr)

    assert urls == [url]


def test_finds_the_url_on_the_line_after_a_multi_download_failed_line():
    stderr = (
        "RuntimeError: Multi-download failed. Reason: Transfer finalized, "
        "status: 503\n"
        f"    [{FILELOCK_URL}]\n"
    )

    urls = find_download_failure("", stderr)

    assert urls == [FILELOCK_URL]


def test_finds_a_failure_in_a_multi_download_failed_line_with_no_url():
    stderr = (
        "RuntimeError: Multi-download failed. Reason: Transfer finalized, "
        "status: 503\n"
    )

    urls = find_download_failure("", stderr)

    assert urls != []


def test_finds_nothing_in_a_download_error_with_403():
    url = "https://conda.anaconda.org/conda-forge/linux-64/repodata.json"
    stderr = (
        "error    libmamba Download error (22) HTTP response code said "
        f"error [{url}]\n"
        "    The requested URL returned error: 403\n"
    )

    urls = find_download_failure("", stderr)

    assert urls == []


def test_finds_nothing_in_a_solve_failure():
    urls = find_download_failure("Looking for: ['gpf-web']\n",
                                 SOLVE_FAILURE_STDERR)

    assert urls == []


def test_finds_nothing_in_empty_output():
    urls = find_download_failure("", "")

    assert urls == []


def test_message_of_a_404_names_the_url_the_channel_and_a_re_run():
    stderr = f"Transaction\n\n{FILELOCK_404_LINE}\n"

    message = install_failure_message("", stderr)

    first_line, rest = message.split("\n", 1)
    assert FILELOCK_URL in first_line
    assert "upstream conda channel" in first_line
    assert "re-run the build" in first_line
    assert rest.startswith(TODAYS_PREFIX)
    assert FILELOCK_404_LINE in rest


def test_message_of_a_solve_failure_is_the_message_of_today():
    message = install_failure_message("", SOLVE_FAILURE_STDERR)

    assert message.startswith(TODAYS_PREFIX)
    assert "nothing provides gain-core" in message
    assert "upstream conda channel" not in message
