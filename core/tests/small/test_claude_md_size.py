# pylint: disable=C0116
"""The agent guide ``CLAUDE.md`` stays small.

Each agent in a gpf worktree reads ``CLAUDE.md`` at the start. The guide
keeps the text that nearly every task needs. A block that only some tasks
need lives in a file under ``docs/agents/``, and an ``<important if>``
block of the guide points to that file.
"""
import pathlib
import re
from itertools import starmap

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
GUIDE = REPO_ROOT / "CLAUDE.md"
MAX_GUIDE_BYTES = 17_500
AGENTS_DOCS = "docs/agents"

# The condition of each pointer block, and the file under docs/agents/
# that the block points to.
MOVED_BLOCKS = (
    (("you run in a loop or panel-gate worktree, use `uv run --no-sync`, "
      "or a downstream job turns red on a gpf SHA that was green"),
     "loop-worktree.md"),
    (("you change the production image, a conda recipe or "
      "`Jenkinsfile.release`"),
     "packaging.md"),
    (("you start the `docker compose` test services, or diagnose a red or "
      "flaky Jenkins job"),
     "ci-infrastructure.md"),
    (("you need the map of the `core/gpf/` subpackages, the entry points "
      "or the CLIs"),
     "core-reference.md"),
    (("you work in `web_api/gpf_web/`: a Django app, a REST endpoint or "
      "`QueryBaseView`"),
     "web-api-reference.md"),
    (("you change code, a template, a `package.json`, `overrides` or "
      "`package-lock.json` of `web_ui/` or `web_e2e/`, or you triage an "
      "npm bump"),
     "web-ui-npm.md"),
)


def pointer_line(name: str) -> str:
    """Return the pointer line of the guide to ``docs/agents/<name>``."""
    return f"Read `{AGENTS_DOCS}/{name}`."


def guide_size_error(path: pathlib.Path) -> str | None:
    """Return an error when the file at ``path`` is over the size cap.

    Raise ``FileNotFoundError`` when the file is missing.
    """
    size = path.stat().st_size
    if size > MAX_GUIDE_BYTES:
        return (
            f"{path.name} is {size} bytes, over the cap of "
            f"{MAX_GUIDE_BYTES}: move a block to docs/agents/")
    return None


def _important_blocks(guide_text: str) -> dict[str, str]:
    """Return the body of each ``<important if>`` block, by condition."""
    return {
        match.group(1): match.group(2).strip()
        for match in re.finditer(
            r'<important if="([^"]*)">(.*?)</important>',
            guide_text, re.DOTALL)
    }


def pointer_errors(guide_text: str, repo_root: pathlib.Path) -> list[str]:
    """Return the errors of the pointer blocks of ``MOVED_BLOCKS``.

    The block of each condition holds exactly one line
    ``Read `docs/agents/<file>`.``, and the named file exists. The named
    files are all the ``*.md`` files of ``docs/agents/``. Other
    ``<important if>`` blocks are ignored.
    """
    errors = []
    blocks = _important_blocks(guide_text)
    for condition, name in MOVED_BLOCKS:
        pointer = pointer_line(name)
        if blocks.get(condition) != pointer:
            errors.append(
                f'the block <important if="{condition}"> does not hold '
                f"exactly the line {pointer}")
        if not (repo_root / AGENTS_DOCS / name).is_file():
            errors.append(f"{AGENTS_DOCS}/{name} does not exist")
    named = {name for _, name in MOVED_BLOCKS}
    present = {
        path.name for path in (repo_root / AGENTS_DOCS).glob("*.md")}
    errors.extend(
        f"no pointer names {AGENTS_DOCS}/{orphan}"
        for orphan in sorted(present - named))
    return errors


def _pointer_block(condition: str, name: str) -> str:
    return (
        f'<important if="{condition}">\n\n'
        f"{pointer_line(name)}\n</important>\n")


def _write_agents_docs(repo_root: pathlib.Path) -> None:
    docs = repo_root / AGENTS_DOCS
    docs.mkdir(parents=True)
    for _, name in MOVED_BLOCKS:
        (docs / name).write_text("## A moved block\n", encoding="utf-8")


def test_pointer_check_rejects_a_guide_without_one_pointer(
    tmp_path: pathlib.Path,
) -> None:
    _write_agents_docs(tmp_path)
    guide = "\n".join(starmap(_pointer_block, MOVED_BLOCKS[1:]))

    errors = pointer_errors(guide, tmp_path)

    assert errors == [
        (f'the block <important if="{MOVED_BLOCKS[0][0]}"> does not hold '
         f"exactly the line {pointer_line(MOVED_BLOCKS[0][1])}"),
    ]


def test_pointer_check_rejects_a_pointer_to_a_missing_file(
    tmp_path: pathlib.Path,
) -> None:
    _write_agents_docs(tmp_path)
    missing = MOVED_BLOCKS[2][1]
    (tmp_path / AGENTS_DOCS / missing).unlink()
    guide = "\n".join(starmap(_pointer_block, MOVED_BLOCKS))

    errors = pointer_errors(guide, tmp_path)

    assert errors == [f"{AGENTS_DOCS}/{missing} does not exist"]


def test_pointer_check_rejects_an_orphan_file(
    tmp_path: pathlib.Path,
) -> None:
    _write_agents_docs(tmp_path)
    (tmp_path / AGENTS_DOCS / "orphan.md").write_text(
        "## An orphan block\n", encoding="utf-8")
    guide = "\n".join(starmap(_pointer_block, MOVED_BLOCKS))

    errors = pointer_errors(guide, tmp_path)

    assert errors == [f"no pointer names {AGENTS_DOCS}/orphan.md"]


def test_claude_md_is_within_the_size_cap() -> None:
    assert guide_size_error(GUIDE) is None


def test_claude_md_points_to_each_moved_block() -> None:
    assert not pointer_errors(GUIDE.read_text(encoding="utf-8"), REPO_ROOT)


def test_size_check_rejects_a_file_over_the_cap(
    tmp_path: pathlib.Path,
) -> None:
    guide = tmp_path / "CLAUDE.md"
    guide.write_bytes(b"x" * (MAX_GUIDE_BYTES + 1))

    assert guide_size_error(guide) is not None


def test_size_check_accepts_a_file_at_the_cap(
    tmp_path: pathlib.Path,
) -> None:
    guide = tmp_path / "CLAUDE.md"
    guide.write_bytes(b"x" * MAX_GUIDE_BYTES)

    assert guide_size_error(guide) is None
