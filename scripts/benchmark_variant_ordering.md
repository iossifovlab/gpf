# Variant comparison timing

Base: `ca85b7b9bdac5cc5c2c610c65f2f78067f650ca2`
(`stack/1522/09-diagnose-equal-repeat-alleles`).

The script is [benchmark_variant_ordering.py](benchmark_variant_ordering.py).
The script imports `make_variant` from the existing ordering test.
Each operator cycles three prebuilt pairs equally for 150,000 comparisons.
The pairs are `chr1:1` and `chr1:2`, `chr2:900` and `chr10:10`, and two alleles at `chr1:1`.
Construction and imports occur outside the timer.

Export the base under an ignored directory in the worktree:

```bash
mkdir -p .timing
timing_dir=$(mktemp -d .timing/order-1491-XXXXXX)
git archive -o "$timing_dir/base.tar" ca85b7b9bdac5cc5c2c610c65f2f78067f650ca2 core
tar -xf "$timing_dir/base.tar" -C "$timing_dir"
```

From `core`, run the same script with the same prepared environment.
Alternate the base command and the head command five times.
Replace `<timing_dir>` with the directory from the export step.

```bash
timeout -k 30 540 uv run --no-sync python ../scripts/benchmark_variant_ordering.py ../<timing_dir>/core
timeout -k 30 540 uv run --no-sync python ../scripts/benchmark_variant_ordering.py .
```

The proof ran in the agent's 8 GB memory scope with Python 3.12.3.
The script printed these imported paths, relative to the worktree, on every run:

| Side | Module | Path |
| --- | --- | --- |
| Base | Factory | `.timing/order-1491-0VxmWR/core/tests/small/variants/test_summary_variant_ordering.py` |
| Base | Variants | `.timing/order-1491-0VxmWR/core/gpf/variants/variant.py` |
| Head | Factory | `core/tests/small/variants/test_summary_variant_ordering.py` |
| Head | Variants | `core/gpf/variants/variant.py` |

Times in seconds, in alternating execution order:

| Run | Base `<` | Head `<` | Base `>` | Head `>` |
| --- | --- | --- | --- | --- |
| 1 | 0.029278666014 | 0.025893879007 | 0.028520032065 | 0.025815077941 |
| 2 | 0.026483820984 | 0.024221685017 | 0.029605283984 | 0.024364078999 |
| 3 | 0.028530062060 | 0.025137063931 | 0.031156623969 | 0.025787626044 |
| 4 | 0.025555561995 | 0.031731985975 | 0.028026591986 | 0.026922189048 |
| 5 | 0.026488870964 | 0.024197084946 | 0.029412119999 | 0.023863548064 |
| Median | 0.026488870964 | 0.025137063931 | 0.029412119999 | 0.025787626044 |

Head divided by base: `<` **0.948967**, `>` **0.876769**.
Both ratios satisfy the maximum of **1.05**.

The tests replace these former behavior pins:

- Different chromosomes could be neither less nor greater.
- Chromosome names compared as plain strings.
- Unrelated objects returned `False` in both operand directions.
- `sorted` failed to produce chromosome and position order.

The tests now cover natural names, spelling ties, Python's comparison protocol,
and the inherited comparisons of family variants after chromosome assignment.
