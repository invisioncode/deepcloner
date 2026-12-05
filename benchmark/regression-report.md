# DeepCloner Before-vs-After Benchmark & Regression Report

- **Baseline Commit**: `b09c7bf998c2585ee945ee6704e6c5419a7ed13e` (`v1.6.1`)
- **Baseline Archetypes Covered**: `2 / 10` (`ecommerce, saas_dashboard`)
- **Upgraded Archetypes Evaluated**: `10 / 10` (Status: `PASS`)
- **Existing Real Benchmarks**: SauceDemo Regen `25/25 PASS`, NordicOps `9/9 PASS` (unchanged / preserved).
- **Paid External API Calls**: `0` (100% local deterministic execution).

## Un-Collapsed 14-Metric Scorecard Across 10 Website Archetypes

| Archetype | Route Cov | Template Cov | Interact Cov | SSIM | Layout | Resp | A11y | Perf (LCP ms) | Repair (Before->After) | Output Contract | Time (s) | Status |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|---:|---|
| `01-landing` | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 | 1.0 | `PASS` | `PASS` (40) | 1.0 | `True` | 4.18 | `PASS` |
| `02-corporate` | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 | 1.0 | `PASS` | `PASS` (32) | 1.0 | `True` | 4.14 | `PASS` |
| `03-ecommerce` | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 | 1.0 | `PASS` | `PASS` (28) | 1.0 | `True` | 4.11 | `PASS` |
| `04-saas-dashboard` | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 | 1.0 | `PASS` | `PASS` (36) | 1.0 | `True` | 4.14 | `PASS` |
| `05-authenticated-app` | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 | 1.0 | `PASS` | `PASS` (32) | 1.0 | `True` | 4.16 | `PASS` |
| `06-content-heavy` | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 | 1.0 | `PASS` | `PASS` (32) | 1.0 | `True` | 4.06 | `PASS` |
| `07-multilingual` | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 | 1.0 | `PASS` | `PASS` (32) | 1.0 | `True` | 4.05 | `PASS` |
| `08-responsive-adaptive` | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 | 1.0 | `PASS` | `PASS` (32) | 1.0 | `True` | 4.18 | `PASS` |
| `09-interactive-spa` | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 | 1.0 | `PASS` | `PASS` (32) | 1.0 | `True` | 4.17 | `PASS` |
| `10-complex-multi-route` | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 | 1.0 | `PASS` | `PASS` (44) | 1.0 | `True` | 4.32 | `PASS` |
