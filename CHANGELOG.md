## [Unreleased] — Comprehensive Skill Intelligence Upgrade

### Added
- `docs/architecture/current-state-audit.md` and `benchmark/baselines/v1.6.1-baseline.json`: Audited repository state and pre-upgrade baseline metrics.
- `scripts/evidence_engine.py`: Unified `deepcloner-evidence-map/v2` Evidence ID traceability, auditable confidence rubric (`VERIFIED`/`INFERRED`/`UNKNOWN`/`CONFLICTED`), conflict detection, and shared secret/PII redaction (`evidence-map.json`, `evidence-report.md`, `confidence-report.md`).
- `scripts/discovery_engine.py`: Sitemap + bounded BFS multi-route discovery, dynamic route inference, template/duplicate detection, and route coverage reporting (`routes-map.md`, `route-graph.json`, `page-inventory.json`, `discovery-report.md`).
- `scripts/interaction_engine.py`: Safe UI interaction state-machine modeling (`OBSERVED`/`EXPECTED`/`UNVERIFIED`) and observed-only test case synthesis (`interaction-map.md`, `interaction-states.json`, `user-flows.md`, `interaction-test-cases.json`).
- `scripts/auth_session_engine.py`: External authorized session route analysis, role UI/timeout detection, CAPTCHA/MFA refusal, and `UNKNOWN / NOT_ACCESSIBLE` gating.
- `scripts/network_intel.py`: Secret-safe REST/GraphQL/WebSocket inspection, dependency mapping, and backend strategy options (`network-analysis.md`, `api-inventory.json`, `data-dependency-map.json`).
- `scripts/design_intel.py` & `adapters/design-profiles/registry.json`: Structured `DESIGN.md` & token extractor with strict **Mode A (`faithful`)** vs **Mode B (`design_inspired`)** isolation and conditional `preview.html`/`preview-dark.html`.
- `scripts/a11y_perf_intel.py`: Semantic HTML/ARIA/focus/WCAG contrast and Core Web Vitals/bundle/lazy-load/render-blocking/cache auditing (`accessibility-report.md`, `performance-report.md`).
- `scripts/architecture_intel.py`: Existing codebase framework, routing, state store, and reuse inspector (`architecture.md`, `architecture-blueprint.json`).
- `scripts/autonomous_qa.py`, `scripts/agent_runtime.py`, `adapters/shared-protocol.md`, `scripts/output_contract.py`: Bounded QA repair orchestrator, 12-host capability/fallback protocol, and standardized `deepcloner-output/` contract validator.
- Progressive modular references (`references/evidence-confidence.md`, `references/discovery-interaction-auth.md`, `references/design-intelligence.md`, `references/architecture-autonomous-qa.md`, `references/output-contract.md`) and 10-archetype `benchmark/` suite + Codex review pack.

### Changed
- Extended `scripts/asset_pipeline.py` and `scripts/evidence_completeness.py` for full media (`image`/`svg`/`icon`/`video`/`font`), lazy/responsive/ratio checks, touch targets, sticky elements, and horizontal overflow.
- Extended `scripts/device_profiles.py` (`laptop` profile) and `scripts/adaptive_ui.py` (`device-matrix.json`, `responsive-spec.md`, `responsive-report.md`).
- Upgraded `scripts/component_visual_diff.py` with perceptual dHash similarity and 10-category visual root-cause reporting (`visual-regression.json`, `visual-diff-report.md`, `visual-root-cause.md`).
- Updated `SKILL.md`, `ARCHITECTURE.md`, `scripts/build_distributions.py`, `scripts/validate_packages.py`, and `universal_installer.py` to bundle and validate all upgraded modules and progressive references cleanly while preserving version `1.6.1`.

## [1.6.1] — Codex Plugin Manifest Hotfix — 2026-12-03

### Fixed
- `scripts/build_distributions.py` (`_plugin_manifest`): Updated `.codex-plugin/plugin.json` generation to satisfy OpenAI Codex plugin submission requirements — added `author` (`InvisionCode`), required `interface` metadata (`displayName`, `shortDescription`, `longDescription`, `developerName`, `category`, `capabilities`, `websiteURL`), and removed non-standard root properties (`classification`, `live_discovery`) from `.codex-plugin/plugin.json` while preserving `./skills/` and canonical `skills/deepcloner/SKILL.md`.
- `scripts/validate_packages.py`: Added `validate_codex_plugin_manifest()` enforcing the `interface` object, mandatory fields, types, category allowlist, `author.name`, OpenAI character limits (`displayName <= 30`, `shortDescription <= 30`, `longDescription <= 4000`, `developerName <= 80`, single-line capabilities `<= 120`), valid relative `./skills/` path present in the ZIP, and rejection of unrecognized root properties.
- `tests/test_distribution_pipeline.py`: Added positive ZIP inspection and negative Codex manifest regression tests.

