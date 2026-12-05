# Evidence & Confidence Engine Contract (Phase 1)

Load during Stages 1–17 (`scripts/evidence_engine.py`).

## Unified Record Schema (`deepcloner-evidence-map/v2`)
Every discovery, interaction, auth, API, design, asset, responsive, visual, and A11y/Perf conclusion MUST link to one or more `evidenceId`s (`ev-<12-hex>`):
- Coordinates: `url` (sanitized), `route`, `viewport`, `deviceProfile`, `selector`, `componentRef`, `interactionState`
- Evidence: `observedData`, `cssProperties`, `screenshotRef`, `artifactRef`, `timestamp`, `source`, `corroboratingSources`
- Trust fields: `verificationStatus` (`VERIFIED` | `INFERRED` | `UNKNOWN` | `CONFLICTED`), `confidenceScore`, `confidenceBreakdown`, `inferenceExplanation` (required when `INFERRED`), `conflicts`

## Auditable Confidence Rubric
`confidenceScore` is computed deterministically (never guessed percentages):
- Direct observation present (non-inferred source): `+0.40`
- Corroborated by `>= 2` distinct sources: `+0.25`
- Exact viewport + deviceProfile + interactionState match: `+0.20`
- Screenshot/artifact ref + valid ISO timestamp: `+0.15`
- Partial/truncated DOM penalty: `-0.15`
- Conflicting source penalty: `-0.35` (forces `CONFLICTED`)
- `INFERRED` cap: maximum `0.65` with mandatory explanation; zero observation -> `0.00` (`UNKNOWN`).

## Output & CLI
- `python scripts/evidence_engine.py --input <records.json> --out-dir deepcloner-output/design-system`
- Generates and validates `evidence-map.json`, `evidence-report.md`, and `confidence-report.md`.
- Secret hygiene: `redact_url` / `redact_sensitive_data` strip tokens, cookies, passwords, auth headers, and emails automatically.
