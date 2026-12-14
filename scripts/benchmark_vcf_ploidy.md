# Unsupported VCF ploidy proof

## Behavior

The collector now raises `ValueError` for a genotype with more than two alleles.
The error contains the family ID, the person ID and the genotype:

```text
Unsupported VCF genotype ploidy for family 'f1', person 'mom': (0, 0, 1)
```

The regression replaces the old `AssertionError` expectation.
Normal Python previously raised that assertion with family and person objects.
Optimized Python previously discarded the assertion and accepted the triploid call.
Both modes now raise the same `ValueError` with the same diagnostic.
The haploid classification and padding tests remain covered.

From `core`, run each command in the prepared environment:

```bash
timeout -k 30 540 uv run --no-sync pytest tests/small/variant_loaders/vcf/test_vcf_families_genotypes_collect.py
timeout -k 30 540 uv run --no-sync python -O -m pytest tests/small/variant_loaders/vcf/test_vcf_families_genotypes_collect.py -k triploid
timeout -k 30 540 uv run --no-sync pytest tests/small/variant_loaders/vcf
```

The collector module reported `40 passed`.
The optimized regression reported `1 passed, 39 deselected`.
Pytest emitted its expected warning about assertions outside test modules under `-O`.
The VCF suite reported `164 passed, 1 skipped`.
The skipped test requires S3 testing to be enabled.
The tests and the benchmark ran in the agent's 8 GB memory scope.

## Timing

The base is layer 17, commit `e8bf9b5bfe2dab9e9b457787b724eeec5c56fa19`.
The [local script](benchmark_vcf_family_genotypes.py) loads that commit with `git show`.
The script imports the checkout loader in the same process and prepared environment.
The script now defaults to layer 17.
The earlier haploid proof command pins its original base explicitly.

From `core`, run:

```bash
timeout -k 30 540 uv run --no-sync python ../scripts/benchmark_vcf_family_genotypes.py --base e8bf9b5bfe2dab9e9b457787b724eeec5c56fa19 --output ../scripts/benchmark_vcf_ploidy.json
```

The #1484 workload has 2,000 families, 7,999 people and 50 genotype dictionaries.
Families have three to five people.
Seed 0 selects diploid, haploid and missing calls, with 2% of samples omitted.
The iterator excludes reference genotypes, unknown families and unknown people.
Each method alternates five base runs and five head runs.
Each run uses its best time from three passes.

| Method | Base median, seconds | Head median, seconds | Head divided by base |
| --- | ---: | ---: | ---: |
| `_collect_family_genotype` | 0.181792087 | 0.182418659 | 1.003447 |
| `family_genotype_iterator` | 0.346301138 | 0.344022793 | 0.993421 |

Both ratios satisfy the maximum of 1.05.
The [measurements](benchmark_vcf_ploidy.json) include all 60 passes, each minimum and each median.
The measurements also record the environment, workload and hashes of both loader sources.
