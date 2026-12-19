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

### Production image: wheels-only invariant (tb-qp5)

`web_api/Dockerfile.production` enforces a **wheels-only**
install via `uv pip install --only-binary=:all:
--no-binary=mysqlclient`. Any transitive dep without a
manylinux_x86_64 wheel for the `PYTHON_IMAGE` interpreter
(currently cp313) fails the build loudly
instead of silently growing source-build residue and
inflating cold-build time. `mysqlclient` is the one
documented exception (no manylinux wheel exists on PyPI;
it builds against `libmariadb-dev` installed in the same
builder stage).

To exempt another dep: add it to the `--no-binary=` list
in `web_api/Dockerfile.production` with a justification
comment alongside the mysqlclient note. Don't drop
`--only-binary=:all:` — the strict default is the whole
point of the invariant.

The four CI test Dockerfiles (`core/`, `web_api/`,
`federation/`, `rest_client/Dockerfile`) intentionally do
**not** set `--only-binary=:all:`. They install workspace
members from path sources via `uv sync`, which requires
hatchling to build the package metadata — strict
wheels-only would fail by design there.

### Conda packaging: gpf-web bundles the SPA

The `gpf-web` conda recipe
(`web_api/conda-recipe/recipe.yaml`) bundles the Angular SPA
into the installed Django app at
`<site-packages>/gpfjs/static/gpfjs/gpfjs/` — note the install
prefix is `gpfjs/`, NOT `gpf_web/gpfjs/`: hatchling's
`[tool.hatch.build.targets.wheel] packages` directive in
`web_api/pyproject.toml` lifts each app to the top level.
The `gpfjs/views.py` `index` view probes
`finders.find("gpfjs/gpfjs/index.html")` and falls back to
`templates/gpfjs/empty/empty.html` only when nothing's there
— so a conda install gets the live SPA, a plain
`pip install` of the wheel gets the empty fallback.

The bundle is **conda-only**. The wheel stays SPA-free
because `web_api/Dockerfile.production` consumes the same
wheel and pairs it with the apache-served `gpf-web-ui`
image; duplicating the SPA into the wheel would inflate the
backend image without changing what's served.

CI flow (master multibranch — `Jenkinsfile`):

1. `web_ui` stage builds the SPA with
   `npm run build -- --configuration conda --base-href '/gpfjs/' --deploy-url '/static/gpfjs/gpfjs/'`
   and packages `web_ui/dist/gpfjs/` as
   `dist/web_ui/gpfjs-spa.tar.gz`.
2. `Conda packages` stage extracts the tarball back into
   `dist/web_ui/gpfjs/` (with `--strip-components=1` to drop
   the leading `gpfjs/` prefix the tar carries), then iterates
   the recipes in order `core federation rest_client web_api`.
   The web_api recipe lists the extracted SPA tree as a
   required `source:` with `target_directory: gpfjs-spa-src`
   and asserts `index.html` exists post-copy; missing tree
   fails the recipe loudly. The ordering means a SPA-side
   regression doesn't block the other three artefacts.
   (Feeding the tarball directly to rattler-build does not
   work — it auto-extracts `.tar.gz` `path:` sources with an
   undocumented strip-top-level behaviour, so we control the
   extraction explicitly in the Jenkinsfile.)
3. `archiveArtifacts` includes
   `dist/web_ui/gpfjs-spa.tar.gz` with `fingerprint: true`,
   mirroring the gain wheel pattern so the release pipeline
   can find it later.

Release flow (`Jenkinsfile.release`): `Fetch upstream
artefacts` copies the SPA tarball (alongside
`dist/base-images.lock` and `dist/gain/*.whl`) from the
master CI build matching the tagged commit, then
`Build conda packages` uses it — same reordered loop.
No re-build, so the released conda's SPA is byte-identical
to what master CI tested with.

For the local-build three-step (when iterating on the recipe
itself), see `README.md` → "Conda packaging".

The `--deploy-url '/static/gpfjs/gpfjs/'` baked into the
build hardcodes the SPA's asset URLs to assume
`STATIC_URL == '/static/'`. Don't change Django's
`STATIC_URL` for conda-installed gpf-web without rebuilding
the SPA with a matching deploy-url.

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
cd core && uv run --no-sync mypy gpf
cd web_api && uv run --no-sync mypy --config-file mypy.ini \
    -p gpf_web -p common_reports_api -p datasets_api \
    -p enrichment_api -p family_api -p gene_profiles_api \
    -p gene_scores -p gene_sets -p gene_view -p genomes_api \
    -p genomic_scores_api -p genotype_browser -p gpf_instance \
    -p gpfjs -p groups_api -p measures_api -p person_sets_api \
    -p pheno_browser_api -p pheno_tool_api -p query_base \
    -p query_state_save -p studies -p user_queries \
    -p users_api -p utils
