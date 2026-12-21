## Environment of a loop worktree

A fresh worktree cannot run its own tests. The `gain-core`
entry of `uv.lock` names a release from PyPI, and CI never
installs that locked version. CI copies the wheel of the last
green gain `master` build into `dist/gain` and installs it
with `--upgrade-package gain-core`. The locked `gain-core`
cannot import the gain API that gpf `master` uses. `uv run`
syncs the environment to `uv.lock` before each command, so a
plain `uv run` puts the locked version back.

The loop gates refuse a proof that installs a package. Prepare
the environment of the worktree before the loop starts, in
this order:

1. Run `uv sync --frozen --all-packages --all-groups`.
2. Copy the current gain wheel into the ignored `dist/gain`
   of the worktree.
3. Run `uv pip install --python .venv/bin/python ./dist/gain/<current gain wheel>`.
4. Run every proof command with `uv run --no-sync`.

If `uv.lock` names a `+g<sha>` version of `gain-core` again,
`uv sync --frozen` in step 1 needs that exact wheel in
`dist/gain` and the option `--find-links ./dist/gain`.

The current gain wheel is the wheel that CI uses: the
`dist/core/*.whl` artifact of the last green
`iossifovlab/gain/master` build. CI tests gpf against that
wheel. If the artifact is not available, build the wheel at
the gain `master` commit of the last green
`iossifovlab/gain/master` build.

No gpf commit gates a gain change: once a breaking gain change
has a green gain `master` build, the next gpf build is red with
no gpf change, and a gpf PR's own CI run tests it against the
newest gain. When a downstream job (`gpf-web-e2e`,
`gpf-rest-client-integration`) turns red on the same gpf SHA
that was green before, compare the
`dist/gain/gain_core-*.whl` artifacts of the two upstream gpf
builds before you read the gpf diff. `gpf-web-e2e` runs only
after the `core` stage of the gpf build passes, so a gain break
leaves it stale and green, not red.

Do not add `--no-deps` to step 3. A newer gain can add
dependencies. On gpf#1100, `--no-deps` left out `pathspec`,
and the test suite failed at import.

To check that the current gain wheel is installed, run
`cd core && uv run --no-sync pytest tests/small/utils/test_variant_utils.py`.
The test fails at import with the locked `gain-core`, and it
passes after step 3.

The loop gates run each proof command from the worktree root.
Start each proof command in a new shell at the worktree root.
A command for one workspace member includes its own
`cd <member> &&`. Examples:

```bash
cd core && uv run --no-sync pytest -v -n 5 tests/small/
cd web_api && uv run --no-sync pytest -v -n 5 gpf_web/
```

Run the mypy commands of the Commands section of `CLAUDE.md`,
with `--no-sync` after `uv run`.
`core/tests/small/test_mypy_guides_match_jenkinsfile.py`
fails when a mypy command in `CLAUDE.md` or `README.md`
differs from its `mypyTarget`. The test does not read this
file.

The serial core small suite uses most of the 540-second
limit, so the gates run it with five pytest workers.
For the full core integration suite, panel gates use five
pytest workers within the 540-second limit. Run this command
from the prepared worktree root:

```bash
cd core && uv run --no-sync pytest -v -n 5 tests/integration/
```

Set `TMPDIR` and `XDG_CACHE_HOME` to run-specific directories
under the worktree's ignored `.tmp/` directory.

