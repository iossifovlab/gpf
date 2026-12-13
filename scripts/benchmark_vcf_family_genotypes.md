# Haploid family classification proof

The change classifies each haploid call from its observed allele.
The serialized genotype keeps its second slot of `-2`.
The tests replace these former behavior pins:

- An all-reference haploid family returned `(False, False, False)`.
  The family now returns `(True, False, False)`.
- An all-missing haploid family returned `(False, False, True)`.
  The family now returns `(False, True, True)`.

The same rules apply to families with both haploid and diploid calls.
The iterator now applies the reference and unknown-family filters to these families.
A supplied `(-2, -2)` still returns `(False, False, False)`.
Triploid error handling stays outside this change.

From `core`, run the proofs in the prepared environment:

```bash
timeout -k 30 540 uv run --no-sync pytest tests/small/variant_loaders/vcf
timeout -k 30 540 uv run --no-sync python ../scripts/benchmark_vcf_family_genotypes.py --base b39f400228f30be15ea9f075d94100e877458ebd --output ../scripts/benchmark_vcf_family_genotypes.json
```

The VCF suite reported `164 passed, 1 skipped`.
The skipped test requires S3 testing to be enabled.
The tests and the benchmark ran in the agent's 8 GB memory scope.

The [script](benchmark_vcf_family_genotypes.py) loads the local base with `git show`.
The script imports the checkout loader in the same process and environment.
The base commit is `b39f400228f30be15ea9f075d94100e877458ebd`.

The workload matches #1484: 2,000 families, 7,999 people and 50 genotype dictionaries.
Families have three to five people.
Seed 0 selects mostly reference calls, with diploid, haploid and missing calls.
The generator omits 2% of the samples.
The iterator excludes reference genotypes, unknown families and unknown people.
Each method alternates five base runs and five head runs.
Each run uses its best time from three passes.

| Method | Base median, seconds | Head median, seconds | Head divided by base |
| --- | ---: | ---: | ---: |
| `_collect_family_genotype` | 0.173040284 | 0.176240078 | 1.018492 |
| `family_genotype_iterator` | 0.333273581 | 0.334601159 | 1.003983 |

Both ratios satisfy the maximum of 1.05.
The [measurements](benchmark_vcf_family_genotypes.json) include every pass, each minimum and each median.
The measurements also record the environment, workload and hashes of both loader sources.
