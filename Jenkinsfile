// Jenkins pipeline for the GPF monorepo.
//
// Runs per-sub-project CI in parallel. Each project:
//   1. Builds its Dockerfile image from the repo root build context.
//   2. Inside the container, runs ruff, mypy, pylint, and pytest. ruff /
//      mypy / pylint write text reports to /reports; pytest writes JUnit
//      XML + Cobertura coverage.
//   3. Publishes pytest's JUnit + coverage via `junit` and `recordCoverage`,
//      and the lint reports via `recordIssues` (Warnings Next Generation
//      plugin) with a `TOTAL > 0 → unstable` quality gate.
//
// Result mapping:
//   - pytest test failure  → stage exits non-zero  → build FAILURE
//   - mypy / ruff / pylint findings  → recordIssues quality gate  → build
//     UNSTABLE (the stage's exit code is unaffected)
//
// `recordIssues` keeps the lint findings in their own "Issues" tab in
// Jenkins, separate from the "Tests" tab, which makes the FAILURE-vs-
// UNSTABLE distinction visible at a glance.

def runProject(Map args) {
    String name           = args.name                          // dir name, e.g. "core"
    String pkg            = args.pkg                           // importable Python package, e.g. "gpf"
    String tests          = args.tests                         // pytest target relative to project dir
    String mypyTarget     = args.mypyTarget ?: pkg
    String mypyExtra      = args.mypyExtra ?: ''               // e.g. "--config-file /workspace/mypy.ini"
    String pytestArgs     = args.pytestArgs ?: ''              // e.g. "-n auto"
    boolean skipPytest    = args.skipPytest ?: false           // true → only lint, no pytest
    String dockerRunExtra = args.dockerRunExtra ?: ''          // extra flags for `docker run` (network, -v, -e, ...)
    String distName       = name.replace('_', '-')
    String distPkg        = args.distPkg ?: "gpf-${distName}"  // PyPI-style name, e.g. "gpf-rest-client"
    String imageTag       = "gpf-${distName}-ci:${env.CI_TAG}"
    // CRAP table of ${pkg} from crapper (#1187). Off by default: only
    // the core image carries crapper. The LCOV report comes from the
    // same pytest run as the Cobertura one, at the path that crapper
    // reads under its project root.
    boolean crap          = args.crap ?: false
    String crapRoot       = "/workspace/${name}"
    String lcovReport     = crap ?
        "--cov-report=lcov:${crapRoot}/target/coverage/python/lcov.info" : ''
    // Keep this text free of apostrophes: it lands inside the
    // single-quoted sh -c string below. The Python files of the
    // package are named one by one, because crapper has no exclude
    // option. The list leaves out _version.py, which coverage omits
    // too, so it would show as a row at 0%. The exit code of crapper
    // does not reach pytest_exit: the report never changes the build
    // result. The echo also prints the line count of crap.txt. The
    // count includes the header lines of crapper, so it is not the
    // number of function rows: zero lines means no report.
    // scripts/crap_report_html.py renders crap.txt as crap.html, which
    // the top-level post block publishes as the CRAP report page. The
    // page also ranks the functions by CRAP times the churn of their
    // file, from the git log that the Prepare workspace stage writes.
    // The source root maps each namespace to its file.
    // core/tests/small/test_crap_churn.py tests this text.
    String crapStep       = !crap ? '' : """
                crap_start=\$(date +%s)
                crapper --use-existing-coverage --root ${crapRoot} \\
                    \$(find ${pkg} -name "*.py" ! -name _version.py | sort) \\
                    > /reports/crap.txt
                crap_exit=\$?
                crap_lines=\$(wc -l < /reports/crap.txt)
                echo "crapper: exit \$crap_exit, took \$((\$(date +%s) - crap_start)) s, \$crap_lines lines in crap.txt"
                python /workspace/scripts/crap_report_html.py \\
                    /reports/crap.txt /reports/crap.html \\
                    /reports/crap_churn_log.txt ${crapRoot}
"""

    String pytestBlock = skipPytest ? '''
                # pytest is skipped for this stage — see runProject() call
                # for context.
                pytest_exit=0
''' : """
                # pytest IS gating: its exit code is the only thing that
                # propagates out of this script and decides FAILURE vs
                # SUCCESS for the stage.
                pytest ${pytestArgs} \\
                    --junitxml=/reports/pytest.xml \\
                    --cov=${pkg} --cov-branch \\
                    --cov-report=xml:/reports/coverage.xml ${lcovReport} \\
                    ${tests}
                pytest_exit=\$?
                # Rewrite container-absolute <source>/workspace/...</source> to a
                # path relative to the Jenkins workspace so recordCoverage can
                # resolve source files.
                sed -i "s#<source>/workspace/\\([^<]*\\)</source>#<source>\\1</source>#g" \\
                    /reports/coverage.xml 2>/dev/null || true
"""

    sh label: "Build ${name} image", script: """
        docker build -f ${name}/Dockerfile \\
            --build-arg PYTHON_IMAGE=${env.PYTHON_IMAGE} \\
            -t ${imageTag} .
    """

    // Mount .git read-only so hatch-vcs can derive the version during
    // `uv build`. .git is excluded from the Docker build context via
    // .dockerignore, which keeps the test image small and cacheable;
    // it's only needed at distribution-build time.
    //
    // The container stays root (the image's /workspace, where mypy,
    // pytest and uv write their caches, is root-owned), so it hands
    // what it wrote into the bind mounts back to the agent on ANY exit
    // — the end-of-run ownership assertion in the top-level post
    // fails the build otherwise (#1031).
    sh label: "Run ${name} CI", script: """
        mkdir -p reports/${name} dist/${name}
        docker run --rm \\
            -e DOCKER_USER="\$(id -u):\$(id -g)" \\
            -v \$PWD/reports/${name}:/reports \\
            -v \$PWD/dist/${name}:/dist \\
            -v \$PWD/.git:/workspace/.git:ro \\
            ${dockerRunExtra} \\
            ${imageTag} \\
                sh -c '
                give_back() { chown -R "\$DOCKER_USER" /reports /dist; }
                trap give_back EXIT
                # ruff / mypy / pylint are non-gating: --exit-zero or `|| true`
                # ensures their non-zero exit codes never propagate. Their
                # findings end up in /reports as text and are picked up by
                # `recordIssues` in the post hook → UNSTABLE quality gate.
                # JSON, not `concise`: ruff 0.16 deprecated rule CODES in
                # favour of names and dropped them from every TEXT format
                # (`concise` now emits `file:line:col: line-too-long: ...`).
                # The flake8() parser in publishReports wants an
                # `E501`-shaped token and matches nothing without one --
                # silently, so the Issues tab would just look clean. JSON
                # is the one format that still carries `code`;
                # publishReports renders the flake8 line from it.
                ruff check --exit-zero --output-format=json . \\
                    > /reports/ruff.json
                mypy ${mypyExtra} ${mypyTarget} \\
                    > /reports/mypy.txt 2>&1 || true
                pylint_rcfile=/workspace/${name}/pylintrc
                if [ ! -f "\$pylint_rcfile" ]; then
                    pylint_rcfile=/workspace/pylintrc
                fi
                # --recursive=y is what makes the web_api stage Django
                # layout (a gpf_web/ directory containing multiple
                # Django apps as peer packages) lintable end-to-end; for
                # the other stages it is a no-op.
                pylint --rcfile="\$pylint_rcfile" \\
                       --output-format=parseable \\
                       --recursive=y \\
                       --exit-zero ${pkg} > /reports/pylint.txt
${pytestBlock}${crapStep}
                # Build wheel + sdist for this project. hatch-vcs reads the
                # mounted .git to produce a proper PEP 440 version.
                uv build --package ${distPkg} --out-dir /dist
                chmod -R a+rw /reports /dist
                exit \$pytest_exit
            '
    """
}

def publishReports(String name) {
    // pytest results — `junit` marks UNSTABLE on test failures, but the
    // stage already exited with the pytest exit code so a failure here
    // surfaces as FAILURE.
    junit allowEmptyResults: true, testResults: "reports/${name}/pytest.xml"

    // Coverage is NOT recorded here. It's all recorded in the top-level
    // post.always instead, so we control the ORDER in which the actions
    // register: the multibranch "Coverage" column (Coverage plugin's
    // CoverageMetricColumn) shows the *first-registered* CoverageBuildAction
    // and has no id selector, so the combined report must register first to
    // own the column. Recording per-project here (in parallel post blocks)
    // would register them in stage-completion order and the column would show
    // whichever finished first, not the combined number.

    // ruff writes JSON (the only 0.16 format that still carries rule
    // codes); render it as the flake8 syntax the parser below expects.
    // Runs on the agent rather than in the CI image so the conversion
    // lives in one place instead of in every project Dockerfile.
    sh """
        python3 scripts/convert_ruff_output.py \\
            reports/${name}/ruff.json reports/${name}/ruff.txt
    """

    // Static-analysis findings (ruff / mypy / pylint) — separate per-tool
    // record so each gets its own "Issues" tab and trend chart. Quality
    // gate marks the build UNSTABLE if any new finding appears; FAILURE
    // is reserved for pytest test failures (and stage script errors).
    recordIssues(
        enabledForFailure: true,
        aggregatingResults: false,
        tools: [
            // Warnings NG doesn't ship a `ruff` parser on this Jenkins
            // instance, so ruff findings go through `flake8()`. It needs
            // flake8 syntax (`file:line:col: code message`), which ruff
            // itself no longer emits in any text format as of 0.16 --
            // `scripts/convert_ruff_output.py` above rebuilds it from the
            // JSON report.
            flake8(
                pattern: "reports/${name}/ruff.txt",
                id: "${name}-ruff",
                name: "${name} ruff",
            ),
            myPy(
                pattern: "reports/${name}/mypy.txt",
                id: "${name}-mypy",
                name: "${name} mypy",
            ),
            pyLint(
                pattern: "reports/${name}/pylint.txt",
                id: "${name}-pylint",
                name: "${name} pylint",
            ),
        ],
        qualityGates: [[threshold: 1, type: 'TOTAL', unstable: true]],
    )
}

// Runs the pytest suite of one project again on DuckDB 2 (gpf#1660).
// gpf supports DuckDB 1.5 and DuckDB 2. uv.lock pins DuckDB 1.5, so the
// stages core and web_api test DuckDB 1.5. This step builds the CI image
// of the project under its own tag, installs duckdb>=2,<3 over the lock
// in the container and runs the tests. It runs no linter and builds no
// wheel. The console log shows the DuckDB version of the run.
// The PyPI wheels of DuckDB 2 need a CPU with AVX2: the pipeline agent
// is not dory for that reason.
def runOnDuckdb2(Map args) {
    String name           = args.name
    String tests          = args.tests
    String pytestArgs     = args.pytestArgs ?: ''
    String dockerRunExtra = args.dockerRunExtra ?: ''
    String imageTag       =
        "gpf-${name.replace('_', '-')}-duckdb2-ci:${env.CI_TAG}"
    String reports        = "reports/duckdb_2/${name}"

    sh label: "Build ${name} image for DuckDB 2", script: """
        docker build -f ${name}/Dockerfile \\
            --build-arg PYTHON_IMAGE=${env.PYTHON_IMAGE} \\
            -t ${imageTag} .
    """

    sh label: "Run ${name} tests on DuckDB 2", script: """
        mkdir -p ${reports}
        docker run --rm \\
            -e DOCKER_USER="\$(id -u):\$(id -g)" \\
            -v \$PWD/${reports}:/reports \\
            ${dockerRunExtra} \\
            ${imageTag} \\
                sh -c '
                give_back() { chown -R "\$DOCKER_USER" /reports; }
                trap give_back EXIT
                set -e
                uv pip install --python /workspace/.venv/bin/python \\
                    "duckdb>=2,<3"
                echo "DuckDB version of this run:"
                python -c "import duckdb; print(duckdb.__version__)"
                pytest ${pytestArgs} \\
                    --junitxml=/reports/pytest.xml \\
                    ${tests}
            '
    """
}

