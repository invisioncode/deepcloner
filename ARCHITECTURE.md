# DeepCloner Architecture

## Overview

DeepCloner is an offline-first, website-agnostic **AI Website Reconstruction Intelligence** system separating **Evidence & Confidence Traceability**, **Multi-Signal Website Inspection**, **Design & Architecture Intelligence**, **Visual/A11y/Perf Verification**, **Bounded Autonomous Repair**, and **Multi-Agent Distribution**.

## Core Subsystems

- **`SKILL.md` & `references/`**: Concise core skill entrypoint indexing progressive on-demand references (`evidence-confidence.md`, `discovery-interaction-auth.md`, `design-intelligence.md`, `architecture-autonomous-qa.md`, `output-contract.md`, `full-fidelity-workflow.md`, `modes.md`, `blueprints.md`, `quality-gates.md`, `verification.md`).
- **Evidence & Privacy Foundation (`scripts/evidence_engine.py`)**: Versioned `deepcloner-evidence-map/v2` records with deterministic `Evidence ID`s (`ev-*`), auditable additive confidence rubric, `VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTED` tracking, and URL/secret/PII sanitization.
- **Discovery, Interaction, Auth & Network (`scripts/`)**:
  - `discovery_engine.py`, `capture.mjs`: Sitemap + budgeted BFS internal link discovery, dynamic route parametrization, template fingerprinting, and route coverage tracking.
  - `interaction_engine.py`: Safe UI control discovery, state-machine generation (`OBSERVED` / `EXPECTED` / `UNVERIFIED`), and observed-only E2E test synthesis.
  - `browser_session.mjs`, `access_assess.mjs`, `auth_session_engine.py`: External authorized browser profile handling, guest-vs-auth route diffing, and strict CAPTCHA/MFA refusal.
  - `network_intel.py`: Privacy-safe REST/GraphQL/WebSocket shape extraction and backend integration strategy selection.
- **Design, Asset, Multi-Device & Architecture (`scripts/`)**:
  - `design_intel.py` & `adapters/design-profiles/registry.json`: Token/typography/color/component extraction with hard isolation between **Mode A (`faithful`)** and **Mode B (`design_inspired`)** (MIT-attributed profiles learned from `VoltAgent/awesome-design-md`).
  - `asset_pipeline.py`: Media classification (`image`/`svg`/`icon`/`video`/`font`), lazy/responsive/ratio/duplicate checks, and strict asset-rights gating.
  - `device_profiles.py`, `adaptive_ui.py`, `i18n_scaffold.py`: Independent Chromium/Firefox/WebKit device profiles (`desktop`, `laptop`, `tablet`, `mobile`), overflow/touch-target/sticky audits, adaptation strategy classification, and configurable i18n scaffolding.
  - `architecture_intel.py`, `blueprint.py`: Target codebase framework/routing/state detection promoting minimal targeted reuse.
- **Verification, QA, Output Contract & Benchmarks**:
  - `component_visual_diff.py`, `cross_device_visual_qa.py`, `visual_diff.py`, `visual_repair_loop.py`, `autonomous_qa.py`, `a11y_perf_intel.py`: DPR-aware visual diff, dHash similarity, 10-category root-cause classifier, WCAG/CWV checks, and bounded repair orchestration.
  - `output_contract.py`, `quality_gate.py`, `verify.py`: Non-empty `deepcloner-output/` manifest validation and fail-closed `PASS`/`FAIL`/`BLOCKED`/`NOT_TESTED` gates.
  - `benchmark/`: 10-archetype benchmark fixtures and un-collapsed 14-metric scorecard.
- **Cross-Agent Runtime & Distribution**:
  - `adapters/registry.json`, `adapters/shared-protocol.md`, `scripts/agent_runtime.py`: Canonical registry and runtime capability/fallback detection across **12 AI coding hosts**.
  - `universal_installer.py`, `scripts/build_distributions.py`, `scripts/validate_packages.py`, `browser-extension/build.py`: Offline installer, SBOM/checksum/manifest builders, and 18 validated ZIP distributions.
