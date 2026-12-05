# DeepCloner Current-State Architecture Audit (`v1.6.1` Baseline)

- **Audited Repository**: `https://github.com/invisioncode/deepcloner`
- **Audited Commit SHA**: `b09c7bf998c2585ee945ee6704e6c5419a7ed13e` (`master`, tag `v1.6.1`)
- **Audit Method**: Direct source inspection of `SKILL.md`, `ARCHITECTURE.md`, `universal_installer.py`, `adapters/registry.json`, `25` scripts in `scripts/`, `12` reference files in `references/`, `7` GitHub Actions workflows, `13` test suites in `tests/`, `3` examples in `examples/`, and `browser-extension/` / `extension/`. No capability is claimed solely from file names or prompt prose.

---

## 1. Repository Baseline Summary

- **Automated Test Suite (`b09c7bf`)**: `111 passed, 16 subtests passed in 19.41s` (`pytest -v`, Python 3.15 `.venv`), `node --check` passed on `scripts/*.mjs` and `extension/*.js`.
- **Distribution Pipeline (`b09c7bf`)**: Builds and validates `18` ZIP archives across `12` AI agent platforms (`adapters/registry.json`) and `4` MV3 browser extensions (`browser-extension/build.py`) + `SHA256SUMS.txt` + `sbom.cdx.json` + `RELEASE_MANIFEST.json`.
- **Verified Benchmarks (`b09c7bf`)**:
  - `examples/01-saucedemo-regen/`: `25/25` visual + functional PASS (`quality-gate.json`: PASS).
  - `examples/02-independent-website/` (NordicOps): `9/9` visual + functional PASS (`quality-gate.json`: PASS).
  - `examples/01-saucedemo/`: Intentionally frozen historical baseline (`2/25`).
  - **Archetype Coverage**: Only `2` of `10` requested website archetypes (E-commerce via SauceDemo, SaaS/Ops dashboard via NordicOps) are covered in benchmarks.

---

## 2. Structural Duplication, Schema Fragmentation & Doc Drift

1. **Duplicate Visual Diff Modules**:
   - `scripts/visual_diff.py` (22 lines, raw RGB mean diff)
   - `scripts/cross_device_visual_qa.py` (258 lines, `maxDiffRatio` + `maxMeanDiff` + `ignoreRegions`)
   - `scripts/component_visual_diff.py` (413 lines, `PIXEL_TOLERANCE=12` + windowed SSIM + DPR boxes + `aggregate_final_gate`)
   - **Finding**: Incompatible thresholds/schemas (`maxDiffRatio` vs `meanNormalizedDiff`), duplicated pixel loop math, and no unified 10-category root-cause classifier.
2. **Fragmented Evidence & Quality Schemas**:
   - `scripts/import_evidence.py` / `scripts/blueprint.py` (`deepcloner-browser-evidence/v1`, `e_*` IDs from extension bundles)
   - `scripts/evidence_completeness.py` (`deepcloner-evidence-completeness/v1`, `BROWSER_COLLECTOR_JS`)
   - `scripts/verify.py` (`schemaVersion: 1` manifest consistency only)
   - `scripts/quality_gate.py` (`deepcloner-quality-gate/v1`) vs `component_visual_diff.aggregate_final_gate` (`deepcloner-benchmark-quality-gate/v2`)
   - **Finding**: No single `evidenceId`-indexed store tying DOM, network, design tokens, interaction transitions, visual diffs, and confidence scores together.
3. **Two i18n Layers**:
   - `scripts/i18n_catalog.py` + `scripts/check_i18n.py` (v1.5.1) alongside `scripts/i18n_scaffold.py` (v1.6.0).
4. **Documentation Drift**:
   - `ARCHITECTURE.md` still refers to "11 supported AI agent platforms" and "Gate 0–4" (from v1.5.5), whereas `adapters/registry.json` has `12` platforms and `SKILL.md` enforces the 17-stage contract.
5. **Runtime Discovery & Intelligence Gaps**:
   - `scripts/capture.mjs` (58 lines) passively loads ONE URL and scrapes visible links without multi-route crawling, clicking/hovering/keyboard state exploration, API/GraphQL/WebSocket payload-shape extraction, `DESIGN.md` extraction, or accessibility/performance auditing.

---

## 3. 12-Capability Audit Matrix

