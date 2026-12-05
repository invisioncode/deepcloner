# DeepCloner Generalizable Multi-Archetype Benchmark Suite (Phase 14)

This suite evaluates DeepCloner across **10 distinct website archetypes** using **14 independent, un-collapsed metrics** compared against the frozen pre-upgrade `v1.6.1` baseline (`benchmark/baselines/v1.6.1-baseline.json`).

## Archetypes Covered (`benchmark/datasets/archetypes.json`)
1. `01-landing` — Landing page
2. `02-corporate` — Corporate multi-page site
3. `03-ecommerce` — E-commerce catalog with dynamic `/items/:id` routes
4. `04-saas-dashboard` — SaaS telemetry dashboard + REST/GraphQL payloads
5. `05-authenticated-app` — Authenticated app (guest redirects + `403` restricted route `UNKNOWN`)
6. `06-content-heavy` — Editorial article/docs with pagination and lazy media
7. `07-multilingual` — Multilingual + RTL (`en` / `vi` / `ar`)
8. `08-responsive-adaptive` — Responsive + Adaptive mobile/desktop layout divergence
9. `09-interactive-spa` — Interactive state machine (`tabs`, `accordion`, `modal`, `search`, async states)
10. `10-complex-multi-route` — Deep multi-route portal with `sitemap.xml` and nested navigation

Complemented by real external reference benchmarks:
- `examples/01-saucedemo-regen` (`25/25` PASS)
- `examples/02-independent-website` (`9/9` PASS)

## Un-Collapsed 14 Metrics
Every metric has an independent measurement procedure and explicit `PASS` / `FAIL` / `NOT_TESTED` threshold in `scorecard.json`:
`routeCoverage`, `pageTemplateCoverage`, `interactionCoverage`, `visualSimilarity`, `layoutAccuracy`, `assetAccuracy`, `responsiveAccuracy`, `functionalPassRate`, `accessibility`, `performance`, `repairSuccessRate`, `agentCompatibility`, `executionCost`, `executionTime`.

## Execution
```bash
python benchmark/run_benchmarks.py --out-dir benchmark
```
