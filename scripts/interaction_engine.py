#!/usr/bin/env python3
"""DeepCloner Interaction Intelligence Engine (Phase 3).

Models UI controls, safe interactive triggers, component/workflow state machines,
observed vs expected vs unverified behavior boundaries, asynchronous UI states
(loading/empty/success/error), and synthesizes executable test cases strictly
from observed evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_engine  # noqa: E402

SCHEMA_INTERACTION_STATES = "deepcloner-interaction-states/v2"
SCHEMA_INTERACTION_TESTS = "deepcloner-interaction-test-cases/v1"

INTERACTION_KINDS = (
    "click",
    "hover",
    "focus",
    "keyboard",
    "scroll",
    "dropdown",
    "modal",
    "tooltip",
    "tabs",
    "accordion",
    "form",
    "pagination",
    "search",
    "navigation",
)

ASYNC_UI_STATES = ("loading", "empty", "success", "error")
BEHAVIOR_CLASSIFICATIONS = ("OBSERVED", "EXPECTED", "UNVERIFIED")

UNSAFE_TRIGGER_RE = re.compile(
    r"(?i)\b(?:delete|remove|destroy|drop|logout|sign\s*out|pay|checkout|purchase|charge|submit-order|publish|transfer)\b"
)


def is_safe_trigger(control: dict[str, Any], *, allow_unsafe: bool = False) -> tuple[bool, str | None]:
    """Filter out destructive actions before automated exploration."""
    if allow_unsafe:
        return True, None
    hay = " ".join([
        str(control.get("label") or ""),
        str(control.get("selector") or ""),
        str(control.get("action") or ""),
    ])
    if UNSAFE_TRIGGER_RE.search(hay):
        return False, "Skipped potentially destructive/side-effect trigger under safe exploration policy"
    return True, None


def infer_control_interaction_kind(control: dict[str, Any]) -> str:
    """Classify a UI control into a canonical interaction category."""
    explicit = str(control.get("kind") or "").lower().strip()
    if explicit in INTERACTION_KINDS:
        return explicit
    role = str(control.get("role") or "").lower()
    tag = str(control.get("tag") or "").lower()
    attrs = control.get("attributes") or {}
    label = str(control.get("label") or "").lower()

    if role in ("tab", "tablist"):
        return "tabs"
    if role == "dialog" or attrs.get("aria-haspopup") == "dialog":
        return "modal"
    if role == "tooltip" or attrs.get("aria-describedby"):
        return "tooltip"
    if "aria-expanded" in attrs and role != "menuitem":
        return "accordion"
    if tag == "select" or attrs.get("aria-haspopup") in ("menu", "listbox", "true"):
        return "dropdown"
    if tag == "form" or tag == "input" or tag == "textarea":
        if "search" in label or attrs.get("type") == "search":
            return "search"
        return "form"
    if "next" in label or "prev" in label or "page" in label:
        return "pagination"
    if tag == "a" and attrs.get("href"):
        return "navigation"
    return "click"


def build_state_machine(
    *,
    component_id: str,
    route: str,
    transitions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Construct a deterministic component/workflow state machine from transitions."""
    states: dict[str, dict[str, Any]] = {}
    cleaned_edges: list[dict[str, Any]] = []
    for t in transitions:
        src = str(t.get("fromState") or "default")
        dst = str(t.get("toState") or "default")
        cls = str(t.get("classification") or "UNVERIFIED")
        if cls not in BEHAVIOR_CLASSIFICATIONS:
            cls = "UNVERIFIED"
        states.setdefault(src, {"id": src, "kind": "initial" if src == "default" else "state"})
        states.setdefault(dst, {"id": dst, "kind": "async" if dst in ASYNC_UI_STATES else "state"})
        cleaned_edges.append({
            "from": src,
            "to": dst,
            "trigger": str(t.get("trigger") or "click"),
            "selector": str(t.get("selector") or ""),
            "classification": cls,
            "evidenceId": t.get("evidenceId") or "",
            "domDelta": t.get("domDelta") or {},
            "note": str(t.get("note") or ""),
        })

    return {
        "componentId": component_id,
        "route": route,
        "initialState": "default",
        "states": list(states.values()),
        "transitions": cleaned_edges,
    }


