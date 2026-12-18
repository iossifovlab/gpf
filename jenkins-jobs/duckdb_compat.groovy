// Jenkins Job DSL definition for the gpf-duckdb-compat job.
// Materialised by the inline `Apply Job DSL` stage in the root
// Jenkinsfile (master branch); the script path below loads this
// repo's DuckDB compatibility pipeline (gpf#1662).
//
// The job installs gpf from the dev conda channel into fresh envs.
// It checks that gpf works with DuckDB 1.5 on dory, which has no
// AVX2, and that the DuckDB files of gpf move between DuckDB 2 and
// DuckDB 1.5 in both directions.
// Triggered nightly from the gpf-nightly orchestrator with
// BRANCH_NAME master; can also be run on demand against a branch.
// The job loads its pipeline and the check script from the head of
// BRANCH_NAME. It always tests the gpf-core of the dev conda channel.
//
// gpf-nightly calls this job beside gpf-python-matrix, with
// `propagate: false`: a red run does not change the nightly result.
// The job therefore sends its own Zulip alert on a failed, unstable
// or aborted run (topic: nightly). The job aborts a run after 1 hour.
//
// First-run note: after `Apply Job DSL` applies this file, a
// Jenkins admin may need to approve the script under
// Manage Jenkins → In-process Script Approval.

// Declared at the Jenkins root (not under `iossifovlab/`): that
// path is a GitHub Organization Folder and rejects Job-DSL-managed
// children. Sibling of `gpf-nightly` and `gpf-python-matrix`.
pipelineJob('gpf-duckdb-compat') {
    description(
        'Installs gpf from the dev conda channel with DuckDB 2 on an ' +
        'agent with AVX2 and with DuckDB 1.5 on dory, which has no ' +
        'AVX2. Writes a pheno database and a gene profile database ' +
        'with each DuckDB major and reads them with the other one. ' +
        'Triggered nightly via gpf-nightly beside gpf-python-matrix, ' +
        'so its result never changes the nightly result. Aborts a ' +
        'run after 1 hour. Sends a Zulip alert on a failed, unstable ' +
        'or aborted run (topic: nightly).')

    logRotator {
        numToKeep(40)
    }

    parameters {
        stringParam(
            'BRANCH_NAME',
            'master',
            'Branch to load the pipeline and the check script from. ' +
            'Default master is what the gpf-nightly trigger runs.',
        )
    }

    definition {
        cpsScm {
            scm {
                git {
                    remote {
                        url('https://github.com/iossifovlab/gpf.git')
                    }
                    // Single-quoted Groovy string so `${BRANCH_NAME}` is
                    // stored literally in the SCM config XML; Jenkins's git
                    // plugin expands it at checkout time from the
                    // BRANCH_NAME build parameter declared above.
                    branch('${BRANCH_NAME}')
                }
            }
            scriptPath('Jenkinsfile.duckdb-compat')
            lightweight()
        }
    }
}