- Codex packaging: add a self-contained square SVG asset for the required composer icon and logo, validate actual ZIP image files, and add negative regression tests. Actual OpenAI upload validation remains required.

## [1.6.0] — Multi-Device Intelligence — 2026-12-01

### Added
- `scripts/device_profiles.py`: independent browser/device profile manager supporting `desktop-chromium`, `desktop-firefox`, `desktop-webkit`, `iphone`, `android-phone`, `ipad-portrait`, `ipad-landscape`, and `android-tablet`, recording viewport, screen dimensions, browser engine, user agent, DPR, touch capability, orientation, locale, theme, and `captureSource` (`emulated` vs `physical`), plus merging manually reviewed physical-device evidence.
- `scripts/adaptive_ui.py`: evaluates independent per-device snapshots (never assuming desktop resizing reproduces mobile), detects `RESPONSIVE_WEB_DESIGN`, `ADAPTIVE_DESIGN`, `DYNAMIC_SERVING`, `MOBILE_URLS`, `DEVICE_SPECIFIC_SPA`, `HYBRID`, or `UNKNOWN`, and emits all 7 JSON artifacts (`device-profiles.json`, `device-feature-matrix.json`, `route-variants.json`, `layout-strategy.json`, `responsive-breakpoints.json`, `interaction-states.json`, `cross-device-quality.json`) with full device/browser/locale/theme/route/interactionState linkage.
- `scripts/cross_device_visual_qa.py`: cross-device visual comparison gated on exact matching of `browserProfile`, `viewport`, `locale`, `theme`, and `interactionState`, supporting `maxDiffRatio`, `maxMeanDiff`, `ignoreRegions` (normalized or pixel boxes), `diff.png` output, and explicit `functionalE2ERequired: true` + `visualPassIsNotFunctionalPass: true` policy fields.
- `scripts/i18n_scaffold.py`: configurable `src/i18n/` + `src/locales/<locale>.json` scaffolder for any configured `sourceLocale`, `defaultLocale`, and `targetLocales` (without hardcoding EN/VI/ZH), including runtime locale switching, persistence, `Intl.PluralRules`, interpolation, `Intl` date/number/currency formatting, RTL `dir` detection, `hreflang` SEO links, locale-aware validation messages, and long-translation expansion checks.
- `scripts/edition_boundaries.py`: clean Free-first capability boundaries across `free`, `pro`, and `team` metadata with no payment systems, subscriptions, cloud storage, or license restrictions.
- `tests/test_multi_device_v160.py`: unit and CLI integration tests for all v1.6.0 modules.

### Release Candidate Hardening (PR #9)
- Updated `SKILL.md` (17-stage execution contract) and `references/full-fidelity-workflow.md` with full-DOM repair CLI documentation (`scripts/visual_repair_loop.py`) and strict fidelity gates (`scripts/strict_fidelity.py`, `scripts/asset_pipeline.py`, `scripts/evidence_completeness.py`).
- Hardened `scripts/component_visual_diff.py` (`aggregate_final_gate`) to enforce actual Lighthouse `performance`, `accessibility`, and `best-practices` scores (`>= 0.9`), reject empty/incomplete `axe-core` reports, validate exact `browserEngine` per device profile, and verify commit provenance.
- Added Python Playwright fallback to `scripts/access_assess.mjs` and runtime dependency diagnostics (`python-pillow`, `python-playwright`, `node`, `node-playwright`) to `universal_installer.py doctor`.
- Added reproducible CI workflows `.github/workflows/benchmark-saucedemo-regen.yml` (25 screens across Chromium, Android, iPad WebKit, iPhone WebKit) and `.github/workflows/benchmark-nordicops.yml` (9 screens across Chromium, Android, iPad WebKit, iPhone WebKit) with `axe-core`, Lighthouse CI, static security gate, and `--require-final-gate`.
- Preserved `examples/01-saucedemo/` (`2/25` passing) as the frozen historical baseline and recorded independent `OpenAI Codex v0.172.0` (`gpt-6.2-astra`) execution evidence in `examples/02-independent-website/CODEX_EXECUTION_SUMMARY.json`.

