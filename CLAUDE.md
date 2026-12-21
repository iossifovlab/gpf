# GPF Monorepo — Agent Guide

This file provides guidance to Claude Code when working
with code in this repository.

## Project Overview

GPF (Genotypes and Phenotypes in Families) is a system for
managing large databases of genetic variants and phenotypic
measurements from family collections (e.g., the Simons
Simplex Collection with ~2,600 autism families).

## Environment Setup

`uv` is the primary workflow — used by all four CI test
images (`core/`, `web_api/`, `federation/`,
`rest_client/Dockerfile`) and the production builder
(`web_api/Dockerfile.production`). Conda/Mamba is supported
for local development. CI consumes it in two places: the
docs-e2e suite (`docs_e2e/`) installs `gpf-web` with mamba,
and the nightly `gpf-duckdb-compat` job
(`Jenkinsfile.duckdb-compat`) installs `gpf-core` from the
conda dev channel, conda-forge and bioconda. The job fails
when the newest `gpf-core` of the dev channel does not
install. See
`README.md` for the conda setup commands.

The `gain` package lives in a separate repository
(<https://github.com/iossifovlab/gain>) and must be
checked out as a sibling. Unlike before, gain is **not**
a path source in `pyproject.toml`; it is consumed as a
wheel built by gain's CI and dropped into `dist/gain/`
(tb-eqh phase-5b — fixes the docker-layer-cache hazard
of `RUN git clone gain ... checkout master`).

```bash
# First-time bootstrap of a local checkout
git clone https://github.com/iossifovlab/gain.git ../gain
cd ../gain
uv build --package gain-core --out-dir ../gpf/dist/gain
cd ../gpf
uv sync --find-links ./dist/gain
```

The root `pyproject.toml` is a virtual coordinator
(`[tool.uv] package = false`); default `uv sync`
installs `gpf-core` + `gpf-web`. Common variants:

```bash
# Everything: all workspace members + every dev group
uv sync --find-links ./dist/gain --all-packages --all-groups

# A single workspace member
uv sync --find-links ./dist/gain --package gpf-federation --group dev
```

Run any command in the project's environment without
activation via `uv run` (canonical form — works in any
fresh shell, no activation required). Run each line in a
new shell at the repo root, because a `cd` stays in effect:

```bash
cd core && uv run pytest -v tests/small/
uv run ruff check --fix .
cd core && uv run mypy gpf
```

Manage dependencies via uv (don't edit `pyproject.toml`
deps directly; uv updates the lockfile in step):

```bash
cd core && uv add <dep>                  # runtime dep
cd core && uv add --group dev <dep>      # dev dep
cd core && uv remove <dep>
uv lock --upgrade                        # refresh whole lock
uv lock --upgrade-package <dep>          # refresh one
```

The conda `environment.yml` and `dev-environment.yml` are
generated from the workspace pyprojects: after any
dependency change (runtime, `dev` or `docs` group), run
`python scripts/conda_env.py` and commit the result.
`core/tests/small/test_conda_deps.py` fails when either is
stale.

After `git pull`, re-run `uv sync --find-links
./dist/gain`. After `git pull` in `../gain/`, rebuild the
gain wheel first (`uv build --package gain-core --out-dir
../gpf/dist/gain` from `../gain/`) unless you've enabled
the editable-gain override (see README.md → "Editable
gain for local development").

<important if="you change the production image, a conda recipe or `Jenkinsfile.release`">

Read `docs/agents/packaging.md`.
</important>

<important if="you run in a loop or panel-gate worktree, use `uv run --no-sync`, or a downstream job turns red on a gpf SHA that was green">

Read `docs/agents/loop-worktree.md`.
</important>

## Commands

### Testing

```bash
# Run a single test file
cd core && uv run pytest -v tests/small/path/to/test_file.py

# Run a test module
cd core && uv run pytest -v tests/small/module/

# Run GPF tests in parallel
cd core && uv run pytest -v -n 10 tests/

# Run GPF Web tests in parallel
cd web_api && uv run pytest -v -n 5 gpf_web/
```

Test markers in `core/pytest.ini`: genotype storage
(`gs_inmemory`,
`gs_duckdb`, `gs_duckdb_parquet`, `gs_schema2`,
`gs_parquet` and `no_gs_*` exclusion variants) and GRR
(`grr_rw`, `grr_ro`, `grr_full`, `grr_http`, `grr_tabix`).

All tests run with `PYTHONHASHSEED=0`.

In a test of a guard, for example a 403 check, give each mock
method that the unguarded path calls a concrete return value
(`helper.get_count.return_value = 0`). A red probe or a TDD red
step removes the guard, and the view then serializes a bare
`Mock` into the DRF response: the process grew past 3 GB in
19 s and was killed. Without the guard, the test must fail
fast, not hang.

The `docs_e2e/` guide-accuracy suite has its own agent guide —
**`docs_e2e/CLAUDE.md`**. Key rule: it is container/runtime-only, so
static checks miss fixture-wiring bugs — **always run it locally in the
driver container before committing** (recipe there).

### Linting and Type Checking

Run each command in a new shell at the repo root, because a
`cd` stays in effect:

```bash
# Ruff linting (fast, primary linter)
uv run ruff check --fix .

# Type checking (slow, 2-5 minutes)
cd core && uv run mypy gpf
cd web_api && uv run mypy --config-file mypy.ini \
    -p gpf_web -p common_reports_api -p datasets_api \
    -p enrichment_api -p family_api -p gene_profiles_api \
    -p gene_scores -p gene_sets -p gene_view -p genomes_api \
    -p genomic_scores_api -p genotype_browser -p gpf_instance \
    -p gpfjs -p groups_api -p measures_api -p person_sets_api \
    -p pheno_browser_api -p pheno_tool_api -p query_base \
    -p query_state_save -p studies -p user_queries \
    -p users_api -p utils
```

Config: `ruff.toml` (line-length: 80, target: py312),
`mypy.ini` (strict, Django plugin via django-stubs).

CI also runs pylint, and its quality gate turns the build
UNSTABLE on one finding of ruff, mypy or pylint (see the
header of the `Jenkinsfile`). Run pylint before a push, from
the package directory, with the `pylintrc` that CI picks: the
package's own, else the root one. For example
`cd core && uv run pylint --rcfile=pylintrc --recursive=y gpf`.
The gate counts messages, not the score, so a run rated
10.00/10 can still fail it. pylint's `cyclic-import` reads
imports inside functions too, so a lazy import does not hide a
cycle: remove the import edge instead.

**Suppress ruff with `# ruff: ignore[rule-name]`, not
`# noqa`.** Ruff 0.16 deprecated both spellings this repo
used to rely on — `# noqa: ARG002` comments and rule *codes*
in `ruff.toml` selectors — and reports them as
`noqa-comments` / `rule-codes-in-selectors`. The whole tree
was converted in one pass, so a new `# noqa` is now the odd
one out and CI will flag it. The rule *name* goes in the
brackets (`unused-method-argument`, not `ARG002`); the old
code is kept in a trailing comment beside each `ruff.toml`
entry so grepping for a code quoted in an old commit or
issue still lands on the right row.

Two things to know about the new spelling. Ruff parses the
literal text `# noqa` wherever it appears in a comment, so
prose *mentioning* a directive emits an "Invalid `# noqa`
directive" warning — write "the E402 directive", not the
directive itself. And a trailing suppression can be dropped
by ruff's own fixer when it reformats the statement under it
across multiple lines, so re-read the diff after a `--fix`
run.

Ruff 0.16 also dropped rule codes from every *text* output
format, which is why CI writes `--output-format=json` and
`scripts/convert_ruff_output.py` renders the flake8 syntax
Warnings NG parses — see the `Jenkinsfile`.

### Pre-commit Hook

```bash
cp pre-commit .git/hooks/
```

The pre-commit hook runs `ruff check` (ignoring FIX
warnings) on staged `.py` files.

### Documentation (`docs/`)

The Sphinx user docs (rendered at
<https://iossifovlab.com/gpfdocs/>) live in `docs/`. The
build pulls auto-generated module + REST-route trees from
`core/gpf` and `web_api/gpf_web`; it also `git clone`s
`iossifovlab/gpf-getting-started` into the repo root for
`literalinclude` examples.

```bash
# Install Sphinx toolchain
uv sync --group docs --find-links ./dist/gain

# Build HTML + tarball
bash docs/build_docs.sh
open docs/build/html/index.html
```

The Jenkinsfile has `Build docs` (every branch) and
`Deploy docs` (master only, ansible to iossifovlab.com).
Pre-move history lives in `iossifovlab/gpf_documentation`.

<important if="you start the `docker compose` test services, or diagnose a red or flaky Jenkins job">

Read `docs/agents/ci-infrastructure.md`.
</important>

## Deferred branch deletion

A delete at merge time can stop a downstream job before it runs, because the branch build starts these jobs with `wait: false` and each one reads the branch after it leaves the Jenkins queue.

```
jenkins: https://nemo.seqpipe.org
status-context: continuous-integration/jenkins/branch
jobs: gpf-web-e2e, gpf-federation-integration, gpf-rest-client-integration, gpf-docs-e2e
sha-parameter: COMMIT_SHA
fallback-minutes: 15
```

## Architecture

### Dependency Direction

Strict layering (the `gain` package lives in
<https://github.com/iossifovlab/gain>):

```
gain  ←  gpf  ←  gpf_web
```

The `gpf` package must **never** import from `gpf_web`.
The import-linter contract
`gpf-core-imports-nothing-from-gpf-web` in
`core/.importlinter` enforces that rule, and
`core/tests/small/test_import_contracts.py` runs each
contract of the file under pytest. The
`gpf-core-imports-nothing-from-gpf-web` contract lists every
top-level package of `web_api/gpf_web`: add a new app there.
A second contract, of type `acyclic_siblings`, stops a new
import cycle among the direct subpackages of `gpf`. Its
`ignore_imports` list is the baseline of the cycles of
today: a fix of a cycle deletes entries, and nobody adds one.
`gain` must **never** import from `gpf` or `gpf_web` —
that rule is enforced by pytestarch tests in the gain
repository.
A change that needs both repos lands in `gain` first. `gpf`
consumes the change after a gain release or a gain wheel
build.

### Package Structure

- **`core/`** — GPF core library: genotype storage,
  studies, pedigrees, pheno, import tools, query API.
  Python package: `gpf`. Depends on `gain`.
- **`web_api/`** — Web application: Django REST API on
  top of GPF. Python package: `gpf_web`. Depends on
  `gpf` and `gain`.
- **`federation/`** — federated query support
- **`rest_client/`** — REST API client library

The `gain` package and its annotator plugins
(`gain_spliceai_annotator`, `gain_vep_annotator`,
`gain_demo_annotator`) live in the separate
[`iossifovlab/gain`](https://github.com/iossifovlab/gain)
repository.

<important if="you need the map of the `core/gpf/` subpackages, the entry points or the CLIs">

Read `docs/agents/core-reference.md`.
</important>

<important if="you work in `web_api/gpf_web/`: a Django app, a REST endpoint or `QueryBaseView`">

Read `docs/agents/web-api-reference.md`.
</important>

### Test Structure

`core` uses a `tests/small/` vs `tests/integration/`
split:
- `tests/small/` — unit/fast tests (default for
  development and CI)
- `tests/integration/` — tests requiring external
  services or longer runtime

`web_api` unit tests live inside each Django app:
`web_api/gpf_web/<app>/tests/`
Integration tests are in `web_api/gpf_web_tests/integration/`.

Key conftest patterns:
- **`grr_scheme` parametrization** — tests tagged with
  `grr_rw`, `grr_full`, `grr_http`, `grr_tabix` markers
  are automatically parametrized across GRR protocols
  (inmemory, file, s3, http). Enable S3/HTTP with
  `--enable-s3-testing` / `--enable-http-testing`.
- **`genotype_storage_factory` parametrization** — tests
  tagged with `gs_*` markers run against the appropriate
  storage backends.

## Key Dependencies

- **Python >=3.12** (images run 3.13), Django 5.2, DRF 3.16
- **DuckDB 1.5 and 2** — primary embedded storage. gpf
  supports DuckDB 1.5 and DuckDB 2 (`duckdb>=1.5,<3`;
  `uv.lock` pins 1.5). Each database file that gpf writes
  uses the storage version `v1.0.0`: open every connection
  with `gpf.utils.duckdb_connect`. In the same process, a
  plain `duckdb.connect` to a file that gpf holds open raises
  `ConnectionException`. A host without AVX2 needs
  `duckdb<2`, because the DuckDB 2 wheels stop with SIGILL
  there
- **pandas 3.1**, **numpy 2.2**, **pyarrow >=18** — data
  analysis
- **pysam 0.23** — SAM/BAM file handling
- **pydantic 2.8** — data validation
- **lark 1.2** — parsing (GRR search grammar)
- **fsspec / s3fs** — filesystem abstraction + S3 access
- Dev: **ruff 0.16**, **mypy 1.15**, **pytest**,
  **pytest-xdist**

## Django Settings

Settings files in `web_api/gpf_web/gpf_web/`:

- `default_settings.py` — base settings (all others
  import from here)
- `settings.py` — local development
- `test_settings.py` — pytest
  (`DJANGO_SETTINGS_MODULE`)
- `gunicorn_settings.py` — production gunicorn
- `mypy_settings.py` — mypy django-stubs config
- `eager_settings.py` — eager study loading
- `remote_settings.py` — remote/deployed settings
- `wgpf_settings.py` — wgpf CLI settings
- `silk_settings.py` — Django Silk profiler

`wgpf run` sets `DISABLE_PERMISSIONS = True` (`wgpf.py` and
`wgpf_settings.py`), so anonymous requests see every dataset.
A test of authentication or dataset permissions uses
`wdaemanage runserver`, whose settings enforce permissions.

Before you change how a setting parses an environment
variable, read what each deployment sends:
`gpf-infra/templates/env.j2` sends `True` or an empty string,
`data-sfari-management/deployment/deploy-gpf.yaml` renders the
values of its `env` block, and
`rest_client/docker-compose-integration.yaml` sets
`WDAE_DEBUG=true` in lower case. Work out the value before and
after the change for each of them: a parse that looked
backward compatible would have turned TLS on for an empty
string.

<important if="you change code, a template, a `package.json`, `overrides` or `package-lock.json` of `web_ui/` or `web_e2e/`, or you triage an npm bump">

Read `docs/agents/web-ui-npm.md`.
</important>