// Zulip failure alert (seqpipe/infra#105). Builds that pass say nothing.
//
// `build-status` used to receive a "Started build" message *and* a result
// message for every build of every job — 827 messages in 48h, of which 10 were
// failures — which made it unreadable, so nobody read it. Only FAILURE and
// UNSTABLE alert now, and they tag the channel so the alert actually pushes.
//
// UNSTABLE is included deliberately: lint/type gates mark the build UNSTABLE
// rather than FAILURE, so a failure-only rule would let a regression sit
// silent until the 09:00 digest (seqpipe/infra#110).
//
// Verbatim copy of the block proven in iossifovlab/gain#809 — do not
// re-derive it.
def zulipAlert(String status, String emoji) {
    String suffix = ''
    try {
        def results = currentBuild.rawBuild.getAction(
            hudson.tasks.test.AbstractTestResultAction)
        if (results != null) {
            // failCount == 0 on a red build means nothing got as far as
            // failing a test — a teardown / sidecar / agent problem rather
            // than a code break. Saying which is what decides "re-run" vs
            // "investigate" without opening Jenkins.
            suffix = results.failCount > 0
                ? " — ${results.failCount} test(s) failed"
                : ' — no failing tests (infra/teardown)'
        }
    } catch (ignored) {
        // getAction() needs a one-time In-process Script Approval
        // (seqpipe/infra#106). Until that lands the alert still fires, just
        // without the count: the reporting must never break the report.
        suffix = ''
    }
    return "@**channel** ${emoji} " +
        "[${env.JOB_NAME} ${currentBuild.displayName}](${env.BUILD_URL}) " +
        "${status}${suffix}"
}

// Branch-derived component of this build's Docker / Compose namespace.
//
// BUILD_NUMBER is unique within a *job*, not across the Docker daemon
// that every job on an agent shares. This is a multibranch pipeline, so
// every branch job and every PR job (PR-<n>-head, PR-<n>-merge) carries
// its own counter starting at 1 — scoping by build number alone means
// two branches building concurrently share every image tag and compose
// project name, and tear each other's down (#1049; ported from
// iossifovlab/gain#478).
//
// The token has to satisfy the intersection of two rule sets:
//   - Docker: repository names are lowercase; tags allow [A-Za-z0-9_.-],
//     must not lead with '.' or '-', and cap at 128 characters.
//   - Compose: project names must match [a-z0-9][a-z0-9_-]* — note this
//     EXCLUDES '.', which a Docker tag would happily accept, and
//     requires an alphanumeric first character.
// Folding to [a-z0-9_-] with an alphanumeric lead satisfies both, so a
// single token can name images and compose projects alike. Truncation
// keeps the longest realistic branch name well inside the tag limit.
@NonCPS
String ciScope(String branch) {
    String raw = branch ?: 'nobranch'
    String scope = raw.toLowerCase()
    scope = scope.replaceAll('[^a-z0-9_-]+', '-')  // '/' and '.' both fold
    scope = scope.replaceAll('^[_-]+', '')         // compose: alphanumeric lead
    if (scope.length() > 32) {
        scope = scope.substring(0, 32)
    }
    scope = scope.replaceAll('[_-]+$', '')         // no trailing separator
    // Folding and truncation are both lossy: `fix/460-x` and `fix-460-x`
    // collapse to one string, and two branches sharing a 32-character
    // prefix truncate to one — and our branch names run long enough for
    // that to be reachable (`fix/1035-federation-sqlite-wal` is 30).
    // A silent collision here would reproduce the exact failure this
    // scoping exists to prevent, so pin the token to the *raw* name with
    // a hash suffix. String.hashCode() is specified by the Java language
    // spec, so it is stable across JVMs and controller restarts.
    //
    // Rendered with an operator and an instance toString() rather than
    // Integer.toHexString()/Math.abs()/String.format(): the Groovy
    // sandbox rejects *static* calls until an administrator approves the
    // signature, and @NonCPS does not exempt a method from script
    // security. Masking off the sign bit keeps the token free of a
    // leading '-', which Compose project names forbid.
    String suffix = (raw.hashCode() & 0x7fffffff).toString()
    return scope ? "${scope}-${suffix}" : "h${suffix}"
}

