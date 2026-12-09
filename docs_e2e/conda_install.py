"""Classify a failed ``mamba create`` or ``mamba install`` of docs-e2e.

A download failure on an upstream conda channel (a package URL that
returns 404, a 429 rate limit, a 5xx server error) is transient: a
re-run of the build fixes it. A solve failure (``nothing provides
gain-core``) is not. The fixtures of ``conftest.py`` run only in the
docker driver build, so the check lives here, where plain unit tests
can reach it.

Pure Python. No gpf, gain, conda or pytest imports.
"""

import re

_MULTI_DOWNLOAD_FAILED = "Multi-download failed"
_DOWNLOAD_ERROR = re.compile(r"download error", re.IGNORECASE)
_URL = re.compile(r"https?://[^\s\[\]]+")
# Stands in for the URL of a ``Multi-download failed`` line that names
# no URL, so that the result is not empty.
_UNNAMED_URL = "an unnamed URL"
# The HTTP status of a download error: ``status: 404``, ``returned
# error: 429``, ``HTTP 503``. Only 404, 429 and 5xx count.
_FAILED_STATUS = re.compile(
    r"(?:status:?|error:|HTTP)\s*(?:404|429|5\d\d)\b",
)


def find_download_failure(stdout, stderr):
    """Return the failed URLs of a download failure, else ``[]``.

    ``stdout`` and ``stderr`` are the decoded output of a mamba
    command. The failure line can be in either stream.
    """
    urls = []
    for text in (stdout, stderr):
        lines = text.splitlines()
        for index, line in enumerate(lines):
            if _MULTI_DOWNLOAD_FAILED in line:
                # Every such line is a download failure. The URL can
                # be on the next line, or mamba can leave it out.
                found = _URL.findall("\n".join(lines[index:index + 2]))
                urls.extend(found or [_UNNAMED_URL])
            elif _DOWNLOAD_ERROR.search(line):
                # libmamba prints the status on the line after the URL.
                status_text = "\n".join(lines[index:index + 2])
                if _FAILED_STATUS.search(status_text):
                    urls.extend(_URL.findall(line))
    # mamba can name one URL in more than one line: keep the first.
    return list(dict.fromkeys(urls))


_TAIL_CHARS = 4000


def install_failure_message(stdout, stderr):
    """Return the ``pytest.fail`` text for a failed ``mamba create``.

    ``stdout`` and ``stderr`` are the decoded output of the command.
    For a download failure, a first line names the failed URLs, the
    upstream conda channel as the cause and a re-run as the fix. The
    tails of both streams follow in every case.
    """
    message = (
        "mamba create gpf-web failed:\n"
        f"  stdout: {stdout[-_TAIL_CHARS:]}\n"
        f"  stderr: {stderr[-_TAIL_CHARS:]}"
    )
    urls = find_download_failure(stdout, stderr)
    if not urls:
        return message
    return (
        f"Download of {', '.join(urls)} failed on an upstream conda "
        "channel, not in gpf: re-run the build.\n"
        f"{message}"
    )