### Known limitations
- Emulated browser profiles do not replace real physical hardware testing; physical-device captures remain manual and are tracked separately via `captureSource: "physical"`.
- Visual QA checks pixel similarity only and explicitly requires separate functional E2E verification (`visualPassIsNotFunctionalPass: true`).
- Live AI host execution has been verified for `codex` (`OpenAI Codex v0.172.0`) and `antigravity` subagent sessions; `claude`, `gemini`, `cursor`, `copilot`, `grok`, `opencode`, `cline`, `windsurf`, `qoder`, and `amp` remain `NOT_TESTED` in live runtime sessions (verified at packaging/installer level only).
- Benchmark coverage on SauceDemo and NordicOps does not imply universal compatibility across arbitrary authenticated, anti-bot-protected, or complex third-party web applications.

## [1.5.5] — Universal Distribution — 2026-12-01

### Added
- Canonical 11-platform adapter registry (`adapters/registry.json`) explicitly classifying each target as `native_plugin` (Codex, Claude Code), `extension` (Gemini CLI), `agent_skill` (OpenCode, Cursor, GitHub Copilot, Cline, Windsurf, Qoder, Amp), or `experimental_adapter` (Grok Build).
- `scripts/build_distributions.py`: builds clean `dist/` archives (`deepcloner-source.zip`, `deepcloner-universal-installer.zip`, all 11 AI agent archives, and 4 browser extension archives) plus `distribution-manifest.json`.
- `scripts/validate_packages.py`: validates ZIP integrity (`testzip()`), manifest placement, `SKILL.md` YAML frontmatter, version consistency, required `scripts/` and `references/`, unsafe archive paths, forbidden files, secret leakage patterns, and `SHA256SUMS.txt` generation & verification. Reports live agent discovery as `NOT_TESTED` offline.
- Upgraded `universal_installer.py` (v1.5.5): added `uninstall`, `rollback`, `version` / `--version`, `export`, `--interactive` platform selection, installation integrity checks in `doctor`, and user-scope detection.
- Upgraded `browser-extension/build.py`: outputs validated `deepcloner-chrome.zip`, `deepcloner-brave.zip`, `deepcloner-edge.zip`, and `deepcloner-firefox.zip` with browser-specific MV3 manifests.
- Added `.github/workflows/release.yml` (draft GitHub Release on `v*` tags), `.github/PULL_REQUEST_TEMPLATE.md`, `.github/ISSUE_TEMPLATE/{bug_report,feature_request}.yml`, `AGENTS.md`, `ARCHITECTURE.md`, `ROADMAP.md`, and `CONTRIBUTING.md`.
- Added `tests/test_distribution_pipeline.py` and expanded `tests/test_universal_installer.py` and `tests/test_browser_extension.py`.

### Known limitations
- Live agent discovery in external IDE/CLI runtimes is `NOT_TESTED` by offline packaging/validation scripts.
- Browser extension store submissions and real `activeTab` capture on third-party sites remain outside automated offline CI.

## [1.5.4] — Independent Quality Assurance — 2026-12-01

- Added `.github/workflows/security-qa.yml` integrating Gitleaks, Semgrep CE, Trivy, GitHub CodeQL (Python/JS), `pip-audit`, conditional `npm audit`, and PR dependency review with SARIF/JSON reports (no paid API keys required).
- Added `.gitleaks.toml`, `.semgrep.yml`, and secret-gated `.github/workflows/optional-qa.yml` (SonarQube Cloud, Codecov, Chromatic, Lighthouse CI, `axe-core`, BrowserStack).
- Added controlled local HTML/CSS/JS fixtures in `tests/fixtures/` served via Python `http.server` in `tests/test_fixture_server.py` (responsive, adaptive UA, mobile/tablet nav, modal dialogs, synthetic auth form, dynamic content, lazy loading, multilingual `en`/`vi`/`ar`, RTL, light/dark themes).
- Expanded regression tests in `tests/test_qa_regressions.py` covering `universal_installer.py` (CLI, rollback, retained backups, error paths), `scripts/plan.py`, `scripts/visual_diff.py`, `scripts/web_ai_bridge.py`, `scripts/validate_ai_output.py`, `scripts/i18n_catalog.py`, `scripts/check_i18n.py`, `scripts/import_evidence.py`, `scripts/blueprint.py`, `scripts/verify.py`, and `scripts/quality_gate.py`.
- Added `pyproject.toml` coverage configuration (`>=80%` threshold) and `scripts/quality_gate.py` emitting `quality-gate-report.json` with explicit statuses (`PASS`, `FAIL`, `BLOCKED`, `NOT_TESTED`, `NOT_APPLICABLE`).
- Updated `SECURITY.md`, added `docs/quality-assurance.md`, and documented observed local QA status in `docs/reviews/v1.5.4-independent-review.md`.

