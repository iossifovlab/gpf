# Summary variant construction timing

Base: `f2820fe168be37eac6723dfb71f7d5f7d2e13781`
(`stack/1522/11-remove-deprecated-parquet-writer`).

Run from `core` in the prepared environment:

```bash
uv run --no-sync python ../scripts/benchmark_summary_variant_records.py
```

The [script](benchmark_summary_variant_records.py) loads the base module with
local `git show` and imports the checkout module for the head.
Each timed run constructs 100,000 summary variants from fresh substitution
records from `test_summary_allele_from_record.make_record`.
Imports and record preparation occur outside the timer.
The default case passes no transmission override.
The override case passes `TransmissionType.denovo`.
Each case alternates base and head for five runs each.

The proof ran with Python 3.12.3 in the agent's 8 GB memory scope.
The command had a 540-second timeout and exited with code 0 after 19 seconds.
Core static checks overlapped part of the benchmark.

Times in seconds, in alternating execution order:

| Run | Default base | Default head | Override base | Override head |
| --- | --- | --- | --- | --- |
| 1 | 0.791057102 | 0.766675714 | 0.820980129 | 0.758846968 |
| 2 | 0.774949230 | 0.778508930 | 0.813709054 | 0.757545392 |
| 3 | 0.773070692 | 0.771507841 | 0.817746255 | 0.762984440 |
| 4 | 0.776500271 | 0.783607222 | 0.824131982 | 0.790837917 |
| 5 | 0.802432339 | 0.781654693 | 0.865895676 | 0.763367698 |
| Median | 0.776500271 | 0.778508930 | 0.820980129 | 0.762984440 |

Head divided by base: default **1.002587**, override **0.929358**.
Both ratios satisfy the maximum of **1.05**.

The regression tests replace two former behavior pins:

- An explicit transmission override changed the caller's record.
- A missing `alternative` raised `KeyError`.

The override now applies to the returned allele property and its attributes.
The caller's record keeps its original contents.
A missing `alternative` now produces an allele with no alternative.
Integer transmission attributes retain their representation without an override.

Both changed behaviors failed their regression tests before the fixes.
After the fixes, the variants suite reported `327 passed`:

```bash
cd core && uv run --no-sync pytest tests/small/variants
```
