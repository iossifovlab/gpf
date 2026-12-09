# pylint: disable=W0621,C0116
"""``scripts/gain_wheel_version.sh`` reads the fetched gain-core wheel.

The `Conda packages` stage of the root ``Jenkinsfile`` pins the
``gain-core`` that the build tested to the version of the wheel in
``dist/gain/`` (gpf#1589). The same build fetches the dev channel
scripts of gain at the commit of that version. The tests run the script
on temporary wheel names.
"""
import pathlib
import re
import subprocess

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "gain_wheel_version.sh"

DATED_VERSION = "2026.11.2.post1.dev39+g58c5f6797.d20261208"
UNDATED_VERSION = "2026.11.3.post1.dev2+ga1b2c3d4e"


def wheel_dir(tmp_path: pathlib.Path, *versions: str) -> pathlib.Path:
    directory = tmp_path / "gain"
    directory.mkdir()
    for version in versions:
        (directory / f"gain_core-{version}-py3-none-any.whl").touch()
    return directory


def run_script(
    directory: pathlib.Path, *flags: str,
) -> subprocess.CompletedProcess[str]:
    if not SCRIPT.exists():
        pytest.fail(f"{SCRIPT} is missing; the CI image must copy it")
    return subprocess.run(
        ["bash", str(SCRIPT), *flags, str(directory)],  # ruff: ignore[start-process-with-partial-path]
        capture_output=True,
        text=True,
        check=False,
    )


def test_prints_the_version_of_a_dated_wheel(tmp_path: pathlib.Path) -> None:
    directory = wheel_dir(tmp_path, DATED_VERSION)

    result = run_script(directory)

    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{DATED_VERSION}\n"


def test_prints_the_commit_of_a_dated_wheel(tmp_path: pathlib.Path) -> None:
    directory = wheel_dir(tmp_path, DATED_VERSION)

    result = run_script(directory, "--sha")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "58c5f6797\n"


def test_reads_a_version_without_a_date(tmp_path: pathlib.Path) -> None:
    directory = wheel_dir(tmp_path, UNDATED_VERSION)

    version = run_script(directory)
    sha = run_script(directory, "--sha")

    assert (version.returncode, sha.returncode) == (0, 0)
    assert version.stdout == f"{UNDATED_VERSION}\n"
    assert sha.stdout == "a1b2c3d4e\n"


@pytest.mark.parametrize("versions", [
    pytest.param((), id="no-wheel"),
    pytest.param((DATED_VERSION, UNDATED_VERSION), id="two-wheels"),
    pytest.param(("2026.11.2",), id="no-sha"),
])
@pytest.mark.parametrize("flags", [(), ("--sha",)])
def test_fails_without_exactly_one_versioned_wheel(
    tmp_path: pathlib.Path,
    versions: tuple[str, ...],
    flags: tuple[str, ...],
) -> None:
    directory = wheel_dir(tmp_path, *versions)

    result = run_script(directory, *flags)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "gain_wheel_version.sh" in result.stderr


# The guards below read the root ``Jenkinsfile``. The core CI image
# copies it, so the guards run in CI too.
JENKINSFILE = REPO_ROOT / "Jenkinsfile"
MASTER_GUARD = "if (env.BRANCH_NAME == 'master')"
SSH_AGENT = "sshagent(credentials: ['wheels-seqpipe-ssh-key'])"
RAW_GAIN_URL = "https://raw.githubusercontent.com/iossifovlab/gain/"
PUBLISH_CALL = 'conda_dev_channel_publish.sh" dist/conda/*.conda'


def stage_text(name: str, jenkinsfile: pathlib.Path = JENKINSFILE) -> str:
    """Return the text of a stage, up to the start of the next stage."""
    if not jenkinsfile.exists():
        pytest.fail(f"{jenkinsfile} is missing; the CI image must copy it")
    text = jenkinsfile.read_text()
    start = text.index(f"stage('{name}')")
    end = text.find("stage('", start + 1)
    return text[start:end] if end != -1 else text[start:]