## [1.5.3] — Stability & Security audit candidate — 2026-12-01

- Hardened evidence verification: reject invalid mode, malformed route records, empty selective scope, non-boolean completion flags, non-PNG evidence and incorrect pixel diffs.
- Safer installer: retain upgrade backups, refuse unrelated skill directories, delegate legacy installer to the universal implementation. Legacy entry point no longer creates Gemini slash-command files automatically.
- Strip query/fragment/userinfo from automated capture URL metadata; cap resource records. Screenshot, paths and visible text still require manual privacy review.
- Harden malformed AI output checks; assign explicit supported task IDs.
- Keep Ubuntu 24.04 pinned; move GitHub Actions to v6, add OS-specific installer and unpacked Chromium extension smoke jobs, require them in the gate.
- Add regression tests, Dependabot for Actions, and audit documentation.
- Candidate only: new GitHub checks, real activeTab capture, Firefox native extension, real devices, live AI host discovery, full website fidelity and security scanners remain unverified. See AUDIT-1.5.3.md.

## CI add-on for v1.5.2 (separate package, not v1.6.0)

- Added GitHub Actions for core tests, extension packaging, and actual browser fixture tests; extension API in popup test is mocked.
- Added fail-closed npm application CI template with six device profiles and example E2E/accessibility checks.
- Included CI templates in Universal Installer payload. No new adaptive-device capture engine, native extension E2E, or production deployment guarantee.

# DeepCloner — Changelog / Lịch sử phiên bản / 更新日志

This changelog describes **what was actually packaged in the versioned artifacts**, and separately identifies limitations and planned features. Dates refer to the artifact series prepared on **2026-11-24**, not to a public Chrome Web Store release. Original older code remains in its own versioned archive.

## [1.5.1] — 2026-11-25 — I18n-first multilingual scaffolding

### Added / Bổ sung / 新增
- Mandatory internationalization contract for all generated web/mobile UI; no hardcoded user-facing language strings.
- Browser Companion records observed `html[lang]`, document direction and `hreflang` declarations (no extra host permissions).
- Blueprint records locale evidence per state and observed locale inventory; default locale remains owner-approved rather than guessed.
- Offline `scripts/i18n_catalog.py` extracts reviewed, bounded UI strings into separate locale catalogs with explicit pending translations. Supports BCP 47-like locale tags and target locale selection.
- `scripts/check_i18n.py` fails on missing/untranslated keys; new i18n tests.
- Web AI prompt templates now require localization-ready outputs; three language guides and references updated.

### Limits / Giới hạn / 限制
- Does NOT automatically translate, infer complete locale coverage, modify existing apps to wire up i18n frameworks or guarantee every user-visible string was captured.
- Missing translations block release checks; manual semantic key alignment is needed across different localized routes.
- Language metadata might not reflect actual rendered language; audit source and obtain user approval.

## [1.5.0] — 2026-11-24 — Evidence → Blueprint + Free Web AI Bridge

### Added / Bổ sung / 新增
- `scripts/blueprint.py`: deterministic, offline extraction from user-reviewed extension capture JSON into `blueprint.json`, route/state inventory, conservative feature candidates, source evidence IDs, uncertainty questions and editable Mermaid route graph. No backend guessing or API access.
- `scripts/web_ai_bridge.py`: generates four manual prompt/task packages (inventory, workflows, domain model, architecture) for ChatGPT/Claude/Gemini **web**, requiring no API key, no login automation and no remote upload.
- `scripts/validate_ai_output.py`: rejects malformed analysis, invented OBSERVED evidence IDs and non-DRAFT output; it does not semantically verify the AI's claims.
- New tests for evidence traceability, privacy-oriented omission, output validation and CLI integration.
- Three-language quickstart documentation updated; `references/blueprints.md` describes the review/approval boundary.
- `CHANGELOG.md` tracks v1.0.0 through v1.5.0.

