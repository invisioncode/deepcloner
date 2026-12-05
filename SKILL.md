---
name: deepcloner
argument-hint: "<website URL> [--mode=foundation|selective|full|extend] [--fidelity=strict|extended] [--design-mode=faithful|design_inspired] [--auth=interactive|resume|public]"
user-invocable: true
description: Reusable, platform-independent AI Agent Skill for website inspection, Evidence-ID traceability, multi-route discovery, interaction/auth/network/design/asset/architecture intelligence, multi-device visual QA, bounded repair, and verification.
---

# DeepCloner — Website Reconstruction Intelligence Skill

**Invocation:** `/deepcloner <TARGET_URL>` (Antigravity, Claude Code, Gemini CLI, Cursor, Copilot, OpenCode, Cline, Windsurf, Qoder, Amp, Grok) or `$deepcloner <TARGET_URL>` (Codex).
**Core Rule:** Website-agnostic and local-first (no paid LLM API keys required). Always load [adapters/shared-protocol.md](adapters/shared-protocol.md). Never fabricate unobserved UI/data/assets, never bypass CAPTCHA/MFA/WAF/auth, and never report `BLOCKED` or `NOT_TESTED` as `PASS`.

## Progressive Reference Index (Load On Demand)
- **Evidence & Confidence Engine:** [references/evidence-confidence.md](references/evidence-confidence.md) (`scripts/evidence_engine.py`)
- **Discovery, Interaction, Auth & Network:** [references/discovery-interaction-auth.md](references/discovery-interaction-auth.md) (`discovery_engine.py`, `interaction_engine.py`, `auth_session_engine.py`, `network_intel.py`)
- **Design, Asset & Multi-Device Intelligence:** [references/design-intelligence.md](references/design-intelligence.md) (`design_intel.py`, `asset_pipeline.py`, `device_profiles.py`, `adaptive_ui.py`)
- **Visual Root Cause, A11y/Perf, Arch & QA:** [references/architecture-autonomous-qa.md](references/architecture-autonomous-qa.md) (`component_visual_diff.py`, `a11y_perf_intel.py`, `architecture_intel.py`, `autonomous_qa.py`, `agent_runtime.py`)
- **Output Contract & Legacy Workflows:** [references/output-contract.md](references/output-contract.md) (`output_contract.py`), [full-fidelity-workflow.md](references/full-fidelity-workflow.md), [blueprints.md](references/blueprints.md), [modes.md](references/modes.md), [quality-gates.md](references/quality-gates.md)

## Execution Contract (17 Stages)

| Stage | Objective | Primary Module / Tool | Key Artifacts & Gate |
|---|---|---|---|
| **1. Scope & Capabilities** | Check access bounds & host runtime tools | `access_assess.mjs`, `agent_runtime.py`, `plan.py` | `access-report.json`, `plan.json` (fallback if browser unavailable) |
| **2. Multi-Route Discovery** | Sitemap + budgeted BFS internal crawl | `scripts/discovery_engine.py`, `capture.mjs` | `routes-map.md`, `route-graph.json`, `page-inventory.json` |
| **3. Auth & Role Boundaries** | Optional guest vs authorized session diff | `browser_session.mjs`, `auth_session_engine.py` | `auth-analysis.json` (never persist secrets; `UNKNOWN` if blocked) |
| **4. Multi-Device Capture** | Exact engine per profile (`desktop`/`laptop`/`tablet`/`mobile`) | `device_profiles.py`, `adaptive_ui.py` | `device-matrix.json`, `responsive-spec.md`, `responsive-report.md` |
| **5. DOM, Style & Evidence** | Collect DOM, styles, overflows, touch targets | `evidence_completeness.py`, `evidence_engine.py` | `evidence-map.json` (`VERIFIED`/`INFERRED`/`UNKNOWN`/`CONFLICTED`) |
| **6. Interaction State Machines** | Safe UI control exploration & test synthesis | `scripts/interaction_engine.py` | `interaction-map.md`, `interaction-states.json`, `interaction-test-cases.json` |
| **7. Network & API Mapping** | Sanitized REST/GraphQL/WS schemas & strategy | `scripts/network_intel.py` | `network-analysis.md`, `api-inventory.json`, `data-dependency-map.json` |
| **8. Design Intelligence** | Mode A (`faithful`) vs Mode B (`design_inspired`) | `scripts/design_intel.py` | `DESIGN.md`, `design-tokens.json`, conditional `preview*.html` |
| **9. Asset & Media Audit** | Classify image/SVG/icon/video/font + rights | `scripts/asset_pipeline.py` | `asset-inventory.json`, `ASSET_MANIFEST.json`, `asset-usage-report.md` |
| **10. Completeness Gate** | Fail-closed evidence validation | `evidence_completeness.evaluate_completeness()` | `status == "PASS"` before implementation |
| **11. Blueprint & Architecture** | Inspect target repo stack & reuse boundaries | `blueprint.py`, `architecture_intel.py` | `blueprint.json`, `architecture.md`, `architecture-blueprint.json` |
| **12. Controlled Reconstruction** | Minimal-diff build with `src/i18n/` + `src/locales/` | Host AI agent, `i18n_scaffold.py`, `strict_fidelity.py` | Zero hardcoded UI strings or unobserved controls in `strict` mode |
| **13. Visual Diff & Root Cause** | Windowed SSIM + dHash + 10-class diagnosis | `scripts/component_visual_diff.py` | `visual-diff-report.md`, `visual-regression.json`, `visual-root-cause.md` |
| **14. Bounded Autonomous QA** | Diagnose, scoped patch & re-verify within budget | `autonomous_qa.py`, `visual_repair_loop.py` | `REPAIR_HISTORY.json`, `test-plan.md`, `e2e-report.md` |
| **15. A11y & Performance** | WCAG semantics/contrast & CWV without parity loss | `scripts/a11y_perf_intel.py` | `accessibility-report.md`, `performance-report.md` |
| **16. Quality & Output Contract** | Verify `deepcloner-output/` & fail-closed gates | `output_contract.py`, `quality_gate.py`, `verify.py` | `manifest.json`, `final-quality-report.md` (`PASS`/`FAIL`/`BLOCKED`/`NOT_TESTED`) |
| **17. Documentation & Delivery** | Benchmarks, changelog & honest host limits | `benchmark/run_benchmarks.py` | Explicit un-collapsed scorecard & PR/review evidence |

## Distribution & Ecosystem
- **Guides:** [English](docs/guide-en.md) | [Tiếng Việt](docs/guide-vi.md) | [简体中文](docs/guide-zh.md)
- **Packaging & Install:** `python scripts/build_distributions.py` (18 archives across 12 AI agents & 4 MV3 extensions) and `python universal_installer.py`.
