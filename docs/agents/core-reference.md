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