def analyze_interactions(
    *,
    route: str,
    url: str,
    device_profile: str = "desktop-chromium",
    viewport: dict[str, int] | None = None,
    observed_transitions: list[dict[str, Any]] | None = None,
    discovered_controls: list[dict[str, Any]] | None = None,
    allow_unsafe: bool = False,
) -> dict[str, Any]:
    """Combine observed interaction traces and unexercised controls into state machines and test cases."""
    vp = viewport or {"width": 1440, "height": 900}
    transitions_in = list(observed_transitions or [])
    controls_in = list(discovered_controls or [])

    evidence_records: list[dict[str, Any]] = []
    grouped_transitions: dict[str, list[dict[str, Any]]] = {}
    test_cases: list[dict[str, Any]] = []
    interaction_records: list[dict[str, Any]] = []
    unverified_items: list[dict[str, Any]] = []
    seen_selectors: set[str] = set()

    controls_by_sel = {str(c.get("selector") or ""): c for c in controls_in if c.get("selector")}

    for idx, tr in enumerate(transitions_in):
        selector = str(tr.get("selector") or f"control-{idx}")
        seen_selectors.add(selector)
        ctrl_meta = controls_by_sel.get(selector) or {}
        merged_meta = {**ctrl_meta, **tr}
        kind = str(tr.get("kind") or infer_control_interaction_kind(merged_meta))
        comp_id = str(tr.get("componentId") or f"comp-{hashlib.sha256(selector.encode()).hexdigest()[:8]}")
        is_obs = bool(tr.get("observed", True))
        classification = "OBSERVED" if is_obs else "UNVERIFIED"
        from_state = str(tr.get("fromState") or "default")
        to_state = str(tr.get("toState") or f"{kind}-active")

        safe_input_val = tr.get("inputValue")
        if safe_input_val is not None:
            ctrl_attrs = ctrl_meta.get("attributes") or {}
            is_pwd = bool(
                re.search(
                    r"(?i)(?:password|passwd|secret|token|otp|auth|pin|cvv)",
                    f"{selector} {merged_meta.get('label', '')} {ctrl_attrs} {tr.get('attributes', '')}",
                )
            )
            safe_input_val = "[REDACTED]" if is_pwd else evidence_engine.redact_sensitive_data(safe_input_val)

        safe_dom_delta = evidence_engine.redact_sensitive_data(tr.get("domDelta") or {})
        safe_assertions = evidence_engine.redact_sensitive_data(
            list(tr.get("assertions") or [f"State changes from {from_state} to {to_state}"])
        )
        safe_note = evidence_engine.redact_sensitive_text(str(tr.get("note") or ""))

        ev = evidence_engine.create_evidence_record(
            url=url,
            route=route,
            viewport=vp,
            device_profile=device_profile,
            selector=selector,
            component_ref=comp_id,
            observed_data={
                "kind": kind,
                "fromState": from_state,
                "toState": to_state,
                "domDelta": safe_dom_delta,
                "asyncState": to_state if to_state in ASYNC_UI_STATES else None,
            } if is_obs else {},
            css_properties=tr.get("cssProperties") or {},
            interaction_state=to_state,
            screenshot_ref=str(tr.get("screenshotRef") or ""),
            source="playwright_runtime" if is_obs else "dom_inspector",
            verification_status="VERIFIED" if is_obs else "UNKNOWN",
        )
        evidence_records.append(ev)

        item = {
            "evidenceId": ev["evidenceId"],
            "componentId": comp_id,
            "kind": kind,
            "selector": selector,
            "trigger": str(tr.get("trigger") or kind),
            "fromState": from_state,
            "toState": to_state,
            "classification": classification,
            "domDelta": safe_dom_delta,
            "screenshotRef": str(tr.get("screenshotRef") or ""),
            "note": safe_note,
        }
        grouped_transitions.setdefault(comp_id, []).append(item)
        if classification == "OBSERVED":
            interaction_records.append(item)
        else:
            unverified_items.append(item)

        if classification == "OBSERVED":
            tc_id = "itc-" + hashlib.sha256(f"{route}|{selector}|{from_state}|{to_state}".encode()).hexdigest()[:10]
            test_cases.append({
                "testCaseId": tc_id,
                "evidenceId": ev["evidenceId"],
                "route": route,
                "deviceProfile": device_profile,
                "kind": kind,
                "preconditionState": from_state,
                "action": {
                    "type": tr.get("trigger") or kind,
                    "selector": selector,
                    "inputValue": safe_input_val,
                },
                "expectedState": to_state,
                "assertions": safe_assertions,
                "provenance": "OBSERVED_TRANSITION",
            })

    # Inspect discovered controls that have not yet been observed at runtime
    for ctrl in controls_in:
        selector = str(ctrl.get("selector") or "")
        if not selector or selector in seen_selectors:
            continue
        kind = infer_control_interaction_kind(ctrl)
        safe, block_reason = is_safe_trigger(ctrl, allow_unsafe=allow_unsafe)
        comp_id = str(ctrl.get("componentId") or f"comp-{hashlib.sha256(selector.encode()).hexdigest()[:8]}")
        expected_state = str(ctrl.get("expectedState") or f"{kind}-triggered")
        note = block_reason or "Control observed in DOM; interactive transition not yet executed"

        ev = evidence_engine.create_evidence_record(
            url=url,
            route=route,
            viewport=vp,
            device_profile=device_profile,
            selector=selector,
            component_ref=comp_id,
            observed_data={"kind": kind, "safeToTrigger": safe, "controlPresent": True},
            source="inferred",
            verification_status="INFERRED" if safe else "UNKNOWN",
            inference_explanation=note,
        )
        evidence_records.append(ev)

        item = {
            "evidenceId": ev["evidenceId"],
            "componentId": comp_id,
            "kind": kind,
            "selector": selector,
            "trigger": kind,
            "fromState": "default",
            "toState": expected_state,
            "classification": "EXPECTED" if safe else "UNVERIFIED",
            "domDelta": {},
            "note": note,
        }
        grouped_transitions.setdefault(comp_id, []).append(item)
        unverified_items.append(item)

    state_machines = [
        build_state_machine(component_id=cid, route=route, transitions=trs)
        for cid, trs in grouped_transitions.items()
    ]

    observed_count = sum(1 for r in interaction_records if r["classification"] == "OBSERVED")
    expected_or_unverified = len(unverified_items) + sum(1 for r in interaction_records if r["classification"] != "OBSERVED")
    total_controls = observed_count + expected_or_unverified
    coverage = round(observed_count / total_controls, 4) if total_controls else 0.0

    states_doc = {
        "schema": SCHEMA_INTERACTION_STATES,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "route": route,
        "deviceProfile": device_profile,
        "coverage": {
            "observedTransitions": observed_count,
            "unverifiedOrExpected": expected_or_unverified,
            "interactionCoverage": coverage,
        },
        "stateMachines": state_machines,
        "observedInteractions": interaction_records,
        "unverifiedInteractions": unverified_items,
    }

    test_suite = {
        "schema": SCHEMA_INTERACTION_TESTS,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "route": route,
        "totalTestCases": len(test_cases),
        "testCases": test_cases,
        "note": "Generated strictly from OBSERVED transitions; unverified/unsafe triggers are excluded.",
    }

    return {
        "interactionStates": states_doc,
        "interactionTestCases": test_suite,
        "evidenceRecords": evidence_records,
    }