pipeline {
    // builder = general build agents. dory carries the label too, but
    // its CPU has no AVX2, and the stage duckdb_2 needs AVX2 (gpf#1660).
    agent { label 'builder && !dory' }

    environment {
        // The one token every build-local Docker image tag and compose
        // project name in this file is scoped by. Unique per (branch,
        // build): the branch component isolates concurrent branches,
        // the build number still distinguishes reruns of the same
        // branch. Anything here scoped by BUILD_NUMBER alone
        // reintroduces #1049 — including, critically, the rmi loop in
        // post.cleanup, which is why this is pipeline-level env rather
        // than a Groovy local (post blocks need it too).
        CI_TAG = "${ciScope(env.BRANCH_NAME)}-${env.BUILD_NUMBER}"
        // The one place that names the interpreter of the CI images, of
        // the production images and of the throwaway python containers.
        // core/tests/small/test_python_image_pin.py checks that the
        // default of each Dockerfile ARG PYTHON_IMAGE equals it, and that
        // the pip2pi container of Jenkinsfile.release names it too.
        PYTHON_IMAGE = 'python:3.13-slim'
    }

    options {
        timeout(time: 1, unit: 'HOURS')
        buildDiscarder(logRotator(numToKeepStr: '100'))
    }

    stages {
        stage('Dispatch release') {
            // A CalVer tag pushed to iossifovlab/gpf lands here as a
            // multibranch tag-build. Fire the gpf-release pipelineJob
            // (DSL at jenkins-jobs/release.groovy) and exit. The
            // multibranch tag-build is intentionally a thin shim so
            // this Jenkinsfile stays focused on per-branch CI;
            // gpf-release owns the actual release flow.
            //
            // wait:false,propagate:false matches the Trigger web_e2e
            // / Trigger ...-integration patterns: the dispatcher's
            // tag-build always exits SUCCESS once gpf-release is
            // queued; the release outcome lives in gpf-release's own
            // build history + Zulip notifications.
            //
            // The CalVer regex here mirrors the one in
            // Jenkinsfile.release for defense in depth (the release
            // pipeline re-validates TAG_NAME on entry). The legacy
            // 3.3.rcN.NNN tag train fails this regex and the stage
            // is a no-op SUCCESS — those tags stay harmless.
            when {
                buildingTag()
                expression {
                    env.TAG_NAME ==~ /^\d{4}\.\d+\.\d+$/
                }
            }
            steps {
                build(
                    job: '/gpf-release',
                    parameters: [
                        string(
                            name: 'TAG_NAME',
                            value: env.TAG_NAME,
                        ),
                    ],
                    wait: false,
                    propagate: false,
                )
            }
        }

        stage('CI') {
            when { not { buildingTag() } }
            stages {
                stage('Start') {
                    steps {
                        script {
                            properties([
                                copyArtifactPermission('*'),
                            ])
                        }
                    }
                }

                stage('Prepare workspace') {
                    // Reclaim first, every build (#1031, the contract
                    // from iossifovlab/gain#1552 / gain#1566). The
                    // jenkins user cannot empty a directory owned by
                    // root unless it is world-writable, so root-owned
                    // trees left in the checkout kill a later wipe of
                    // this workspace — `Checkout SCM` of whatever build
                    // lands in the slot, or Jenkins reaping a deleted
                    // branch. Build docs used to leave ~8 200 such
                    // directories (.venv, docs/build, autodoc
                    // __pycache__, gpf-getting-started) on every master
                    // workspace it ran in. A short root container hands
                    // everything the agent does not own back to it and
                    // PRINTS each path, then prints how many of them
                    // were directories that would have blocked a wipe:
                    // not owned by the agent and not world-writable.
                    // That count must be 0 on every build after the
                    // first — non-zero is the regression signal for any
                    // stage that starts leaving undeletable trees
                    // again. Permanent, not transitional; costs seconds.
                    // Busybox find: numeric uid, octal -perm. `chown -h`
                    // so a .venv symlink is reowned, not followed. .git
                    // is mounted read-only and pruned.
                    steps {
                        sh '''
                            docker run --rm \
                                -e DOCKER_USER="$(id -u):$(id -g)" \
                                -v "$PWD:/workspace" \
                                -v "$PWD/.git:/workspace/.git:ro" \
                                alpine sh -c '
                                    set -eu
                                    uid="${DOCKER_USER%:*}"
                                    undeletable=$(find /workspace -path /workspace/.git -prune \
                                        -o ! -user "$uid" -type d ! -perm -0002 -print \
                                        | wc -l)
                                    find /workspace -path /workspace/.git -prune \
                                        -o ! -user "$uid" -print \
                                        -exec chown -h "$DOCKER_USER" {} + \
                                        > /tmp/reclaimed
                                    cat /tmp/reclaimed
                                    echo "Reclaim workspace: reclaimed $(wc -l < /tmp/reclaimed) entries for uid $uid, of which $undeletable directories would have blocked a workspace wipe"
                                '
                            rm -rf reports dist && mkdir -p reports dist
                        '''
                        // The hotspot table of the CRAP report ranks each
                        // function by CRAP times the number of commits in
                        // the last 12 months that changed its file (#1187).
                        // Git runs here on the agent, because the checkout
                        // in the container has another owner. The step
                        // runs after the line above, which deletes
                        // reports/. It writes the raw log under
                        // reports/core, and scripts/crap_report_html.py
                        // follows the renames in it. A failed git log
                        // leaves no file, and the page then says the churn
                        // count is missing: the step never fails the build.
                        // core/tests/small/test_crap_churn.py reads this step.
                        sh label: 'Write the git log for the CRAP hotspots', script: '''
                            mkdir -p reports/core
                            churn=reports/core/crap_churn_log.txt
                            if git log -M --name-status --since=12.months --format=@@commit:%H > "$churn.tmp"; then
                                mv "$churn.tmp" "$churn"
                                echo "CRAP hotspots: $(wc -l < "$churn") lines in the churn log"
                            else
                                rm -f "$churn.tmp"
                                echo "CRAP hotspots: git log failed, the page has no hotspot table"
                            fi
                        '''
                    }
                }

                stage('Detect change scope') {
                    // Sets env.DOCS_ONLY='true' iff every file in this
                    // build's changeset lives under docs/. Heavy stages
                    // (Sub-projects, Conda, prod images, downstream
                    // triggers) gate on it and skip when only docs
                    // changed. Build docs / Deploy docs keep their
                    // existing `changeset 'docs/**'` clauses.
                    //
                    // Empty changeset (first build, manual rebuild, no
                    // commits since last build) → DOCS_ONLY='false' →
                    // full CI. Conservative default — only short-circuit
                    // when we positively know it's docs-only.
                    //
                    // Getting-Started carve-out (#905): the prose under
                    // docs/source/administration/getting_started/** is the
                    // system-under-test of the gpf-docs-e2e build, which is
                    // gated on `not DOCS_ONLY` AND installs gpf-web from
                    // THIS build's fresh dist/conda artefacts (themselves
                    // produced by the `Conda packages` stage, also gated on
                    // `not DOCS_ONLY`). So a change touching the guide must
                    // NOT count as docs-only — otherwise the Conda stage is
                    // skipped, there are no artefacts for docs-e2e to copy,
                    // and the guide-accuracy suite never runs on the very
                    // change meant to exercise it. A guide edit therefore
                    // runs full CI; guide edits are infrequent and a guide
                    // change is exactly when that validation should run.
                    steps {
                        script {
                            def changedFiles = []
                            for (changeSet in currentBuild.changeSets) {
                                for (item in changeSet.items) {
                                    changedFiles.addAll(item.affectedPaths)
                                }
                            }
                            String gettingStartedPrefix =
                                'docs/source/administration/getting_started/'
                            boolean touchesGuide = changedFiles.any {
                                it.startsWith(gettingStartedPrefix)
                            }
                            boolean isDocsOnly =
                                !changedFiles.isEmpty() &&
                                changedFiles.every { it.startsWith('docs/') } &&
                                !touchesGuide
                            env.DOCS_ONLY = isDocsOnly ? 'true' : 'false'
                            echo "Changeset: ${changedFiles.size()} file(s); " +
                                 "touchesGuide=${touchesGuide}; " +
                                 "DOCS_ONLY=${env.DOCS_ONLY}"
                        }
                    }
                }

                stage('Apply Job DSL') {
                    // Run jobDsl on master only — this is the
                    // bootstrap that materialises (or updates) the
                    // root-level pipelineJob() declarations under
                    // **/jenkins-jobs/*.groovy. After this runs, the
                    // gpf-federation-integration / gpf-rest-client-
                    // integration jobs exist on the controller and
                    // the Trigger ... integration stages below can
                    // queue them. No separate gpf-seed pipelineJob
                    // is needed — the multibranch project at
                    // iossifovlab/gpf/master auto-runs this Jenkinsfile
                    // on every master push, which is the same trigger
                    // surface a dedicated seed job would have.
                    //
                    // Branch builds skip this stage; their Trigger
                    // stages still wrap build() in catchError, so a
                    // branch that touches the .groovy files before
                    // they reach master just sees UNSTABLE there
                    // until the next master build re-seeds.
                    //
                    // First-run note: on the first master build with
                    // a new jobDsl call, the Jenkins admin may need
                    // to approve the script under
                    // Manage Jenkins → In-process Script Approval.
                    //
                    when { branch 'master' }
                    steps {
                        jobDsl(
                            targets: '**/jenkins-jobs/*.groovy',
                            removedJobAction: 'IGNORE',
                            removedViewAction: 'IGNORE',
                        )
                    }
                }

                stage('Conda builder image') {
                    when { not { environment name: 'DOCS_ONLY', value: 'true' } }
                    steps {
                        sh '''
                            docker build -f conda-builder/Dockerfile \
                                -t gpf-conda-builder-ci:${CI_TAG} conda-builder
                        '''
                    }
                }

                stage('Fetch gain wheel') {
                    // Pull the gain-core wheel from gain's last
                    // successful master build into dist/gain/.
                    // Consumed by web_api/Dockerfile.production (the
                    // backend prod image's builder stage installs
                    // /wheels/*.whl which now includes gain-core)
                    // and re-archived to dist/gain/*.whl by the
                    // archiveArtifacts at the end so downstream
                    // jobs (gpf-web-e2e) can copy the same wheel
                    // and test against the exact same gain build
                    // this gpf build was assembled with.
                    //
                    // selector: lastSuccessful() pulls the most
                    // recent green gain master. No build-arg
                    // parameter for now — the gain → gpf trigger
                    // (which would pin to a specific gain build
                    // number) is separate work.
                    //
                    // flatten: true drops the dist/core/ prefix
                    // so the wheel lands at dist/gain/gain_core-
                    // <version>-py3-none-any.whl rather than
                    // dist/gain/dist/core/gain_core-...whl.
                    //
                    // The same copy takes the gain-core conda
                    // package of that gain build, so both come from
                    // one build. The `Conda packages` pin names that
                    // gain-core, and the docs-e2e jobs take it from
                    // the archived dist/gain-conda/ of this build
                    // (gpf#1589). It stays out of dist/gain/, which
                    // the CI images read with --find-links.
                    steps {
                        copyArtifacts(
                            filter: 'dist/core/*.whl, dist/conda/gain-core-*.conda',
                            fingerprintArtifacts: true,
                            projectName: 'iossifovlab/gain/master',
                            selector: lastSuccessful(),
                            target: 'dist/gain-fetch',
                            flatten: true,
                        )
                        sh '''
                            mkdir -p dist/gain dist/gain-conda
                            mv dist/gain-fetch/*.whl dist/gain/
                            mv dist/gain-fetch/gain-core-*.conda dist/gain-conda/
                            rmdir dist/gain-fetch
                            ls -la dist/gain/ dist/gain-conda/
                            test -n "$(ls dist/gain/gain_core-*.whl 2>/dev/null)"
                            test -n "$(ls dist/gain-conda/gain-core-*.conda 2>/dev/null)"
                        '''
                    }
                }

                stage('Sub-projects') {
                    when { not { environment name: 'DOCS_ONLY', value: 'true' } }
                    parallel {
                        stage('core') {
                            environment {
                                COMPOSE_PROJECT = "gpf-ci-${env.CI_TAG}"
                                COMPOSE_NETWORK = "gpf-ci-${env.CI_TAG}_default"
                            }
                            steps {
                                script {
                                    try {
                                        // Bring up apache (HTTP fixture on :80
                                        // inside the network) and s3 (S3
                                        // fixture on :9000). Core tests reach
                                        // them by service name via the compose
                                        // network. s3-setup is a one-shot
                                        // bucket setup job — run it inline
                                        // instead of via `up --wait`, which
                                        // races with short-lived services.
                                        // tb-o19: pass -f docker-compose.yaml
                                        // explicitly so docker compose does
                                        // NOT auto-load
                                        // docker-compose.override.yaml. The
                                        // override file publishes host ports
                                        // 127.0.0.1:29000/29001/28080 for
                                        // local-dev `docker compose up`; in
                                        // CI those host ports are global to
                                        // the agent and any concurrent build
                                        // would race on them. Mirrors gain's
                                        // Jenkinsfile, which has used -f
                                        // since the override file existed.
                                        // gpf#1029: the s3 fixture image is
                                        // public on Docker Hub, so the
                                        // registry.seqpipe.org login #1027
                                        // needed for the MinIO pulls is gone.
                                        sh '''
                                            mkdir -p core/tests/.test_grr
                                            docker compose -f docker-compose.yaml \
                                                -p "$COMPOSE_PROJECT" \
                                                up -d --wait apache s3
                                            docker compose -f docker-compose.yaml \
                                                -p "$COMPOSE_PROJECT" \
                                                run --rm s3-setup
                                        '''

                                        // tb-eqh: wait-for-s3 sidecar.
                                        // `up -d --wait` only verifies s3's
                                        // own healthcheck (curl on localhost
                                        // inside the s3 container). That
                                        // does NOT prove a sibling container
                                        // can resolve `s3` via Docker's
                                        // embedded DNS yet. The flake we hit
                                        // is exactly that: test runner starts,
                                        // first boto3 call returns empty
                                        // addr_infos because resolv.conf
                                        // lookup of `minio` (the fixture's name
                                        // then) returned nothing.
                                        // A throwaway curl container attached
                                        // to $COMPOSE_NETWORK exercises the
                                        // exact same DNS+TCP+HTTP path the
                                        // test runner will, and gates the
                                        // test runner on it succeeding. The
                                        // --retry flags expose any retry rate
                                        // in the console log so we stay
                                        // visible to the underlying race.
                                        sh '''
                                            docker run --rm --network "$COMPOSE_NETWORK" \
                                                curlimages/curl:latest \
                                                --retry 10 --retry-delay 2 --retry-all-errors \
                                                -fsS http://s3:9000/health/live
                                        '''

                                        runProject(
                                            name: 'core',
                                            pkg: 'gpf',
                                            tests: 'tests/small',
                                            mypyTarget: 'gpf',
                                            mypyExtra: '--config-file /workspace/mypy.ini',
                                            pytestArgs: '-n 5 --enable-http-testing --enable-s3-testing',
                                            // CRAP table and CRAP report
                                            // page of gpf (#1187).
                                            crap: true,
                                            dockerRunExtra:
                                                '--network "$COMPOSE_NETWORK" ' +
                                                '-e HTTP_HOST=apache:80 ' +
                                                '-e S3_HOST=s3:9000 ' +
                                                '-v $PWD/core/tests/.test_grr:/workspace/core/tests/.test_grr',
                                        )
                                    } finally {
                                        // tb-eqh: on core stage exit (success
                                        // or failure), dump network + s3
                                        // state into reports/core/ so a
                                        // post-mortem of the next flake hit
                                        // has bird's-eye evidence to pair
                                        // with the worm's-eye conftest dump.
                                        // Best-effort — every command guarded
                                        // with `|| true` so a missing
                                        // container or a teardown race never
                                        // overrides the actual test exit
                                        // code. publishReports('core') picks
                                        // these up via the post stage.
                                        sh '''
                                            mkdir -p reports/core
                                            (
                                                echo "=== docker network inspect $COMPOSE_NETWORK ==="
                                                docker network inspect "$COMPOSE_NETWORK" 2>&1 || true
                                                echo
                                                echo "=== docker ps -a (compose project $COMPOSE_PROJECT) ==="
                                                docker ps -a --filter "label=com.docker.compose.project=$COMPOSE_PROJECT" 2>&1 || true
                                                echo
                                                echo "=== docker logs ${COMPOSE_PROJECT}-s3-1 (tail 200) ==="
                                                docker logs "${COMPOSE_PROJECT}-s3-1" --tail 200 2>&1 || true
                                                echo
                                                echo "=== sidecar DNS probe (busybox on $COMPOSE_NETWORK) ==="
                                                docker run --rm --network "$COMPOSE_NETWORK" busybox sh -c '
                                                    echo "--- /etc/resolv.conf ---"
                                                    cat /etc/resolv.conf
                                                    echo "--- nslookup s3 ---"
                                                    nslookup s3 2>&1 || true
                                                    echo "--- getent hosts s3 ---"
                                                    getent hosts s3 2>&1 || true
                                                    echo "--- ping -c 1 s3 ---"
                                                    ping -c 1 s3 2>&1 || true
                                                ' 2>&1 || true
                                            ) > reports/core/network-diagnostic.txt 2>&1 || true

                                            docker compose -f docker-compose.yaml -p "$COMPOSE_PROJECT" down -v --remove-orphans || true
                                        '''
                                    }
                                }
                            }
                            post {
                                always {
                                    script { publishReports('core') }
                                    // tb-eqh: the finally{} block in this
                                    // stage writes a bird's-eye network
                                    // diagnostic (docker network inspect,
                                    // ps -a, s3 logs, sibling DNS probe)
                                    // to reports/core/network-diagnostic.txt
                                    // — but publishReports() only handles
                                    // XML reports, so the text file was not
                                    // landing in the archived artifacts.
                                    // Build #63 surfaced this: the
                                    // worm's-eye conftest dump made it via
                                    // JUnit stderr capture, but the
                                    // bird's-eye file was lost. Archive it
                                    // explicitly here. allowEmptyArchive so
                                    // that a teardown race that prevents
                                    // file creation doesn't fail the post
                                    // stage.
                                    archiveArtifacts(
                                        artifacts: 'reports/core/network-diagnostic.txt',
                                        allowEmptyArchive: true,
                                        fingerprint: false,
                                    )
                                }
                            }
                        }

                        stage('web_api') {
                            steps {
                                script {
                                    runProject(
                                        name: 'web_api',
                                        pkg: 'gpf_web',
                                        tests: 'gpf_web/',
                                        // mypy needs `-p <pkg>` for each
                                        // Django app inside web_api/gpf_web/.
                                        // The bare names would be ambiguous
                                        // because /workspace/web_api also has a
                                        // `gpf_web/` Django project layout
                                        // dir without an __init__.py.
                                        mypyTarget:
                                            '-p gpf_web ' +
                                            '-p common_reports_api ' +
                                            '-p datasets_api ' +
                                            '-p enrichment_api ' +
                                            '-p family_api ' +
                                            '-p gene_profiles_api ' +
                                            '-p gene_scores ' +
                                            '-p gene_sets ' +
                                            '-p gene_view ' +
                                            '-p genomes_api ' +
                                            '-p genomic_scores_api ' +
                                            '-p genotype_browser ' +
                                            '-p gpf_instance ' +
                                            '-p gpfjs ' +
                                            '-p groups_api ' +
                                            '-p measures_api ' +
                                            '-p person_sets_api ' +
                                            '-p pheno_browser_api ' +
                                            '-p pheno_tool_api ' +
                                            '-p query_base ' +
                                            '-p query_state_save ' +
                                            '-p studies ' +
                                            '-p user_queries ' +
                                            '-p users_api ' +
                                            '-p utils',
                                        mypyExtra:
                                            '--config-file /workspace/web_api/mypy.ini',
                                        pytestArgs: '-n 5',
                                        distPkg: 'gpf-web',
                                        dockerRunExtra:
                                            '-e DJANGO_SETTINGS_MODULE=' +
                                            'gpf_web.test_settings',
                                    )
                                }
                            }
                            post { always { script { publishReports('web_api') } } }
                        }

                        // gpf#1660: the core small suite and the web_api
                        // suite again, on DuckDB 2. The stages core and
                        // web_api test DuckDB 1.5 from uv.lock. This
                        // branch uses the same dist/gain and its own
                        // compose project of the same docker-compose.yaml,
                        // so the teardown of the stage core does not stop
                        // its fixtures.
                        stage('duckdb_2') {
                            environment {
                                COMPOSE_PROJECT = "gpf-ci-${env.CI_TAG}-duckdb2"
                                COMPOSE_NETWORK = "gpf-ci-${env.CI_TAG}-duckdb2_default"
                            }
                            steps {
                                script {
                                    try {
                                        sh '''
                                            mkdir -p core/tests/.test_grr
                                            docker compose -f docker-compose.yaml \
                                                -p "$COMPOSE_PROJECT" \
                                                up -d --wait apache s3
                                            docker compose -f docker-compose.yaml \
                                                -p "$COMPOSE_PROJECT" \
                                                run --rm s3-setup
                                        '''
                                        sh '''
                                            docker run --rm --network "$COMPOSE_NETWORK" \
                                                curlimages/curl:latest \
                                                --retry 10 --retry-delay 2 --retry-all-errors \
                                                -fsS http://s3:9000/health/live
                                        '''
                                        runOnDuckdb2(
                                            name: 'core',
                                            tests: 'tests/small',
                                            pytestArgs: '-n 5 --enable-http-testing --enable-s3-testing',
                                            dockerRunExtra:
                                                '--network "$COMPOSE_NETWORK" ' +
                                                '-e HTTP_HOST=apache:80 ' +
                                                '-e S3_HOST=s3:9000 ' +
                                                '-v $PWD/core/tests/.test_grr:/workspace/core/tests/.test_grr',
                                        )
                                        runOnDuckdb2(
                                            name: 'web_api',
                                            tests: 'gpf_web/',
                                            pytestArgs: '-n 5',
                                            dockerRunExtra:
                                                '-e DJANGO_SETTINGS_MODULE=' +
                                                'gpf_web.test_settings',
                                        )
                                    } finally {
                                        sh '''
                                            docker compose -f docker-compose.yaml -p "$COMPOSE_PROJECT" down -v --remove-orphans || true
                                        '''
                                    }
                                }
                            }
                            post {
                                always {
                                    junit(
                                        allowEmptyResults: true,
                                        testResults: 'reports/duckdb_2/*/pytest.xml',
                                    )
                                }
                            }
                        }

                        stage('web_ui') {
                            steps {
                                script {
                                    String imageTag =
                                        "gpf-web-ui-ci:${env.CI_TAG}"
                                    sh label: 'Build web_ui image', script: """
                                        docker build -f web_ui/Dockerfile \
                                            -t ${imageTag} .
                                    """
                                    // ESLint + Stylelint + Jest run inline because
                                    // runProject() is Python-specific (uv build,
                                    // pylint, mypy, pytest). Single sh -c so all
                                    // four reports land in one bind mount.
                                    //
                                    // The same stage also produces the conda-flavoured
                                    // SPA tarball (dist/web_ui/gpfjs-spa.tar.gz)
                                    // consumed by web_api/conda-recipe/recipe.yaml
                                    // (the Conda packages stage below extracts it
                                    // back into dist/web_ui/gpfjs/ before
                                    // rattler-build runs).
                                    // `--configuration conda` swaps environment.ts →
                                    // environment.conda.ts (fileReplacements in
                                    // angular.json); --base-href and --deploy-url
                                    // bake the URL layout the Django gpfjs app
                                    // expects (view serves the SPA from
                                    // staticfile gpfjs/gpfjs/index.html;
                                    // STATIC_URL='/static/'). Built here — not in
                                    // conda-builder — so the heavy node toolchain
                                    // stays out of the python-only conda-builder
                                    // image. Built first within the sh -c so a
                                    // broken angular build fails fast without
                                    // paying for lint + jest first.
                                    sh label: 'Run web_ui CI', script: """
                                        mkdir -p reports/web_ui dist/web_ui
                                        # Root container: gives what it
                                        # wrote into the mounts back to
                                        # the agent on any exit (#1031),
                                        # as runProject() does.
                                        docker run --rm \\
                                            -e DOCKER_USER="\$(id -u):\$(id -g)" \\
                                            -v \$PWD/reports/web_ui:/reports \\
                                            -v \$PWD/dist/web_ui:/dist \\
                                            ${imageTag} \\
                                            sh -c '
                                                give_back() { chown -R "\$DOCKER_USER" /reports /dist; }
                                                trap give_back EXIT
                                                set +e
                                                # 1) conda-flavoured SPA build +
                                                #    tarball. Fail fast if angular
                                                #    build is broken.
                                                #    Archived as a single .tar.gz for
                                                #    a clean Jenkins artefact list /
                                                #    fingerprint surface (vs. ~150
                                                #    files in a directory tree). The
                                                #    Conda packages stage extracts it
                                                #    back into dist/web_ui/gpfjs/
                                                #    before rattler-build runs;
                                                #    feeding the tarball directly to
                                                #    rattler-build does not work
                                                #    (it auto-extracts .tar.gz path:
                                                #    sources with an undocumented
                                                #    strip-top-level behaviour, so
                                                #    we control the extraction
                                                #    explicitly).
                                                npm run build -- \\
                                                    --configuration conda \\
                                                    --base-href "/gpfjs/" \\
                                                    --deploy-url "/static/gpfjs/gpfjs/"
                                                ng_exit=\$?
                                                if [ \$ng_exit -ne 0 ]; then
                                                    exit \$ng_exit
                                                fi
                                                tar -czf /dist/gpfjs-spa.tar.gz \\
                                                    -C dist gpfjs
                                                chmod 644 /dist/gpfjs-spa.tar.gz
                                                # 2) lint + test as before.
                                                mkdir -p /reports/coverage
                                                npx eslint "**/*.{html,ts}" \\
                                                    --format checkstyle \\
                                                    --output-file /reports/ts-lint-report.xml
                                                npx stylelint \\
                                                    --custom-formatter \\
                                                    stylelint-checkstyle-formatter \\
                                                    --output-file /reports/css-lint-report.xml \\
                                                    "**/*.css"
                                                # Rewrite the container /app/
                                                # file names of the lint reports
                                                # to web_ui/, so Warnings NG finds
                                                # and fingerprints each file
                                                # (#1152). The g flag is needed:
                                                # ESLint writes all file elements
                                                # on one line.
                                                sed -i -E \\
                                                    "s#(<file name=.)/app/#\\1web_ui/#g" \\
                                                    /reports/ts-lint-report.xml \\
                                                    /reports/css-lint-report.xml \\
                                                    2>/dev/null || true
                                                JEST_JUNIT_OUTPUT_DIR=/reports \\
                                                JEST_JUNIT_OUTPUT_NAME=jest.xml \\
                                                    npx jest --ci \\
                                                        --coverage \\
                                                        --collectCoverageFrom=./src/** \\
                                                        --coverageDirectory=/reports/coverage
                                                jest_exit=\$?
                                                # Rewrite container-absolute /app
                                                # paths to web_ui/ so Jenkins coverage
                                                # source mapping resolves files. This
                                                # mirrors the runProject() sed for the
                                                # python projects.
                                                sed -i \\
                                                    "s#<source>/app</source>#<source>web_ui</source>#g" \\
                                                    /reports/coverage/cobertura-coverage.xml \\
                                                    2>/dev/null || true
                                                cp /reports/coverage/cobertura-coverage.xml \\
                                                    /reports/coverage.xml \\
                                                    2>/dev/null || true
                                                chmod -R a+rw /reports
                                                # A missing or empty lint report
                                                # fails the stage, for example when
                                                # a formatter is not installed.
                                                # Lint findings do not fail the
                                                # stage: they go to the reports.
                                                # Otherwise the script exits with
                                                # the jest exit code, so a jest
                                                # failure fails the stage.
                                                lint_exit=0
                                                for report in \\
                                                    /reports/ts-lint-report.xml \\
                                                    /reports/css-lint-report.xml
                                                do
                                                    if [ ! -s "\$report" ]; then
                                                        echo "missing or empty lint report: \$report" >&2
                                                        lint_exit=1
                                                    fi
                                                done
                                                if [ \$lint_exit -ne 0 ]; then
                                                    exit \$lint_exit
                                                fi
                                                exit \$jest_exit
                                            '
                                    """
                                }
                            }
                            post {
                                always {
                                    script {
                                        // publishReports() is Python-specific
                                        // (pytest junit + ruff/mypy/pylint
                                        // recordIssues). For web_ui we publish
                                        // jest's junit here and the lint
                                        // findings via the separate
                                        // recordIssues below. Coverage is NOT
                                        // recorded here — web_ui's cobertura
                                        // (reports/web_ui/coverage.xml) is
                                        // aggregated with the others in the
                                        // top-level post.always, in a
                                        // controlled order (see there).
                                        junit(
                                            allowEmptyResults: true,
                                            testResults: 'reports/web_ui/jest.xml',
                                        )
                                        // The NEW gate below compares with a
                                        // reference build. Without one, every
                                        // finding counts as outstanding and the
                                        // gate never fires. The reference is the
                                        // latest master build that shares a
                                        // commit with this branch.
                                        discoverGitReferenceBuild()
                                        recordIssues(
                                            enabledForFailure: true,
                                            aggregatingResults: false,
                                            tools: [
                                                checkStyle(
                                                    pattern: 'reports/web_ui/ts-lint-report.xml',
                                                    reportEncoding: 'UTF-8',
                                                    id: 'web_ui-eslint',
                                                    name: 'web_ui ESLint'),
                                                checkStyle(
                                                    pattern: 'reports/web_ui/css-lint-report.xml',
                                                    reportEncoding: 'UTF-8',
                                                    id: 'web_ui-stylelint',
                                                    name: 'web_ui Stylelint'),
                                            ],
                                            qualityGates: [[threshold: 1, type: 'NEW', unstable: true]]
                                        )
                                    }
                                }
                            }
                        }

                        // federation and rest_client tests are integration
                        // tests that need a running gpf-web backend on
                        // localhost:21010 / localhost:21011 (the old
                        // docker-compose-jenkins.yaml in each subdir set
                        // this up). The new Jenkinsfile does not yet bring
                        // up that backend stack, so for now both stages
                        // run linters only (`skipPytest: true`). When the
                        // backend stack is wired back in, drop skipPytest
                        // and add the `--url` / `TEST_REMOTE_HOST` env
                        // wiring back into dockerRunExtra.

                        stage('federation') {
                            steps {
                                script {
                                    runProject(
                                        name: 'federation',
                                        pkg: 'federation',
                                        tests: 'tests/',
                                        mypyTarget: 'federation',
                                        mypyExtra: '--config-file /workspace/federation/mypy.ini',
                                        skipPytest: true,
                                        distPkg: 'gpf-federation',
                                    )
                                }
                            }
                            post { always { script { publishReports('federation') } } }
                        }

                        stage('rest_client') {
                            steps {
                                script {
                                    runProject(
                                        name: 'rest_client',
                                        pkg: 'rest_client',
                                        tests: 'tests/',
                                        skipPytest: true,
                                        distPkg: 'gpf-rest-client',
                                    )
                                }
                            }
                            post { always { script { publishReports('rest_client') } } }
                        }
                    }
                }

                stage('Build docs') {
                    when { changeset 'docs/**' }
                    // Migrated from iossifovlab/gpf_documentation
                    // (iossifovlab/gpf#841). The source tree now lives in
                    // docs/. Build runs inside the web_api CI image
                    // (already has gpf + gpf_web installed under
                    // /workspace/.venv); the docs dependency group from
                    // the root pyproject.toml is layered on top at run-
                    // time.
                    //
                    // Only runs when docs/** changed in this build's
                    // commit range; saves ~2 min on code-only changes.
                    // A docstring tweak in core/gpf or web_api/gpf_web
                    // won't refresh the rendered autodoc page until a
                    // docs-side commit lands — accepted trade-off
                    // (iossifovlab/gpf#849 conversation).
                    //
                    // When DOCS_ONLY=true the Sub-projects > web_api
                    // stage is skipped, so we build the web_api CI
                    // image inline here. Idempotent — when Sub-projects
                    // did run, the image already exists and the
                    // docker build is a near-instant cache hit; we
                    // still re-issue it so the stage is self-contained
                    // and runnable in either mode.
                    //
                    // The docs container runs as the Jenkins user, like
                    // Conda packages (#1031): the checkout is
                    // bind-mounted over /workspace, which shadows the
                    // image's own .venv, so `uv sync` builds a fresh
                    // venv INSIDE the checkout, and build_docs.sh
                    // writes docs/build, docs/.tmp, the apidoc trees,
                    // gpf-getting-started and autodoc's __pycache__
                    // there too. As root (the image default) that was
                    // ~8 200 directories the jenkins user cannot
                    // delete, on every workspace this stage ran in.
                    // HOME=/tmp because uv's cache and git's dotfiles
                    // land under $HOME, and the image's /root is not
                    // writable by an arbitrary UID. Prepare workspace
                    // has already reclaimed any root-owned residue an
                    // earlier build left, so the agent-UID `uv sync`
                    // and build_docs.sh's `rm -rf`s can reach it.
                    steps {
                        sh '''
                            docker build -f web_api/Dockerfile \
                                --build-arg PYTHON_IMAGE=${PYTHON_IMAGE} \
                                -t gpf-web-api-ci:${CI_TAG} .
                            mkdir -p dist/docs
                            docker run --rm \
                                --user "$(id -u):$(id -g)" \
                                -e HOME=/tmp \
                                -v $PWD:/workspace \
                                -v $PWD/.git:/workspace/.git:ro \
                                -w /workspace \
                                gpf-web-api-ci:${CI_TAG} \
                                sh -c '
                                    set -eu
                                    # The `docs` group is defined on the
                                    # root virtual workspace, so install
                                    # without --package: this installs
                                    # gpf-core + gpf-web (the root deps)
                                    # plus the sphinx toolchain.
                                    # --prerelease allow: the gain
                                    # master wheel has a .devN version,
                                    # which uv skips otherwise (see
                                    # core/Dockerfile).
                                    uv sync --group docs \
                                        --upgrade-package gain-core \
                                        --find-links ./dist/gain \
                                        --prerelease allow
                                    bash docs/build_docs.sh
                                '
                            cp docs/gpfdocs-html.tar.gz dist/docs/
                        '''
                    }
                }

                stage('Deploy docs') {
                    when {
                        // beforeOptions: decide the gate before taking
                        // the lock, so branch and PR builds, and master
                        // builds that don't touch docs, never contend
                        // for it (they skip the stage anyway).
                        beforeOptions true
                        allOf {
                            branch 'master'
                            changeset 'docs/**'
                        }
                    }
                    options {
                        // Serialise the deploy across concurrent master
                        // builds (#1015, ported from gain#1188). Two
                        // master pushes that both touch docs/** and
                        // overlap in time both reach this stage; when
                        // the play was rm → mkdir → unarchive on one
                        // shared directory, one build's delete could
                        // land between the other's mkdir and unarchive
                        // and fail it with "dest must be an existing
                        // dir". The play now unpacks into a per-deploy
                        // directory and flips a symlink (gain#1191), so
                        // two concurrent runs both succeed; keep the
                        // lock anyway: it is what stops them interleaving
                        // the one-time migration step in the play, and
                        // dropping it would make an older build
                        // publishing over a newer one (gain#1190) easier
                        // to hit, not harder. Ephemeral resource, named
                        // for gpf so it never contends with gain's:
                        // created on first use, nothing to configure on
                        // the controller.
                        lock(resource: 'gpf-docs-deploy')
                    }
                    environment {
                        // Names the release directory the play unpacks
                        // into and flips the published symlink onto, so
                        // what is live on the docs host is traceable to
                        // the build that put it there (gain#1191).
                        // Derived here rather than in the shell below:
                        // `sh` is /bin/sh, where ${VAR:0:8} is not
                        // available, and this matches how the prod
                        // images stage builds its GIT_SHORT.
                        DOCS_STAMP = "${env.BUILD_NUMBER}-" +
                            "${env.GIT_COMMIT?.take(8) ?: 'unknown'}"
                    }
                    // Master-only ansible push to iossifovlab.com, only
                    // when docs/** changed. Skipped on every branch
                    // build and on master builds that don't touch the
                    // docs tree, so the live site keeps serving the
                    // last good build's content untouched.
                    //
                    // Uses the Jenkins-managed `gpf-docs-deploy` SSH
                    // credential (set up 2026-05-11). Independent of
                    // which `builder` agent picks up the build; the
                    // earlier bind-mount-the-agent's-~/.ssh approach
                    // was agent-roulette and failed when the picked
                    // agent didn't have the deploy key.
                    steps {
                        withCredentials([sshUserPrivateKey(
                            credentialsId: 'gpf-docs-deploy',
                            keyFileVariable: 'SSH_KEY',
                            usernameVariable: 'SSH_USER',
                        )]) {
                            sh '''
                                docker run --rm \
                                    -v $PWD:/workspace \
                                    -v $SSH_KEY:/deploy.key:ro \
                                    -e SSH_USER \
                                    -e DOCS_STAMP \
                                    -w /workspace \
                                    gpf-web-api-ci:${CI_TAG} \
                                    sh -c '
                                        set -eu
                                        apt-get update
                                        apt-get install -y --no-install-recommends \
                                            ansible openssh-client
                                        mkdir -p /root/.ssh
                                        chmod 700 /root/.ssh
                                        ssh-keyscan -H iossifovlab.com \
                                            > /root/.ssh/known_hosts 2>/dev/null
                                        chmod 600 /root/.ssh/known_hosts
                                        ANSIBLE_PRIVATE_KEY_FILE=/deploy.key \
                                            ANSIBLE_REMOTE_USER="$SSH_USER" \
                                            bash docs/deploy/docs_deploy.sh
                                    '
                            '''
                        }
                    }
                }

                stage('Sync GitHub release notes') {
                    when {
                        allOf {
                            branch 'master'
                            changeset 'docs/source/development/changes.rst'
                        }
                    }
                    // When the curated changelog changes on master,
                    // reconcile every existing GitHub Release's body
                    // against it — backfilling notes for releases that
                    // were tagged BEFORE their changes.rst section was
                    // written (the normal flow: tag first, write notes
                    // after). The release-pipeline stage that creates a
                    // release at tag time gets the minimal body; this is
                    // what fills in the real notes later.
                    //
                    // Non-fatal (UNSTABLE on failure) and idempotent
                    // (the helper PATCHes only when a body actually
                    // changed), so it is safe on every changes.rst
                    // commit. Runs the stdlib-only helper in a throwaway
                    // PYTHON_IMAGE container because it must run on docs-only
                    // commits too, where the conda-builder image is not
                    // built. Token is stage-scoped via withCredentials —
                    // same `github-token-iossifovlab` credential the
                    // release pipeline uses; a missing credential just
                    // marks the build UNSTABLE.
                    steps {
                        catchError(
                            buildResult: 'UNSTABLE',
                            stageResult: 'UNSTABLE',
                            message:
                                'GitHub release-notes sync failed ' +
                                '(non-fatal).',
                        ) {
                            withCredentials([string(
                                credentialsId: 'github-token-iossifovlab',
                                variable: 'GH_TOKEN',
                            )]) {
                                sh '''
                                    docker run --rm \
                                        -e HOME=/tmp \
                                        -e GH_TOKEN \
                                        -v "$PWD:/workspace" \
                                        -w /workspace \
                                        "${PYTHON_IMAGE}" \
                                        python \
                                          scripts/make_github_release.py \
                                          --sync-existing
                                '''
                            }
                        }
                    }
                }

                stage('Conda packages') {
                    when { not { environment name: 'DOCS_ONLY', value: 'true' } }
                    steps {
                        // On master, pin the gain-core that this build
                        // tested: the version of the wheel in
                        // dist/gain/ (gpf#1589, workspace ADR 0002). The
                        // recipes of core, federation and web_api read
                        // GAIN_CORE_SPEC. A branch build keeps it empty,
                        // so its packages accept any gain-core. On
                        // master, a failed version read fails the build:
                        // a package without the pin must not go out.
                        script {
                            env.GAIN_CORE_SPEC = ''
                            if (env.BRANCH_NAME == 'master') {
                                String gainVersion = sh(
                                    script: 'bash scripts/gain_wheel_version.sh dist/gain',
                                    returnStdout: true,
                                ).trim()
                                env.GAIN_CORE_SPEC = "==${gainVersion}"
                            }
                            echo "GAIN_CORE_SPEC=${env.GAIN_CORE_SPEC}"
                        }
                        sh '''
                            # Derive the hatch-vcs PEP 440 version from any wheel name;
                            # pass it to rattler-build via env so the conda package
                            # version matches the wheel's.
                            VCS_VERSION=$(ls dist/core/*.whl | head -1 \
                                | sed 's#.*gpf_core-##' \
                                | sed 's#-py3-none-any.whl$##')
                            echo "VCS_VERSION=$VCS_VERSION"

                            # Expand the SPA tarball into dist/web_ui/gpfjs/
                            # — the gpf-web conda recipe consumes that
                            # directory as a `path:` source. Archived as a
                            # tarball for a clean Jenkins artefact list;
                            # extracted here so rattler-build sees the
                            # directory directly (it would otherwise auto-
                            # extract the tarball with an undocumented
                            # strip-top-level behaviour). --strip-components=1
                            # drops the leading gpfjs/ prefix the tar carries,
                            # so the extracted layout sits at
                            # dist/web_ui/gpfjs/index.html etc., matching the
                            # recipe's source spec exactly. rm -rf first so a
                            # re-run on a dirty workspace doesn't accumulate
                            # stale content.
                            rm -rf dist/web_ui/gpfjs
                            mkdir -p dist/web_ui/gpfjs
                            tar -xzf dist/web_ui/gpfjs-spa.tar.gz \
                                -C dist/web_ui/gpfjs --strip-components=1

                            mkdir -p dist/conda
                            # Run the conda-builder container as the Jenkins user
                            # (instead of the image's default `mambauser`, UID
                            # 57439). rattler-build creates its output `.conda`
                            # via a 0600-mode tempfile, so files produced by
                            # mambauser end up unreadable to Jenkins on the host;
                            # matching UIDs sidesteps that entirely. HOME is
                            # redirected to /tmp because /home/mambauser is not
                            # writable by an arbitrary UID.
                            DOCKER_USER="$(id -u):$(id -g)"
                            # web_api built LAST so a missing/malformed
                            # dist/web_ui/gpfjs-spa.tar.gz (required by its
                            # recipe) doesn't abort core/federation/rest_client
                            # before they get a chance to publish. set -e in
                            # this script means a web_api conda failure still
                            # fails the stage — we just stop blocking the other
                            # three artefacts on a SPA-side regression.
                            for proj in core federation rest_client web_api; do
                                # Wipe the rattler-build output dir for this
                                # project first. `conda/` is NOT under `dist/`,
                                # so the Prepare workspace `rm -rf dist` does
                                # NOT clear it — on a reused agent workspace,
                                # conda/$proj/noarch/ otherwise accumulates one
                                # .conda per master build forever, and the `cp`
                                # below copies that whole history into the
                                # freshly-made dist/conda/. (Observed on
                                # master #5791: ~25 stale versions per package
                                # dating back ~18 days.) Wiping here keeps
                                # dist/conda/ holding ONLY this build's
                                # freshly-built packages — which is what the
                                # comment on the cp already promised, and what
                                # downstream consumers (gpf-release,
                                # gpf-docs-e2e) assume.
                                rm -rf conda/$proj
                                mkdir -p conda/$proj
                                docker run --rm \
                                    --user "$DOCKER_USER" \
                                    -e HOME=/tmp \
                                    -v $PWD:/workspace \
                                    -w /workspace \
                                    -e VCS_VERSION="$VCS_VERSION" \
                                    -e GAIN_CORE_SPEC="$GAIN_CORE_SPEC" \
                                    gpf-conda-builder-ci:${CI_TAG} \
                                    rattler-build build \
                                        --recipe $proj/conda-recipe/recipe.yaml \
                                        --output-dir conda/$proj
                                # Promote the final .conda artefact(s) out of
                                # rattler-build's working tree. conda/$proj/bld/
                                # holds 1000+ symlinks into build-env prefixes;
                                # archiveArtifacts walking that tree has raced
                                # with it. dist/conda/ stays clean and holds
                                # only the published packages.
                                cp conda/$proj/noarch/*.conda dist/conda/
                            done
                        '''
                        // On master, publish the gpf packages to the dev
                        // conda channel (gpf#1589). gain owns the rules of
                        // the channel: the build fetches the two channel
                        // scripts of gain at the commit of the tested
                        // gain-core, and gpf keeps no copy. A failed fetch
                        // or publish makes the build UNSTABLE, as in gain.
                        script {
                            if (env.BRANCH_NAME == 'master') {
                                catchError(
                                    buildResult: 'UNSTABLE',
                                    stageResult: 'UNSTABLE',
                                    message: 'dev conda channel publish failed',
                                ) {
                                    sshagent(credentials: ['wheels-seqpipe-ssh-key']) {
                                        sh '''
                                            gain_sha=$(bash scripts/gain_wheel_version.sh --sha dist/gain)
                                            gain_scripts=$(mktemp -d)
                                            trap 'rm -rf "${gain_scripts:?}"' EXIT
                                            # The short SHA of the wheel names the commit
                                            # in the URL. raw.githubusercontent.com can
                                            # also resolve a short SHA to a commit of a
                                            # fork; that needs a forged SHA prefix, and
                                            # the operator accepts the risk (gpf#1589).
                                            for name in conda_dev_channel_publish.sh conda_dev_channel_update.sh; do
                                                curl -fsSL -o "$gain_scripts/$name" \
                                                    "https://raw.githubusercontent.com/iossifovlab/gain/${gain_sha}/scripts/$name"
                                            done
                                            bash "$gain_scripts/conda_dev_channel_publish.sh" dist/conda/*.conda
                                        '''
                                    }
                                }
                            }
                        }
                    }
                }

                stage('Build & push prod images') {
                    when { not { environment name: 'DOCS_ONLY', value: 'true' } }
                    // Builds the wheel-based backend + Apache-based
                    // frontend prod images here in the root build, tags
                    // them for registry.seqpipe.org, and pushes on
                    // master. Branch builds build-but-don't-push
                    // (validates the Dockerfiles + that the wheels
                    // install). Tags pushed on master:
                    //   :${BUILD_NUMBER}  — Jenkins build identity
                    //   :${GIT_SHORT}     — immutable git-anchored handle
                    //   :latest           — moving pointer for prod
                    //
                    // Those three are a *published* contract — gpf-web-e2e
                    // pulls the upstream master build's images by
                    // :${BUILD_NUMBER} — so they are deliberately NOT
                    // branch-scoped. They are applied on the push path
                    // below, which only master reaches. Locally the
                    // images are built and cross-referenced under
                    // :${CI_TAG}, which is unique per (branch, build)
                    // so concurrent branches cannot retag each other's
                    // images out from under them (#1049).
                    environment {
                        REGISTRY      = 'registry.seqpipe.org'
                        BACKEND_REPO  = "${env.REGISTRY}/gpf-web-api"
                        FRONTEND_REPO = "${env.REGISTRY}/gpf-web-ui"
                        BUNDLE_REPO   = "${env.REGISTRY}/gpf-web"
                        GIT_SHORT     = "${env.GIT_COMMIT.take(8)}"
                        // Two secret-text credentials, set up in Jenkins.
                        // Bound here for the whole stage but only used by
                        // the master-only push path below.
                        REGISTRY_USER = credentials('user.registry.seqpipe.org')
                        REGISTRY_PASS = credentials('passwd.registry.seqpipe.org')
                    }
                    steps {
                        sh '''
                            # Pull base images up front so `docker image
                            # inspect` further down can read a populated
                            # RepoDigests. BuildKit-driven `docker build`
                            # pulls images into BuildKit's content store
                            # but doesn't always register them at the
                            # daemon level with a <repo>:<tag> +
                            # RepoDigests entry, which leaves NODE_IMAGE
                            # / HTTPD_IMAGE empty in dist/base-images.lock.
                            docker pull "${PYTHON_IMAGE}"
                            docker pull node:22.22.3-alpine
                            docker pull httpd:2.4-alpine

                            # Build backend under $CI_TAG so the
                            # frontend's and bundle's --build-args below
                            # resolve to *this* build's backend. Naming it
                            # :$BUILD_NUMBER here instead would let a
                            # concurrent branch retag that name between
                            # the builds and splice its backend into our
                            # frontend / bundle image (#1049).
                            # PYTHON_IMAGE is passed explicitly so the
                            # Dockerfile is consistent across master (this
                            # path, floating tag) and the digest-pinned
                            # release stage. Its value comes from the
                            # pipeline environment (gpf#1175).
                            docker build \
                                -f web_api/Dockerfile.production \
                                --build-arg PYTHON_IMAGE="${PYTHON_IMAGE}" \
                                -t "$BACKEND_REPO:$CI_TAG" .

                            # Build frontend; multi-stages collectstatic
                            # from the backend image we just built.
                            docker build \
                                -f web_ui/Dockerfile.production \
                                --build-arg NODE_IMAGE=node:22.22.3-alpine \
                                --build-arg HTTPD_IMAGE=httpd:2.4-alpine \
                                --build-arg BACKEND_IMAGE="$BACKEND_REPO:$CI_TAG" \
                                -t "$FRONTEND_REPO:$CI_TAG" .

                            # Build the combined bundle image: thin
                            # assembly layer that copies the venv from
                            # the backend image and the SPA + Django
                            # static from the frontend image, plus
                            # apache2 + supervisord. Single-container
                            # deploy artifact (gunicorn on loopback
                            # :9001, apache on :80).
                            docker build \
                                -f Dockerfile.production \
                                --build-arg PYTHON_IMAGE="${PYTHON_IMAGE}" \
                                --build-arg BACKEND_IMAGE="$BACKEND_REPO:$CI_TAG" \
                                --build-arg FRONTEND_IMAGE="$FRONTEND_REPO:$CI_TAG" \
                                -t "$BUNDLE_REPO:$CI_TAG" .

                            # URL-prefix support smoke (gpf#903). The
                            # entrypoint renders the prefixed Apache
                            # vhost + repoints the SPA <base href> when
                            # GPF_PREFIX is set, and Django derives
                            # FORCE_SCRIPT_NAME/STATIC_URL from
                            # WDAE_PREFIX. Verify the real image:
                            #   - root Apache config parses,
                            #   - prefixed Apache config parses,
                            #   - the SPA base href is rewritten,
                            #   - Django produces the prefixed settings.
                            IMG="$BUNDLE_REPO:$CI_TAG"
                            docker run --rm "$IMG" apache2ctl configtest
                            docker run --rm -e GPF_PREFIX=gpf "$IMG" apache2ctl configtest
                            docker run --rm -e GPF_PREFIX=gpf "$IMG" \
                                grep -q '<base href="/gpf/"' /var/www/html/index.html
                            docker run --rm -e WDAE_PREFIX=gpf "$IMG" python -c "\
from django.conf import settings; \
assert settings.FORCE_SCRIPT_NAME == '/gpf', settings.FORCE_SCRIPT_NAME; \
assert settings.STATIC_URL == '/gpf/static/', settings.STATIC_URL; \
print('gpf-web prefix settings OK')"

                            # Google Analytics injection smoke (gpf#910).
                            # The entrypoint splices a marker-guarded
                            # gtag.js block into the SPA index when
                            # GPF_GA_MEASUREMENT_ID is set, and leaves it
                            # GA-free otherwise. Verify on the real image:
                            #   - injected (with the ID) when set,
                            #   - absent when unset,
                            #   - present alongside GPF_PREFIX,
                            #   - idempotent across a re-run (one block),
                            #   - index.html keeps its mode so Apache
                            #     (www-data) can still serve it (else 403).
                            docker run --rm -e GPF_GA_MEASUREMENT_ID=G-SMOKE123 "$IMG" \
                                grep -q 'id=G-SMOKE123' /var/www/html/index.html
                            docker run --rm "$IMG" \
                                sh -c '! grep -q "gpf-ga start" /var/www/html/index.html'
                            docker run --rm -e GPF_PREFIX=gpf -e GPF_GA_MEASUREMENT_ID=G-SMOKE123 "$IMG" \
                                grep -q '<base href="/gpf/"' /var/www/html/index.html
                            docker run --rm -e GPF_PREFIX=gpf -e GPF_GA_MEASUREMENT_ID=G-SMOKE123 "$IMG" \
                                grep -q 'id=G-SMOKE123' /var/www/html/index.html
                            docker run --rm -e GPF_GA_MEASUREMENT_ID=G-SMOKE123 \
                                --entrypoint bash "$IMG" -c \
                                '/usr/local/bin/docker-entrypoint.sh true \
                                 && /usr/local/bin/docker-entrypoint.sh true \
                                 && [ "$(grep -o "gpf-ga start" /var/www/html/index.html | wc -l)" -eq 1 ]'
                            docker run --rm -e GPF_GA_MEASUREMENT_ID=G-SMOKE123 \
                                --entrypoint bash "$IMG" -c \
                                'm0=$(stat -c %a /var/www/html/index.html) \
                                 && /usr/local/bin/docker-entrypoint.sh true \
                                 && m1=$(stat -c %a /var/www/html/index.html) \
                                 && echo "index.html mode $m0 -> $m1" \
                                 && [ "$m0" = "$m1" ]'
                            echo "gpf-web GA injection smoke OK"

                            # Resolve and record the base-image digests
                            # this build used, so a future release
                            # pipeline can rebuild from a tagged commit
                            # against the same base layers. Archived
                            # below in post.always with fingerprint:true
                            # so the file survives even if the build
                            # record rotates out.
                            mkdir -p dist
                            {
                                echo "PYTHON_IMAGE=$(docker image inspect "${PYTHON_IMAGE}" \
                                    --format '{{index .RepoDigests 0}}')"
                                echo "NODE_IMAGE=$(docker image inspect node:22.22.3-alpine \
                                    --format '{{index .RepoDigests 0}}')"
                                echo "HTTPD_IMAGE=$(docker image inspect httpd:2.4-alpine \
                                    --format '{{index .RepoDigests 0}}')"
                            } > dist/base-images.lock
                            cat dist/base-images.lock

                            # Fail loud if RepoDigests came back empty.
                            # The release pipeline silently consumes
                            # whatever this file contains and an empty
                            # value only surfaces several stages later
                            # as an opaque `docker build` failure.
                            if grep -E '^[A-Z_]+=$' dist/base-images.lock; then
                                echo "ERROR: empty digest(s) in" \
                                     "dist/base-images.lock — see" \
                                     "lines above. Refusing to" \
                                     "publish a poisoned lockfile." >&2
                                exit 1
                            fi
                        '''
                        script {
                            if (env.BRANCH_NAME == 'master') {
                                // `--password-stdin` keeps the secret out
                                // of the process list / shell trace. Use
                                // `printf '%s'` (not `echo`) so the
                                // password is sent byte-for-byte: echo
                                // appends a trailing newline and POSIX
                                // /bin/sh's echo also interprets backslash
                                // escapes — both can silently mangle a
                                // valid password into a 401. The trap
                                // ensures docker logout runs even if a
                                // push fails — agents are shared, don't
                                // leave registry auth lying around.
                                sh '''
                                    # #855: docker login/logout mutate a
                                    # shared per-user ~/.docker/config.json.
                                    # On a shared agent a concurrent job's
                                    # `docker logout` EXIT trap (e.g. the
                                    # release-pipeline registry preflight)
                                    # wipes our auth between two pushes —
                                    # master #5742: push :$BUILD_NUMBER OK,
                                    # push :$GIT_SHORT -> "no basic auth
                                    # credentials". Auth instance of the
                                    # tb-w8d race documented below. A
                                    # per-build DOCKER_CONFIG makes
                                    # login/logout build-local; scoped to
                                    # this sh (not the stage env) so the
                                    # base-image pulls above keep using the
                                    # default config.
                                    export DOCKER_CONFIG="$WORKSPACE/.docker-cfg-$BUILD_NUMBER"
                                    mkdir -p "$DOCKER_CONFIG"
                                    echo "REGISTRY_USER bytes: $(printf '%s' "$REGISTRY_USER" | wc -c)"
                                    echo "REGISTRY_PASS bytes: $(printf '%s' "$REGISTRY_PASS" | wc -c)"
                                    printf '%s' "$REGISTRY_PASS" | docker login \
                                        -u "$REGISTRY_USER" \
                                        --password-stdin "$REGISTRY"
                                    trap 'docker logout "$REGISTRY" || true; rm -rf "$DOCKER_CONFIG"' EXIT
                                    # tb-w8d: tag :latest INSIDE the loop,
                                    # immediately before pushing it. gain
                                    # build #137 hit a race where a bulk
                                    # docker tag :latest at the top of the
                                    # push block was followed ~30s later
                                    # by docker push :latest failing with
                                    # "tag does not exist", because a
                                    # concurrent process on the shared
                                    # Docker daemon had untagged :latest
                                    # in between. gpf has the same shape
                                    # with one extra repo (BUNDLE) — fix
                                    # preemptively. The same applies to
                                    # all three published names: each is
                                    # derived from the build-local
                                    # :$CI_TAG image right before its
                                    # push, so the published contract
                                    # stays exactly :$BUILD_NUMBER /
                                    # :$GIT_SHORT / :latest while the
                                    # build itself stays branch-scoped
                                    # (#1049).
                                    for repo in "$BACKEND_REPO" "$FRONTEND_REPO" "$BUNDLE_REPO"; do
                                        docker tag "$repo:$CI_TAG" "$repo:$BUILD_NUMBER"
                                        docker push "$repo:$BUILD_NUMBER"
                                        docker tag "$repo:$CI_TAG" "$repo:$GIT_SHORT"
                                        docker push "$repo:$GIT_SHORT"
                                        docker tag "$repo:$CI_TAG" "$repo:latest"
                                        docker push "$repo:latest"
                                    done
                                '''
                            } else {
                                echo "Skipping registry push: " +
                                     "branch is ${env.BRANCH_NAME}, not master"
                            }
                        }
                    }
                }

                // The integration suites run as separate downstream
                // jobs (gpf-federation-integration / gpf-rest-client-
                // integration) so the heavy backend stack is wired up
                // there, not in the per-project parallel stages.
                // Declarative-pipeline default behaviour skips these
                // triggers when a previous stage failed — so they only
                // fire when core + web_api pytest came out clean (UNSTABLE
                // from lint findings does NOT skip them, which is what
                // we want).
                //
                // The downstream jobs are materialised by the
                // `gpf-seed` pipeline (jenkins-jobs/Jenkinsfile.seed,
                // tracks master). `wait: false, propagate: false`
                // means an integration regression doesn't FAIL the
                // parent — but `build()` still throws synchronously if
                // the named job doesn't exist on the controller (e.g.
                // before seed has run for the first time, or on a
                // branch where the seed hasn't been re-run since
                // those .groovy files were added). `catchError` keeps
                // those bootstrap failures non-fatal: the parent build
                // logs the error and stays UNSTABLE.
                //
                // Change-request (PR-*) builds skip all four
                // downstream triggers (#998): in a PR job
                // BRANCH_NAME is the Jenkins job name
                // (`PR-<n>-merge` / `PR-<n>-head`), not a git ref.
                // The web_e2e / federation / rest_client seeded
                // jobs load their pipeline definition from SCM via
                // `branch('${BRANCH_NAME}')`, so those runs die at
                // Jenkinsfile fetch before COMMIT_SHA precedence
                // can apply. docs-e2e's seed DSL pins
                // `branch('master')` so its definition loads, but
                // its runtime checkout of COMMIT_SHA (= GIT_COMMIT)
                // then fails on PR-merge builds — that merge commit
                // is synthesized locally by Jenkins and absent from
                // the GitHub remote. Same-repo PRs lose no
                // coverage: the source branch's own job fires the
                // same triggers for the same commits.

                stage('Trigger web_e2e') {
                    when {
                        allOf {
                            not { environment name: 'DOCS_ONLY', value: 'true' }
                            not { changeRequest() }
                        }
                    }
                    // Downstream gate for the gpf-web-e2e job (DSL at
                    // web_e2e/jenkins-jobs/e2e.groovy). Runs on every
                    // branch — the e2e job clones the same branch /
                    // commit and either pulls the prod images this
                    // pipeline just pushed (master only) or copies
                    // the wheel artefacts archived above
                    // (`dist/core/*.whl` + `dist/web_api/*.whl`) and
                    // builds the prod images locally.
                    steps {
                        catchError(
                            buildResult: 'UNSTABLE',
                            stageResult: 'UNSTABLE',
                            message:
                                'Could not trigger ' +
                                'gpf-web-e2e; has gpf-seed ' +
                                'materialised it yet?',
                        ) {
                            build(
                                job: '/gpf-web-e2e',
                                parameters: [
                                    string(
                                        name: 'BRANCH_NAME',
                                        value: env.BRANCH_NAME,
                                    ),
                                    string(
                                        name: 'COMMIT_SHA',
                                        value: env.GIT_COMMIT ?: '',
                                    ),
                                    string(
                                        name: 'UPSTREAM_PROJECT',
                                        value: env.JOB_NAME,
                                    ),
                                    string(
                                        name: 'UPSTREAM_BUILD',
                                        value: env.BUILD_NUMBER,
                                    ),
                                ],
                                wait: false,
                                propagate: false,
                            )
                        }
                    }
                }

                stage('Trigger federation integration') {
                    when {
                        allOf {
                            not { environment name: 'DOCS_ONLY', value: 'true' }
                            not { changeRequest() }
                        }
                    }
                    steps {
                        catchError(
                            buildResult: 'UNSTABLE',
                            stageResult: 'UNSTABLE',
                            message:
                                'Could not trigger ' +
                                'gpf-federation-integration; has ' +
                                'gpf-seed materialised it yet?',
                        ) {
                            build(
                                job: '/gpf-federation-integration',
                                parameters: [
                                    string(
                                        name: 'BRANCH_NAME',
                                        value: env.BRANCH_NAME,
                                    ),
                                    string(
                                        name: 'COMMIT_SHA',
                                        value: env.GIT_COMMIT ?: '',
                                    ),
                                    string(
                                        name: 'UPSTREAM_PROJECT',
                                        value: env.JOB_NAME,
                                    ),
                                    string(
                                        name: 'UPSTREAM_BUILD',
                                        value: env.BUILD_NUMBER,
                                    ),
                                ],
                                wait: false,
                                propagate: false,
                            )
                        }
                    }
                }

                stage('Trigger rest_client integration') {
                    when {
                        allOf {
                            not { environment name: 'DOCS_ONLY', value: 'true' }
                            not { changeRequest() }
                        }
                    }
                    steps {
                        catchError(
                            buildResult: 'UNSTABLE',
                            stageResult: 'UNSTABLE',
                            message:
                                'Could not trigger ' +
                                'gpf-rest-client-integration; has ' +
                                'gpf-seed materialised it yet?',
                        ) {
                            build(
                                job: '/gpf-rest-client-integration',
                                parameters: [
                                    string(
                                        name: 'BRANCH_NAME',
                                        value: env.BRANCH_NAME,
                                    ),
                                    string(
                                        name: 'COMMIT_SHA',
                                        value: env.GIT_COMMIT ?: '',
                                    ),
                                    string(
                                        name: 'UPSTREAM_PROJECT',
                                        value: env.JOB_NAME,
                                    ),
                                    string(
                                        name: 'UPSTREAM_BUILD',
                                        value: env.BUILD_NUMBER,
                                    ),
                                ],
                                wait: false,
                                propagate: false,
                            )
                        }
                    }
                }

                stage('Trigger docs-e2e') {
                    when {
                        allOf {
                            not { environment name: 'DOCS_ONLY', value: 'true' }
                            not { changeRequest() }
                        }
                    }
                    // Guide-accuracy regression for the GPF
                    // Getting Started Guide — see #871 (parent
                    // epic) and #872 (v1 infrastructure +
                    // main-body suite). Pipeline definition at
                    // docs_e2e/Jenkinsfile.docs-e2e, materialised
                    // by docs_e2e/jenkins-jobs/docs_e2e.groovy
                    // via the Apply Job DSL stage above.
                    //
                    // Same shape as the other Trigger stages:
                    // gated on `not DOCS_ONLY` and not a
                    // change-request build (#998), wait:false /
                    // propagate:false so a docs-e2e failure
                    // surfaces in its own job history without
                    // blocking parent FAILURE. catchError keeps
                    // a missing seed (e.g. on a brand-new
                    // branch before gpf-seed has re-run) from
                    // becoming fatal — parent stays UNSTABLE.
                    //
                    // Getting-Started carve-out (#905): a pure prose
                    // edit to docs/source/administration/getting_started/**
                    // is treated as NOT docs-only by the `Detect change
                    // scope` stage (DOCS_ONLY=false), so this stage runs
                    // and the guide-accuracy suite fires on guide-only
                    // changes — see that stage's comment for why a guide
                    // edit must run full CI (docs-e2e needs this build's
                    // fresh conda artefacts).
                    steps {
                        catchError(
                            buildResult: 'UNSTABLE',
                            stageResult: 'UNSTABLE',
                            message:
                                'Could not trigger ' +
                                'gpf-docs-e2e; has gpf-seed ' +
                                'materialised it yet?',
                        ) {
                            build(
                                job: '/gpf-docs-e2e',
                                parameters: [
                                    string(
                                        name: 'BRANCH_NAME',
                                        value: env.BRANCH_NAME,
                                    ),
                                    string(
                                        name: 'COMMIT_SHA',
                                        value: env.GIT_COMMIT ?: '',
                                    ),
                                    string(
                                        name: 'UPSTREAM_PROJECT',
                                        value: env.JOB_NAME,
                                    ),
                                    string(
                                        name: 'UPSTREAM_BUILD',
                                        value: env.BUILD_NUMBER,
                                    ),
                                ],
                                wait: false,
                                propagate: false,
                            )
                        }
                    }
                }
            }
        }
    }

    post {
        always {
            script {
                // All coverage is published here, in a controlled ORDER,
                // rather than in the per-project parallel post blocks. The
                // multibranch "Coverage" column shows the *first-registered*
                // CoverageBuildAction (Coverage plugin's
                // CoverageMetricColumn.getAction(); no id selector), and
                // parallel post blocks register in nondeterministic
                // stage-completion order — so per-project reports there made
                // the column show whichever stage finished first, not a
                // combined number.
                //
                // Register the COMBINED report first (owns the column), then
                // the per-project reports (drill-down + trend charts).
                // Order among the per-project ones is cosmetic (sidebar
                // listing). In post.always (not a stage) so coverage
                // publishes on red builds too; failOnError:false makes each
                // call a no-op on docs-only / tag builds where its file is
                // absent. Only core/web_api/web_ui produce coverage.xml
                // (federation/rest_client run skipPytest); the combined glob
                // matches exactly those top-level files, and the per-project
                // loop lists only them so we never create empty 0% actions.
                recordCoverage(
                    tools: [[parser: 'COBERTURA', pattern: 'reports/*/coverage.xml']],
                    id: 'coverage',
                    name: 'Combined coverage',
                    skipPublishingChecks: true,
                    failOnError: false,
                )
                for (proj in ['core', 'web_api', 'web_ui']) {
                    recordCoverage(
                        tools: [[parser: 'COBERTURA',
                                 pattern: "reports/${proj}/coverage.xml"]],
                        id: "${proj}-coverage",
                        name: "${proj} coverage",
                        skipPublishingChecks: true,
                        failOnError: false,
                    )
                }
                // The CRAP table of core (#1187) as a sidebar page of the
                // build. reports/core exists in every build, because
                // Prepare workspace writes the churn log there, so
                // allowMissing alone never hides the link. The
                // fileExists guard skips the page in a docs-only build
                // and in a core stage that died before crapper ran.
                // includes keeps the other reports of reports/core out
                // of the stored page.
                if (fileExists('reports/core/crap.html')) {
                    publishHTML(target: [
                        reportDir: 'reports/core',
                        reportFiles: 'crap.html',
                        includes: 'crap.html',
                        reportName: 'CRAP report',
                        allowMissing: true,
                        alwaysLinkToLastBuild: false,
                        keepAll: true,
                    ])
                }
                archiveArtifacts(
                    artifacts: 'reports/**/*.xml, reports/*/crap.txt, ' +
                               'reports/*/crap.html',
                    allowEmptyArchive: true,
                    fingerprint: false,
                )
                // dist/web_ui/gpfjs-spa.tar.gz is the conda-flavoured
                // Angular dist tarball; gpf-release fetches it from
                // this archive via copyArtifacts and the Conda
                // packages stage extracts it before feeding it to
                // the gpf-web conda recipe. fingerprint:true makes
                // the file findable even if the build record itself
                // rotates out, mirroring the gain wheel pattern.
                archiveArtifacts(
                    artifacts: 'dist/**/*.whl, dist/**/*.tar.gz, dist/web_ui/gpfjs-spa.tar.gz, dist/conda/*.conda, dist/base-images.lock, dist/gain-conda/*.conda',
                    allowEmptyArchive: true,
                    fingerprint: true,
                )
            }
            // Ownership assertion (#1031). Every container that touches
            // the checkout has exited by now; nothing under it (bar
            // .git) may be owned by another UID. Fails loudly in the
            // build that left it, naming the paths, rather than in a
            // `Checkout SCM` weeks later in whatever build lands in this
            // slot. Here — after the reports and artefacts above are
            // published — so a red test stage still reports its verdict
            // and cannot hide the assertion.
            sh '''
                foreign="$(find "$PWD" -path "$PWD/.git" -prune \
                    -o ! -user "$(id -u)" -print)"
                if [ -n "$foreign" ]; then
                    echo "Workspace entries left owned by another uid (#1031):" >&2
                    echo "$foreign" >&2
                    exit 1
                fi
            '''
        }
        // `always` above must run before these so the test-result action
        // zulipAlert() reads is already attached to the build.
        failure {
            // Wrapped in an explicit node block: a pipeline-init failure can
            // tear down the outer agent before post runs, leaving zulipSend
            // without a FilePath context.
            node('builder') {
                zulipSend(
                    topic: "${env.JOB_NAME}",
                    message: zulipAlert('FAILED', '❌'),
                )
            }
        }
        unstable {
            node('builder') {
                zulipSend(
                    topic: "${env.JOB_NAME}",
                    message: zulipAlert('UNSTABLE', '⚠️'),
                )
            }
        }
        cleanup {
            sh '''
                # Remove exactly the names this build created — all of
                # them $CI_TAG-scoped. An rmi of an unscoped
                # <name>:$BUILD_NUMBER here would untag a concurrent
                # branch's image and reintroduce #1049 wholesale.
                for img in gpf-core-ci gpf-web-api-ci gpf-web-ui-ci gpf-federation-ci gpf-rest-client-ci gpf-conda-builder-ci \
                           gpf-core-duckdb2-ci gpf-web-api-duckdb2-ci; do
                    docker rmi "$img:${CI_TAG}" 2>/dev/null || true
                done
                # Registry-prefixed prod images. The build-local
                # :$CI_TAG image is ours on every branch.
                for repo in registry.seqpipe.org/gpf-web-api \
                            registry.seqpipe.org/gpf-web-ui \
                            registry.seqpipe.org/gpf-web; do
                    docker rmi "$repo:${CI_TAG}" 2>/dev/null || true
                done
                # The published :$BUILD_NUMBER / :$GIT_SHORT / :latest
                # names are only ever created on the master push path, so
                # only master removes them. Doing this unconditionally
                # let a branch build untag whichever master build was
                # pushing right then — the tb-w8d ":latest tag does not
                # exist" race. GIT_SHORT may be unset if the build failed
                # before that stage — the rmi just no-ops then.
                if [ "${BRANCH_NAME:-}" = master ]; then
                    for repo in registry.seqpipe.org/gpf-web-api \
                                registry.seqpipe.org/gpf-web-ui \
                                registry.seqpipe.org/gpf-web; do
                        for tag in "$BUILD_NUMBER" "${GIT_COMMIT:0:8}" latest; do
                            docker rmi "$repo:$tag" 2>/dev/null || true
                        done
                    done
                fi
            '''
        }
    }
}