| # | Capability | Implementation Status | Verification Status | Evidence & Observed Gaps |
|---|---|---|---|---|
| 1 | **Evidence & Confidence Engine** | Partially Implemented / Needs Refactoring | Partially Verified | `blueprint.py` creates `e_*` hashes only for extension bundles; `visual_repair_loop.py` uses `profile:state`; lacks unified `evidence-map.json`, deterministic `confidenceScore` rubric, `CONFLICTED` state, and `confidence-report.md`. |
| 2 | **Intelligent Website Discovery** | Missing (Minimal Stub) | Not Verified | `capture.mjs` collects `<a href>` on 1 URL without following links; no `sitemap.xml` analysis, BFS crawl budget, dynamic route clustering (`/items/:id`), template detection, duplicate check, or `route-graph.json`. |
| 3 | **Interaction Intelligence** | Partially Implemented (Data Structure Only) | Not Verified | `adaptive_ui.py` writes supplied `interaction-states.json`; `capture.mjs` never clicks, hovers, types, or presses keys; no state-machine inference, `OBSERVED`/`EXPECTED`/`UNVERIFIED` distinction, or generated `interaction-test-cases.json`. |
| 4 | **Authenticated Application Intelligence** | Partially Implemented | Partially Verified | `browser_session.mjs` & `access_assess.mjs` handle safe GUI Chromium profile login and 401/403/CAPTCHA heuristics, but lack guest-vs-authenticated route diffing, role-UI hints, redirect/timeout detection, and automated secret stripping. |
| 5 | **Network & API Intelligence** | Missing (Minimal Stub) | Not Verified | `capture.mjs` logs `{url, status, type, contentType}` only; no REST/GraphQL/WebSocket classifier, sanitized request/response shape extractor, `data-dependency-map.json`, or backend strategy selector. |
| 6 | **Design Intelligence** | Missing (Raw CSS Dump Only) | Not Verified | `evidence_completeness.py` dumps raw `:root` vars & computed styles on `<=350` nodes; no semantic design tokens, `DESIGN.md`, `component-inventory.md`, `preview.html`/`preview-dark.html`, or Mode A vs Mode B (`awesome-design-md`) isolation. |
| 7 | **Asset & Media Intelligence** | Partially Implemented | Verified (Image Rights) | `asset_pipeline.py` enforces image license + exact copy (`ASSET_MANIFEST.json`); lacks `video`/icon/`@font-face` classification, lazy-loading/`srcset` analysis, thumbnail-vs-full-res detection, SHA deduplication, and `asset-usage-report.md`. |
| 8 | **Multi-Device Intelligence** | Implemented (Core) / Partial Gaps | Verified (8 Profiles) | `device_profiles.py` & `adaptive_ui.py` classify 7 adaptation strategies across 8 profiles; lacks `laptop` profile, automated touch-target sizing, horizontal overflow, sticky-overlap checks, and `responsive-spec.md`/`device-matrix.json`/`responsive-report.md`. |
| 9 | **Visual Reconstruction Intelligence** | Implemented (Core) / Needs Unification | Verified (SSIM/DPR) | `component_visual_diff.py` & `visual_repair_loop.py` compute windowed SSIM, DPR boxes, and DOM/CSS deltas; lacks perceptual dHash, explicit 10-category root-cause classifier (`Wrong layout`, `Wrong font`, etc.), and `visual-root-cause.md`. |
| 10 | **Accessibility & Performance Intelligence** | Partially Implemented (CI Gate Only) | Verified (External Gate) | `aggregate_final_gate` validates external `axe-core` & LHCI JSONs; lacks reusable `scripts/` analyzer for semantic HTML/ARIA/focus/contrast/labels and CWV (`LCP`/`INP`/`CLS`), bundle, lazy-load, render-blocking & caching reports. |
| 11 | **Architecture & Autonomous QA/Repair** | Partially Implemented | Partially Verified | `visual_repair_loop.py` emits DOM/CSS repair tasks; lacks existing-repo framework/routing/state analyzer (`architecture.md`), blueprint-driven test synthesis, and bounded multi-gate `autonomous_qa.py` orchestrator. |
| 12 | **Cross-Agent, Benchmark & Output Contract** | Partially Implemented | Verified (Packaging & 2 Demos) | 12-host packaging & installer verified offline (`NOT_TESTED` in most live runtimes); lacks live capability/fallback detection (`agent_runtime.py`), unified `deepcloner-output/` contract validator, 10-archetype benchmark suite, and Codex review pack. |

---

## 4. Target Upgrade Direction
1. Preserve every existing script CLI, schema, and passing test cleanly (`111/111` baseline).
2. Centralize evidence & redaction in `scripts/evidence_engine.py` (`deepcloner-evidence-map/v2`), assigning traceable `Evidence ID`s and auditable confidence scores across Phases 2–15.
3. Unify duplicate visual diff logic around `scripts/component_visual_diff.py` while retaining clean wrappers in `cross_device_visual_qa.py` and `visual_diff.py`.
4. Keep `SKILL.md` concise (`<= 80` lines) via progressive on-demand loading of modular `references/*.md` specs.