### Changed / Thay đổi / 更改
- `SKILL.md`, README and docs now include Evidence-to-Blueprint and Web AI Bridge handoff guidance.
- Installer copies `CHANGELOG.md` into installed skill directory.

### Known limitations / Giới hạn / 已知限制
- v1.5.0 **does not autonomously understand full business processes, infer a real backend schema, build an API, implement mobile apps or deploy to GitHub/PaaS**.
- The generated route graph represents **observed snapshots**, not proven navigation transitions. Candidate features are not verified behavior.
- Automated diagram-design rendering is **not integrated**; Mermaid `.mmd` is generated, and diagram-design can be used separately for polished diagrams.
- Web AI assistance requires the user to manually upload a reviewed file, paste a prompt, download the response and validate/import it. Free provider limits vary.
- v1.4.0 browser extension is included unchanged at the code level; end-to-end browser/store testing is still pending.
- Sensitive data may remain in raw evidence, route paths or manually approved labels; review locally before sharing.

## [1.4.0] — 2026-11-24 — Universal Browser Companion
- Packaged Chrome, Brave, Edge and unsigned Firefox WebExtension builds from a common source.
- Manual user-triggered capture of DOM geometry, computed styles, fonts, media metadata, route/state snapshots; optional visible text and screenshot.
- Local evidence bundle export with review confirmation; bounded local storage; offline importer accepts bundle metadata.
- Python and packaging smoke tests. **No automated full-site crawler or browser-level certification**.

## [1.3.0] — 2026-11-24 — Assisted inspection and access strategies
- Added access assessment, manual browser companion and offline JSON/HAR metadata import.
- Added fallback guidance for blocked automation and security restrictions.
- Expanded user guides to Vietnamese, English and Simplified Chinese.
- Does **not** bypass WAF, CAPTCHA, robots policies or restricted endpoints.

## [1.2.0] — 2026-11-24 — Scope modes and interactive login
- Added Foundation, Selective, Full Fidelity and Extend workflow guidance and scope budgets.
- Added manual interactive browser login/session helper and fail-closed evidence verifier prototype.
- Evidence verifier checks manifest and file/status conditions; **not visual correctness itself**.

## [1.1.0] — 2026-11-24 — Portable evidence-first skill
- Project installer and adapters for Codex, Claude Code, Gemini CLI, Cursor, GitHub Copilot and Grok Build.
- Playwright one-page capture helper and Pillow pixel-difference helper, plus workflow and quality-gate guidance.
- Not a fully automated multi-page reconstruction or production-quality verifier.

## [1.0.0] — 2026-11-24 — Initial concept/package
- Initial DeepCloner skill specification for evidence-first website reconstruction; historical archive retained.
- Detailed executable functionality is not independently certified for this early release.

## Planned; NOT released / Kế hoạch; chưa phát hành / 计划中；尚未发布
- Visual QA semantic verification, automatic route/popup discovery, advanced Blueprint reasoning, real domain modeling approval UI, OpenAPI/database generation, agent orchestration, mobile build, GitHub delivery and deployment adapters.

## [1.5.2] — 2026-11-30 — Universal Installer (packaging/tooling release)

### Added / Bổ sung / 新增
- `universal_installer.py`: stdlib-only installer with project/user scope; explicit selection or conservative detection for Codex, Claude Code, Gemini CLI, Cursor, GitHub Copilot, Grok, OpenCode, Cline, Windsurf, Amp and Qoder.
- Commands: `detect`, `install`, `doctor`, `--dry-run`, `--force`; validates paths before modifications, stages copied files, temporarily backs up old installed skill directories and attempts rollback on failures.
- `tests/test_universal_installer.py` and guides in Vietnamese, English and Simplified Chinese.
- Clear distinction between **Agent Skills** and native marketplace plugins; no claim of automatic plugin registration or verified in-app discovery.

### Unchanged / Không đổi / 不变
- **Core DeepCloner skill remains v1.5.1**, including multilingual/i18n, Blueprint, Web AI Bridge and browser companion. This release primarily improves packaging and installation.

### Known limitations / Giới hạn / 已知限制
- Agent detection is heuristic; IDEs may require manual selection. `doctor` verifies file presence but cannot confirm the agent loaded it.
- Marketplace plugin upload still requires platform-specific archive/manifest; this installer does not register native plugins.
- Paths are based on documented common skill directories; vendor-specific versions can differ, especially Grok.
