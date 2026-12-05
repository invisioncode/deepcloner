# Architecture, Visual Root Cause, A11y/Perf & Autonomous QA (Phases 9–13)

## 1. Visual Root-Cause Analysis (`scripts/component_visual_diff.py`)
- Combines pixel mismatch, windowed SSIM, perceptual difference hash (`perceptualSimilarity`), DPR-scaled component boxes, computed style deltas, and asset comparison.
- Maps failures into 10 deterministic root-cause categories: `Wrong layout`, `Wrong dimensions`, `Wrong spacing`, `Wrong font`, `Wrong color`, `Wrong asset`, `Wrong crop`, `Missing component`, `Incorrect responsive behavior`, `Incorrect state`.
- Emits `visual-regression.json`, `visual-diff-report.md`, and `visual-root-cause.md`.

## 2. Accessibility & Performance (`scripts/a11y_perf_intel.py`)
- Checks semantic landmarks, heading order, ARIA roles, keyboard focusability, WCAG color contrast (`AA`/`AAA`), form labels, accessible button/link names, plus CWV (`LCP`, `INP`, `CLS`), oversized images, lazy loading, JS/CSS weight, render-blocking scripts, and cache headers.
- Emits `accessibility-report.md` and `performance-report.md` without degrading strict visual parity.

## 3. Architecture Intelligence (`scripts/architecture_intel.py`)
- Detects existing framework/version, routing, state store, design system, reusable components, and test suites before modifying code.
- Emits `architecture.md` and `architecture-blueprint.json` recommending minimal targeted edits.

## 4. Autonomous QA & Bounded Repair (`scripts/autonomous_qa.py`, `scripts/visual_repair_loop.py`)
- Loop: `DISCOVER -> ANALYZE -> PLAN -> IMPLEMENT -> TEST -> COMPARE -> DIAGNOSE -> REPAIR -> VERIFY`.
- Enforces `maxIterations`, `maxFilesPerRepair`, sensitive-path protection (blocks `.env`, `.git`, `auth`, `billing`, `security` tampering), and strict `PASS`/`FAIL`/`BLOCKED`/`NOT_TESTED` status separation.

## 5. Cross-Agent Protocol (`scripts/agent_runtime.py`, `adapters/shared-protocol.md`)
- Detects Node/Python/Playwright capabilities across all 12 hosts; triggers Browser Companion fallback when headless browsers are unavailable.
