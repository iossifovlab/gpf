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

