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