def write_interaction_artifacts(result: dict[str, Any], out_dir: Path) -> None:
    """Write interaction-map.md, interaction-states.json, user-flows.md, and interaction-test-cases.json."""
    out_dir.mkdir(parents=True, exist_ok=True)
    st = result["interactionStates"]
    tc = result["interactionTestCases"]
    (out_dir / "interaction-states.json").write_text(json.dumps(st, indent=2) + "\n", encoding="utf-8")
    (out_dir / "interaction-test-cases.json").write_text(json.dumps(tc, indent=2) + "\n", encoding="utf-8")

    imap = [
        "# Interaction Map",
        "",
        f"- **Route**: `{st['route']}` (`{st['deviceProfile']}`)",
        f"- **Interaction Coverage**: `{st['coverage']['observedTransitions']} observed / {st['coverage']['unverifiedOrExpected']} expected-or-unverified` (`{st['coverage']['interactionCoverage']:.1%}`)",
        "",
        "| Component | Kind | Selector | From -> To | Classification | Evidence ID |",
        "|---|---|---|---|---|---|",
    ]
    for item in [*st["observedInteractions"], *st["unverifiedInteractions"]]:
        imap.append(
            f"| `{item['componentId']}` | `{item['kind']}` | `{item['selector']}` | `{item['fromState']}` -> `{item['toState']}` | `{item['classification']}` | `{item['evidenceId']}` |"
        )
    (out_dir / "interaction-map.md").write_text("\n".join(imap) + "\n", encoding="utf-8")

    flows = ["# User Flows & Component State Machines", ""]
    for sm in st["stateMachines"]:
        flows.append(f"## Component `{sm['componentId']}` (`{sm['route']}`)")
        flows.append("")
        flows.append("```mermaid")
        flows.append("stateDiagram-v2")
        for tr in sm["transitions"]:
            label = f"{tr['trigger']} [{tr['classification']}]"
            flows.append(f"  {tr['from']} --> {tr['to']}: {label}")
        flows.append("```")
        flows.append("")
    (out_dir / "user-flows.md").write_text("\n".join(flows) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, type=Path, help="Captured transitions/controls JSON")
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--allow-unsafe", action="store_true")
    args = ap.parse_args(argv)

    raw = json.loads(args.input.read_text(encoding="utf-8"))
    res = analyze_interactions(
        route=str(raw.get("route") or "/"),
        url=str(raw.get("url") or "https://example.invalid/"),
        device_profile=str(raw.get("deviceProfile") or "desktop-chromium"),
        viewport=raw.get("viewport"),
        observed_transitions=raw.get("observedTransitions") or [],
        discovered_controls=raw.get("discoveredControls") or [],
        allow_unsafe=args.allow_unsafe,
    )
    write_interaction_artifacts(res, args.out_dir)
    print(json.dumps(res["interactionStates"]["coverage"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