def blocks(text: str, opener: str) -> list[str]:
    """Return the body of each ``{ ... }`` block that follows ``opener``."""
    found = []
    start = text.find(opener)
    while start != -1:
        brace = text.index("{", start + len(opener))
        depth = 0
        for pos in range(brace, len(text)):
            depth += {"{": 1, "}": -1}.get(text[pos], 0)
            if depth == 0:
                found.append(text[brace + 1:pos])
                break
        start = text.find(opener, start + 1)
    return found


def publish_block() -> str:
    """Return the ``sshagent`` block of the master publish."""
    stage = stage_text("Conda packages")
    publish = [
        agent
        for master in blocks(stage, MASTER_GUARD)
        for catch in blocks(master, "catchError(")
        for agent in blocks(catch, SSH_AGENT)
    ]
    assert len(publish) == 1, (
        "Conda packages must hold one sshagent block inside a catchError "
        "inside a master guard")
    return publish[0]


def test_conda_packages_passes_the_pin_to_rattler_build() -> None:
    stage = stage_text("Conda packages")
    # Each line of one ``docker run`` command ends in a backslash, up to
    # the line of the image that runs ``rattler-build build``.
    commands = re.findall(
        r"docker run [^\n]*\\\n((?:[^\n]*\\\n)+?)"
        r"\s*gpf-conda-builder-ci:\$\{CI_TAG\} \\\n"
        r"\s*rattler-build build",
        stage,
    )

    assert len(commands) == 1
    assert '-e GAIN_CORE_SPEC="$GAIN_CORE_SPEC" \\\n' in commands[0]


def test_conda_packages_sets_the_pin_only_on_master() -> None:
    stage = stage_text("Conda packages")
    pins = [
        line.strip() for line in stage.splitlines()
        if "env.GAIN_CORE_SPEC =" in line
    ]
    master_pins = [
        line.strip()
        for master in blocks(stage, MASTER_GUARD)
        for line in master.splitlines()
        if "env.GAIN_CORE_SPEC =" in line
    ]

    assert "env.GAIN_CORE_SPEC = ''" in pins
    assert master_pins == ['env.GAIN_CORE_SPEC = "==${gainVersion}"']
    assert sorted(pins) == sorted(["env.GAIN_CORE_SPEC = ''", *master_pins])
    assert any(
        "scripts/gain_wheel_version.sh dist/gain" in master
        for master in blocks(stage, MASTER_GUARD)
    )


VERSION_READ = "script: 'bash scripts/gain_wheel_version.sh dist/gain',"


def test_failed_version_read_on_master_fails_the_build() -> None:
    # A catchError around the read would leave GAIN_CORE_SPEC empty
    # and publish unpinned packages from a build that is only UNSTABLE.
    stage = stage_text("Conda packages")

    assert stage.count(VERSION_READ) == 1
    assert not any(
        VERSION_READ in catch for catch in blocks(stage, "catchError(")
    )


def test_conda_packages_pins_before_the_build_and_publishes_after() -> None:
    stage = stage_text("Conda packages")

    pin = stage.index('env.GAIN_CORE_SPEC = "==${gainVersion}"')
    build = stage.index("rattler-build build")
    copy = stage.index("cp conda/$proj/noarch/*.conda dist/conda/")
    publish = stage.index(SSH_AGENT)

    assert pin < build < copy < publish


def test_docs_e2e_gets_the_recorded_gain_build() -> None:
    fetch = stage_text("Fetch gain wheel")
    trigger = stage_text("Trigger docs-e2e")

    assert "resultVariableSuffix: 'GAIN'" in fetch
    assert re.search(
        r"string\(\s*name: 'GAIN_BUILD',\s*"
        r"value:\s*env\.COPYARTIFACT_BUILD_NUMBER_GAIN\b",
        trigger,
    )


def test_fetch_and_publish_run_in_sshagent_on_master() -> None:
    publish = publish_block()

    assert f"{RAW_GAIN_URL}${{gain_commit}}/scripts/$name" in publish
    assert "conda_dev_channel_publish.sh conda_dev_channel_update.sh" in (
        publish)
    assert PUBLISH_CALL in publish
    assert publish.index(RAW_GAIN_URL) < publish.index(PUBLISH_CALL)


