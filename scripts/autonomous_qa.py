#!/usr/bin/env python3
"""DeepCloner Autonomous QA & Bounded Repair Orchestrator (Phase 12).

Coordinates the closed-loop workflow:
DISCOVER -> ANALYZE -> PLAN -> IMPLEMENT -> TEST -> COMPARE -> DIAGNOSE -> REPAIR -> VERIFY

Generates blueprint-driven test plans, aggregates multi-layer QA checks
(unit, integration, E2E, responsive, visual, accessibility, performance),
enforces strict repair iteration/file/scope budgets, checks regressions,
and escalates honestly when blocked or out of budget.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import component_visual_diff  # noqa: E402
import visual_repair_loop  # noqa: E402

SCHEMA_QA_SESSION = "deepcloner-autonomous-qa/v1"
QA_PHASES = (
    "DISCOVER",
    "ANALYZE",
    "PLAN",
    "IMPLEMENT",
    "TEST",
    "COMPARE",
    "DIAGNOSE",
    "REPAIR",
    "VERIFY",
)
VALID_STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT_TESTED")
SENSITIVE_PATH_RE = re.compile(r"(?i)(?:^|/)(?:\.env|\.git|auth|billing|payment|migrations|security|secrets)(?:/|$|\.)")


def synthesize_test_plan(
    *,
    route_patterns: list[dict[str, Any]] | None = None,
    interaction_cases: list[dict[str, Any]] | None = None,
    device_profiles: list[str] | None = None,
) -> dict[str, Any]:
    """Generate unit/integration/E2E/responsive/a11y/perf test plan from observed artifacts."""
    routes = route_patterns or [{"pattern": "/", "templates": ["landing"], "evidenceIds": []}]
    icases = interaction_cases or []
    devices = device_profiles or ["desktop-chromium", "iphone", "ipad-portrait"]

    md_lines = [
        "# Autonomous QA Test Plan",
        "",
        "Generated from discovered route patterns and verified interaction observations.",
        "",
        "## 1. Route & Template Coverage Targets",
    ]
    for r in routes:
        md_lines.append(f"- Route `{r.get('pattern')}` (templates `{', '.join(r.get('templates') or ['unknown'])}`, evidence `{', '.join(r.get('evidenceIds') or [])}`)")

    md_lines.extend(["", "## 2. Interaction E2E Test Cases", f"- Total synthesized cases: {len(icases)}"])
    for tc in icases:
        md_lines.append(f"- `{tc['testCaseId']}` (`{tc['route']}` / `{tc['kind']}`): `{tc['preconditionState']}` -> `{tc['expectedState']}` (evidence `{tc['evidenceId']}`)")

    md_lines.extend([
        "",
        "## 3. Multi-Device & Gate Verification Matrix",
        f"- Target profiles: `{', '.join(devices)}`",
        "- Mandatory layers: `unit`, `integration`, `e2e`, `responsive`, `visual`, `accessibility`, `performance`",
        "",
    ])

    return {
        "schema": "deepcloner-test-plan/v1",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "routesCount": len(routes),
        "interactionCasesCount": len(icases),
        "devices": devices,
        "testPlanMd": "\n".join(md_lines),
        "interactionTestsJson": {
            "schema": "deepcloner-interaction-tests/v1",
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "testCases": icases,
        },
    }


def validate_repair_scope(
    *,
    files_to_edit: list[str],
    allowed_prefixes: list[str] | None = None,
    max_files: int = 5,
) -> tuple[bool, list[str]]:
    """Refuse repairs touching sensitive auth/billing/secret/git paths or exceeding file budget."""
    violations: list[str] = []
    if len(files_to_edit) > max_files:
        violations.append(f"Repair touches {len(files_to_edit)} files, exceeding budget maxFiles={max_files}")
    for raw in files_to_edit:
        norm = raw.replace("\\", "/")
        while norm.startswith("./"):
            norm = norm[2:]
        if SENSITIVE_PATH_RE.search(norm) or ".." in norm.split("/"):
            violations.append(f"Refusing modification to sensitive/unsafe path: {raw}")
            continue
        if allowed_prefixes and not any(norm.startswith(p.replace("\\", "/").removeprefix("./")) for p in allowed_prefixes):
            violations.append(f"Out-of-scope file edit refused: {raw}")
    return (len(violations) == 0), violations


def evaluate_layer_statuses(layer_results: dict[str, str]) -> dict[str, Any]:
    """Normalize QA layer statuses cleanly without ever equating BLOCKED/NOT_TESTED with PASS."""
    layers = ("unit", "integration", "e2e", "responsive", "visual", "accessibility", "performance")
    normalized: dict[str, str] = {}
    for layer in layers:
        val = str(layer_results.get(layer) or "NOT_TESTED")
        normalized[layer] = val if val in VALID_STATUSES else "FAIL"

    vals = set(normalized.values())
    if "FAIL" in vals:
        overall = "FAIL"
    elif "BLOCKED" in vals:
        overall = "BLOCKED"
    elif vals == {"PASS"}:
        overall = "PASS"
    else:
        overall = "NOT_TESTED" if "NOT_TESTED" in vals and "PASS" not in vals else "PARTIAL"

    return {
        "overallStatus": overall,
        "layers": normalized,
        "blockingLayers": [k for k, v in normalized.items() if v != "PASS"],
    }


def run_bounded_repair_cycle(
    *,
    screen_results: list[dict[str, Any]],
    layer_results: dict[str, str],
    proposed_edits: list[dict[str, Any]] | None = None,
    iteration: int = 1,
    max_iterations: int = 3,
    max_files_per_repair: int = 5,
    allowed_prefixes: list[str] | None = None,
    orig_records: list[dict[str, Any]] | None = None,
    recon_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute one bounded QA & diagnosis step tracking regressions, root causes, and budget limits."""
    summary = evaluate_layer_statuses(layer_results)
    orig_map = {(r.get("device") or r.get("profile"), r.get("interactionState") or r.get("state")): r for r in (orig_records or [])}
    recon_map = {(r.get("device") or r.get("profile"), r.get("interactionState") or r.get("state")): r for r in (recon_records or [])}

    root_causes: list[dict[str, Any]] = []
    for scr in screen_results:
        if scr.get("status") != "PASS":
            k = (scr.get("profile"), scr.get("state"))
            root_causes.extend(
                component_visual_diff.classify_visual_root_causes(
                    scr,
                    orig_record=orig_map.get(k),
                    recon_record=recon_map.get(k),
                )
            )

    files = [str(e.get("file") or "") for e in (proposed_edits or []) if e.get("file")]
    scope_ok, scope_errors = validate_repair_scope(
        files_to_edit=files,
        allowed_prefixes=allowed_prefixes,
        max_files=max_files_per_repair,
    )

    budget_exhausted = iteration > max_iterations
    action = "DONE"
    escalation: str | None = None
    if summary["overallStatus"] == "PASS" and not root_causes:
        action = "VERIFIED_COMPLETE"
    elif budget_exhausted:
        action = "ESCALATE_BUDGET_EXHAUSTED"
        escalation = f"Iteration {iteration} exceeded max_iterations={max_iterations}; unresolved layers: {', '.join(summary['blockingLayers'])}."
    elif not scope_ok:
        action = "ESCALATE_SCOPE_VIOLATION"
        escalation = "; ".join(scope_errors)
    elif summary["overallStatus"] in ("BLOCKED", "NOT_TESTED"):
        action = "ESCALATE_BLOCKED_OR_INCOMPLETE"
        escalation = f"Cannot auto-repair blocked/untested layers: {', '.join(summary['blockingLayers'])}."
    else:
        action = "REPAIR_AND_REVERIFY"

    return {
        "schema": SCHEMA_QA_SESSION,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "phases": list(QA_PHASES),
        "iteration": iteration,
        "budget": {"maxIterations": max_iterations, "maxFilesPerRepair": max_files_per_repair, "exhausted": budget_exhausted},
        "qualitySummary": summary,
        "rootCauseCount": len(root_causes),
        "rootCauses": root_causes,
        "proposedFiles": files,
        "scopeCheckPassed": scope_ok,
        "scopeErrors": scope_errors,
        "nextAction": action,
        "escalationReason": escalation,
        "repairSuccessRate": 1.0 if action == "VERIFIED_COMPLETE" else 0.0,
    }