```

The `-p` list is the `mypyTarget` of the `web_api` stage
(`pkg: 'gpf_web'`) in the `Jenkinsfile`.
`core/tests/small/test_mypy_guides_match_jenkinsfile.py`
fails when a mypy command in `CLAUDE.md` or `README.md`
differs from its `mypyTarget`.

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

### Test Infrastructure (Docker)

Some tests require external services. Start them with:

```bash
docker compose up -d
```

Services defined in `docker-compose.yaml`:
- **s3** (RustFS, the same pinned image as gain's fixture;
  host ports 29000/29001, `S3_HOST` default
  `localhost:29000`) — S3-compatible object storage for the
  `--enable-s3-testing` tests; credentials
  `minioadmin/minioadmin`, bucket `test-bucket`, created by
  the one-shot `s3-setup` service
- **Apache httpd** (port 28080) — HTTP fixture server for
  `grr_http` tests; serves
  `core/tests/.test_grr/`

The `apache` service has no healthcheck, so in CI the core
tests can start before it is up. Then the build is FAILURE
with `failCount: 0`, a low `totalCount`, and no
`reports/core/pytest.xml` or `dist/core/*.whl`. Read
`reports/core/network-diagnostic.txt` (it is archived on green
builds too): apache `Up 2 seconds` next to a healthy `s3`
marks this race. Re-run the build; do not debug the diff.

The stage `Build & push prod images` pulls its base images from
Docker Hub with no retry. A Docker Hub timeout there fails a
build whose tests and artifacts all passed, and the downstream
triggers after it (`gpf-web-e2e`, the integration jobs) do not
run for that SHA. Read that stage's log before you suspect the
commit, and re-run.

A compose-stack CI job that ran many times slower than its
neighbours, for example a `ReadTimeout` in
`gpf-rest-client-integration`, is often a slow agent, not the
diff. Cap the write IOPS of the backend service in a compose
override to reproduce it: `blkio_config: {device_write_iops:
[{path: <device of the Docker root>, rate: 20}]}`. On piglet the
device is `/dev/dm-4`. A rate of 20 gave a 2-of-2 local repro of
the timeout (gpf#1033); 10 is too low for the backend to get
healthy. A missing SQLite `-wal` file proves nothing, because
the file goes away when the last connection closes: check
`PRAGMA journal_mode` on the live DB.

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

### Plugin System

GPF uses Python entry points for extensibility. Entry
points provided by the external `gain` package
(`gain.genomic_resources.plugins`,
`gain.genomic_resources.implementations`,
`gain.annotation.annotators`) are documented in the gain
repo.

**Defined in `core/pyproject.toml`:**

1. **`gain.genomic_resources.plugins`** —
   GPFInstanceContextProvider (gpf hooks into the gain
   plugin system; the entry point lives here because the
   provider references gpf-core code)
2. **`gain.genomic_resources.implementations`** —
   enrichment backgrounds (gene weights, Samocha)
3. **`gpf.genotype_storage.factories`** — inmemory,
   duckdb (standard, parquet, S3, S3 parquet),
   parquet
4. **`gpf.import_tools.storages`** — import storage
   backends matching each genotype storage type
   (schema2, inmemory, duckdb variants, parquet)

**Defined in `web_api/pyproject.toml`:**

3. **`console_scripts`** — `wgpf` (web server launcher),
   `wdaemanage` (Django management wrapper)

### GPF Core Submodules (`core/gpf/`)

- **`gpf_instance/`** — `GPFInstance` class: central
  coordinator that wires together all GPF components
  (config, GRR, gene models, genome, annotation, pheno,
  studies, storages)
- **`gpf_instance_plugin/`** — genomic context provider
  plugin for GPFInstance
- **`configuration/`** — config parser + validation
  schemas (GPF instance YAML config)
- **`genotype_storage/`** — factory + registry for
  pluggable storage backends
- **`duckdb_storage/`** — DuckDB genotype storage
  (variants: standard, parquet, S3, S3 parquet)
- **`parquet_storage/`** — Parquet-based genotype storage
- **`inmemory_storage/`** — in-memory genotype storage
- **`schema2_storage/`** — schema2 import storage
- **`parquet/`** — low-level Parquet schema utilities
- **`variants/`** — variant data structures (family
  variant, summary variant)
- **`variants_loaders/`** — loaders for VCF, DAE, denovo,
  CNV file formats
- **`studies/`** — study and dataset management
- **`pedigrees/`** — family/pedigree handling
- **`person_sets/`** — person set definitions + builders
- **`person_filters/`** — person-level query filters
- **`query_variants/`** — query API + query runners
- **`import_tools/`** — data import pipelines + CLI
- **`pheno/`** — phenotypic data import, storage, and
  browser
- **`pheno_tool/`** — phenotypic analysis tool
- **`enrichment_tool/`** — gene enrichment analysis +
  resource implementations
- **`gene_profile/`** — gene profile DB, generation,
  export, DuckDB conversion
- **`gene_sets/`** — denovo gene sets DB + gene sets DB
- **`genomic_scores/`** — genomic scores registry
- **`common_reports/`** — common report generation
- **`testing/`** — test fixture helpers (import utilities)
- **`tools/`** — CLI tools (ped2ped, draw_pedigree,
  liftover, format converters, validation runner)
- **`utils/`** — shared utilities

### GPF Web Structure (`web_api/gpf_web/`)

The web layer is a Django project. The Django project
package is `web_api/gpf_web/gpf_web/` (settings, urls, wsgi).
Django apps sit at `web_api/gpf_web/<app_name>/`.

**Django apps (INSTALLED_APPS order):**

- **`gpfjs`** — SPA static files + index view
- **`utils`** — OAuth2 authentication, pagination helpers
- **`gene_scores`** — gene scores REST API
- **`gene_sets`** — gene sets REST API
- **`datasets_api`** — dataset listing + permissions
- **`genotype_browser`** — variant query/browse endpoints
- **`enrichment_api`** — enrichment analysis endpoints
- **`measures_api`** — phenotypic measures endpoints
- **`pheno_browser_api`** — phenotype browser endpoints
- **`pheno_tool_api`** — phenotype analysis tool
  endpoints
- **`common_reports_api`** — common report endpoints
- **`users_api`** — user management + auth (defines
  custom `WdaeUser` model via `AUTH_USER_MODEL`)
- **`groups_api`** — group/permission management
- **`query_state_save`** — saved query states
- **`user_queries`** — user query history
- **`gpf_instance`** — `WGPFInstance` singleton (wraps
  `GPFInstance`), extension system, instance endpoints

**Apps used via URL routing but not in INSTALLED_APPS:**

- **`gene_profiles_api`** — gene profile data endpoints
- **`gene_view`** — gene-level view endpoints
- **`genomes_api`** — genome/reference data endpoints
- **`genomic_scores_api`** — genomic scores endpoints
- **`family_api`** — family data endpoints
- **`person_sets_api`** — person set endpoints

**Shared modules (not Django apps):**

- **`query_base/`** — `QueryBaseView` base class for all
  variant query endpoints (provides OAuth2 auth +
  dataset permission checks)
- **`studies/`** — `QueryTransformer`,
  `ResponseTransformer`, `WDAEStudy`/`WDAEStudyGroup`
  wrappers

**Key patterns:**
- `QueryBaseView` — base class for variant query
  endpoints (in `query_base/`)
- `StreamingHttpResponse` — used for large result sets
- `WGPFInstance` — web-layer singleton wrapping
  `GPFInstance`
- OAuth2 toolkit for multi-tenant authentication
- Tests live inside each app: `<app>/tests/`

### REST API URL Structure

All endpoints under `/api/v3/`:

| Prefix | App |
|---|---|
| `/api/v3/datasets` | `datasets_api` |
| `/api/v3/genotype_browser` | `genotype_browser` |
| `/api/v3/enrichment` | `enrichment_api` |
| `/api/v3/gene_scores` | `gene_scores` |
| `/api/v3/gene_sets` | `gene_sets` |
| `/api/v3/measures` | `measures_api` |
| `/api/v3/pheno_tool` | `pheno_tool_api` |
| `/api/v3/pheno_browser` | `pheno_browser_api` |
| `/api/v3/common_reports` | `common_reports_api` |
| `/api/v3/genomic_scores` | `genomic_scores_api` |
| `/api/v3/gene_profiles` | `gene_profiles_api` |
| `/api/v3/gene_view` | `gene_view` |
| `/api/v3/genome` | `genomes_api` |
| `/api/v3/families` | `family_api` |
| `/api/v3/person_sets` | `person_sets_api` |
| `/api/v3/query_state` | `query_state_save` |
| `/api/v3/user_queries` | `user_queries` |
| `/api/v3/instance` | `gpf_instance` |
| `/api/v3/users/...`, `/api/v3/groups/...` | `users_api`, `groups_api` |
| `/o/` | OAuth2 provider |

### Data Flow

```
REST Request → GPF Web Django App
    → QueryBaseView (OAuth2 auth + dataset permissions)
    → QueryTransformer (request normalization)
    → GPF Core (GPFInstance / study)
        → Genotype Storage (DuckDB / Parquet)
        → Annotation Engine
        → Genomic Resource Repository
    → ResponseTransformer (result formatting)
  → StreamingHttpResponse
```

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

### CLI Tools

CLIs from the external `gain` package (`grr_manage`,
`grr_browse`, `annotate_columns`, `annotate_vcf`,
`annotate_doc`, `annotate_variant_effects`,
`annotate_variant_effects_vcf`) are documented in the
[`iossifovlab/gain`](https://github.com/iossifovlab/gain)
repository.

**core CLIs:**
- `import_tools` / `import_genotypes` — genotype data
  import
- `pheno_import` / `build_pheno_browser` /
  `update_pheno_descriptions` — phenotype tools
- `generate_gene_profile` /
  `convert_gene_profile_to_duckdb` — gene profiles
- `gpf_validation_runner` — instance validation
- `gpf_instance_adjustments` — instance adjustments
- `ped2ped`, `draw_pedigree` — pedigree utilities
- `denovo_liftover`, `dae_liftover`, `cnv_liftover`,
  `vcf_liftover` — liftover tools
- `denovo2vcf`, `dae2vcf`, `vcf2tsv` — format converters
- `simple_study_import` — simplified study import
- `generate_common_report` — common reports
- `generate_denovo_gene_sets` — denovo gene sets
- `enrichment_cache_builder` — enrichment cache

**web_api CLIs:**
- `wgpf` — GPF web server launcher
- `wdaemanage` — Django management command wrapper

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

## web_ui npm dependencies

- An `overrides` entry in `web_ui/package.json` can hold a
  transitive package below its patched version. Grep
  `overrides` for the flagged package first, and raise the
  override rather than delete it.
- The `@angular/*` framework packages peer-pin each other to
  one exact version, so they move as a unit. When
  `npm install --package-lock-only` fails with ERESOLVE on the
  old locked nodes, delete the `node_modules/@angular/*` and
  `node_modules/@angular-devkit/*` entries (nested ones too)
  from `package-lock.json` and run it again; do not use
  `--force` or `--legacy-peer-deps`. Target the newest patch
  of the minor line: optional peers resolve to it, so an
  older patch fails with ERESOLVE. `@angular/cdk` and
  `@angular/material` have their own release line.
- Dependabot locks with npm 11.5 or later, which leaves an
  unmet optional peer out of the lock. The npm of the Node
  image in `web_ui/Dockerfile` (`ARG NODE_VERSION`) can be
  older and then rejects the lock at `npm ci` with
  `Missing: <pkg> from lock file`. Check a lock with that npm,
  for example `npx -y npm@<ci version> ci --dry-run
  --ignore-scripts` in a copy of `web_ui/package.json` and
  `web_ui/package-lock.json`, and relock with it.
- An exact pin in `overrides` makes `npm update <pkg>` a
  no-op: npm says "up to date" and the lock does not move. Raise
  the pin, then run `npm install --package-lock-only
  --include=optional`. `npm update` also skips an optional
  transitive package, for example `mermaid` under `ngx-markdown`,
  unless you pass `--include=optional`.
- Never move every consumer to `brace-expansion` 5.x with one
  override. Either override `minimatch` and `brace-expansion` as
  a matched pair (`web_e2e`), or split the `brace-expansion`
  selector by major, so each consumer keeps a compatible version
  (`web_ui`). `brace-expansion` 5.x exports an
  object, not a function, so minimatch 3.x to 9.x fail only on a
  brace pattern (`expand is not a function`). Pairs: minimatch
  3.x with `brace-expansion` ^1 or ^2, 5.x and 9.x with ^2,
  10.2.6 or later with ^5. `web_ui` has minimatch 10 at the top
  level, but cannot override `minimatch` to 10 for every consumer.
  eslint 9 keeps a nested minimatch 3.x, because it imports a
  default export that minimatch 9 and later do not have. So
  `web_ui` keeps the split overrides
  `brace-expansion@<5` and `brace-expansion@>=5`, and `web_e2e`
  (eslint 8) can use 5.x everywhere. Smoke-test a brace pattern
  such as `{a,b}.spec.ts`, not only a plain glob.
- Prefer an open selector such as `pkg@<5` to an exact one such
  as `pkg@^1.1.7`. An exact selector stops matching when a parent
  raises its range, and the old version comes back with no
  warning.
- `ng lint` does not type-check the templates. `ng build` does
  (`strictTemplates: true`), so a change to the type of an
  `@Input()` needs `npx ng build`. Jest and `tsc --noEmit` miss
  template errors too.
- `npm view <pkg> version` gives the latest release, not the
  patch on your major: read `first_patched_version` from the
  alert. `web_ui/package-lock.json`,
  `web_e2e/package-lock.json` and `uv.lock` get alerts
  separately.