def test_fetch_url_takes_the_commit_of_the_wheel() -> None:
    publish = publish_block()

    assert (
        "gain_sha=$(bash scripts/gain_wheel_version.sh --sha dist/gain)"
        in publish
    )
    # The short SHA resolves to a full SHA among the commits of gain
    # master only, never to a commit of a fork. The clone is partial, so
    # GIT_NO_LAZY_FETCH stops rev-parse from fetching a full SHA of a
    # fork commit from GitHub.
    assert re.search(
        r"git clone [^\n]*--bare[^\n]*\\\n"
        r"\s*--single-branch --branch master \\\n"
        r"\s*https://github\.com/iossifovlab/gain\.git ",
        publish,
    )
    assert re.search(
        r"gain_commit=\$\(GIT_NO_LAZY_FETCH=1 "
        r'git -C "\$gain_git/gain\.git" \\\n'
        r'\s*rev-parse --verify --quiet "\$\{gain_sha\}\^\{commit\}"\)',
        publish,
    )
    assert f"{RAW_GAIN_URL}master" not in stage_text("Conda packages")


def test_failed_fetch_or_publish_is_unstable() -> None:
    publish_block()
    master = next(
        master for master in blocks(stage_text("Conda packages"), MASTER_GUARD)
        if SSH_AGENT in master
    )
    start = master.index("catchError(")
    arguments = master[start:master.index("{", start)]

    assert "buildResult: 'UNSTABLE'" in arguments
    assert "stageResult: 'UNSTABLE'" in arguments


# A gpf build records the gain build that it fetched in
# ``dist/gain-build.txt`` and archives the file. With an empty
# GAIN_BUILD, the docs-e2e jobs copy the gain-core of that recorded
# build, so their local channel holds the gain-core that the pin of
# the gpf packages names.
GAIN_BUILD_RECORD = "dist/gain-build.txt"
DOCS_E2E_JENKINSFILES = [
    REPO_ROOT / "docs_e2e" / "Jenkinsfile.docs-e2e",
    REPO_ROOT / "docs_e2e" / "Jenkinsfile.docs-e2e-prewarm",
]


def test_gpf_build_archives_the_fetched_gain_build() -> None:
    fetch = stage_text("Fetch gain wheel")
    archive = JENKINSFILE.read_text().split("archiveArtifacts(")[-1]

    assert (
        f"writeFile(file: '{GAIN_BUILD_RECORD}', "
        "text: env.COPYARTIFACT_BUILD_NUMBER_GAIN)"
    ) in fetch
    assert GAIN_BUILD_RECORD in archive.split(")")[0]


@pytest.mark.parametrize(
    "jenkinsfile", DOCS_E2E_JENKINSFILES, ids=lambda path: path.name)
def test_docs_e2e_takes_the_gain_build_of_the_gpf_build(
    jenkinsfile: pathlib.Path,
) -> None:
    copy = stage_text("Copy conda artefacts", jenkinsfile)

    assert f"filter: 'dist/conda/*.conda, {GAIN_BUILD_RECORD}'" in copy
    assert copy.count(f"readFile('{GAIN_BUILD_RECORD}')") == 1
    assert "specific(gainBuild)" in copy
    assert "selector: gainSelector," in copy
    assert "specific(params.GAIN_BUILD)" not in copy


@pytest.mark.parametrize(
    "jenkinsfile", DOCS_E2E_JENKINSFILES, ids=lambda path: path.name)
def test_docs_e2e_reads_the_record_only_for_gain_master(
    jenkinsfile: pathlib.Path,
) -> None:
    # The record numbers a build of gain master. A run with another
    # GAIN_PROJECT must not apply that number to its own gain job.
    copy = stage_text("Copy conda artefacts", jenkinsfile)

    assert re.search(
        r"String gainProject = params\.GAIN_PROJECT\?\.trim\(\) \?:\s*"
        r"'iossifovlab/gain/master'\n",
        copy,
    )
    assert re.search(
        r"if \(!gainBuild && gainProject == 'iossifovlab/gain/master' &&\s*"
        rf"fileExists\('{re.escape(GAIN_BUILD_RECORD)}'\)\) \{{\s*"
        rf"gainBuild = readFile\('{re.escape(GAIN_BUILD_RECORD)}'\)\.trim\(\)",
        copy,
    )
    assert "projectName: gainProject," in copy