def write_qa_artifacts(session: dict[str, Any], test_plan: dict[str, Any], out_dir: Path) -> None:
    tests_dir = out_dir / "tests"
    qa_dir = out_dir / "qa"
    tests_dir.mkdir(parents=True, exist_ok=True)
    qa_dir.mkdir(parents=True, exist_ok=True)

    (tests_dir / "test-plan.md").write_text(test_plan["testPlanMd"], encoding="utf-8")
    (tests_dir / "interaction-tests.json").write_text(json.dumps(test_plan["interactionTestsJson"], indent=2) + "\n", encoding="utf-8")

    layers = session["qualitySummary"]["layers"]
    e2e_md = [
        "# End-to-End & Test Layer Execution Report",
        "",
        f"- **E2E Status**: `{layers['e2e']}`",
        f"- **Unit Tests**: `{layers['unit']}` | **Integration**: `{layers['integration']}`",
        f"- **Interaction Cases Synthesized**: {test_plan['interactionCasesCount']}",
        "",
    ]
    (tests_dir / "e2e-report.md").write_text("\n".join(e2e_md), encoding="utf-8")

    fq = [
        "# Final Autonomous QA Quality Report",
        "",
        f"- **Overall Status**: `{session['qualitySummary']['overallStatus']}`",
        f"- **Iteration**: {session['iteration']} / {session['budget']['maxIterations']}",
        f"- **Next Action**: `{session['nextAction']}`",
        "",
        "| QA Layer | Status |",
        "|---|---|",
        *[f"| `{k}` | `{v}` |" for k, v in layers.items()],
        "",
    ]
    if session.get("escalationReason"):
        fq.append(f"> **Escalation**: {session['escalationReason']}\n")
    (qa_dir / "final-quality-report.md").write_text("\n".join(fq), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--layers", required=True, type=Path, help="JSON file with layer statuses and screen results")
    ap.add_argument("--out-dir", required=True, type=Path)
    args = ap.parse_args(argv)
    raw = json.loads(args.layers.read_text(encoding="utf-8"))
    tp = synthesize_test_plan(route_patterns=raw.get("routePatterns"), interaction_cases=raw.get("interactionCases"))
    sess = run_bounded_repair_cycle(
        screen_results=raw.get("screenResults") or [],
        layer_results=raw.get("layers") or {},
        iteration=int(raw.get("iteration") or 1),
    )
    write_qa_artifacts(sess, tp, args.out_dir)
    print(json.dumps({"overallStatus": sess["qualitySummary"]["overallStatus"], "nextAction": sess["nextAction"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
