# DeepCloner Shared Cross-Agent Execution Protocol

All 12 AI coding agent platforms (`codex`, `claude`, `gemini`, `opencode`, `cursor`, `copilot`, `cline`, `windsurf`, `qoder`, `amp`, `grok`, `antigravity`) MUST share one canonical rule set and never maintain divergent verification standards:

1. **Single Source of Truth**: Load `SKILL.md` first, then load progressive modules in `references/*.md` on demand and execute shared scripts under `scripts/`.
2. **Tool & Browser Capability Check**: Run `python scripts/agent_runtime.py` before automated browser steps. If Playwright browser automation is unavailable in the host sandbox, emit `BLOCKED_BROWSER_AUTOMATION`, switch cleanly to the controlled MV3 Browser Companion (`extension/`) + `scripts/import_evidence.py`, and document the limitation honestly.
3. **Evidence Traceability**: Every architectural, visual, design, API, and interaction claim must reference a validated `evidenceId` (`scripts/evidence_engine.py`, status `VERIFIED` | `INFERRED` | `UNKNOWN` | `CONFLICTED`).
4. **Honest Outcome Classification**: Only emit `PASS`, `FAIL`, `BLOCKED`, or `NOT_TESTED` per actual command/test observation. Never present `BLOCKED` or `NOT_TESTED` as `PASS`, and never claim live execution on another AI host unless actually executed and recorded.
5. **Strict Security & Access Hygiene**: Never bypass CAPTCHA, MFA, WAF, or authentication gates; never persist passwords, cookies, bearer tokens, or PII into any output file or screenshot.
6. **Output Contract Conformance**: Write run deliverables into `deepcloner-output/` and validate via `python scripts/output_contract.py --validate`.
