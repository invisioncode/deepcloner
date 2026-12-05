#!/usr/bin/env python3
"""DeepCloner Unified Evidence & Confidence Engine (Phase 1).

Provides versioned `deepcloner-evidence-map/v2` records with deterministic
Evidence IDs, auditable rubric-based confidence scoring, conflict detection,
secret/PII sanitization, schema validation, and Markdown reporting.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SCHEMA_VERSION = "deepcloner-evidence-map/v2"
VERIFICATION_STATUSES = ("VERIFIED", "INFERRED", "UNKNOWN", "CONFLICTED")
EVIDENCE_SOURCES = (
    "dom_inspector",
    "playwright_runtime",
    "network_observer",
    "visual_diff",
    "manual_bundle",
    "static_analysis",
    "inferred",
)

RUBRIC_WEIGHTS = {
    "directObservation": 0.40,
    "multiSignalCorroboration": 0.25,
    "contextMatch": 0.20,
    "provenanceValid": 0.15,
    "partialCapturePenalty": -0.15,
    "conflictPenalty": -0.35,
}
INFERRED_CONFIDENCE_CAP = 0.65

SENSITIVE_PARAM_RE = re.compile(
    r"(?i)^(?:token|access_token|refresh_token|id_token|auth|authorization|secret|client_secret|private_key|api[_-]?key|apikey|x[-_]api[-_]key|password|passwd|session|sessionid|sid|cookie|csrf[_-]?token|jwt|sig|signature|ticket|code)$"
)
SENSITIVE_TEXT_PATTERNS = (
    re.compile(r"(?i)\bbearer\s+[a-z0-9\-._~+/]+=*"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\b"),
    re.compile(r"(?i)\b(?:ghp|gho|github_pat|sk_live|sk_test|pk_live|AIza)[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"(?i)(?:cookie|set-cookie|authorization)\s*[:=]\s*[^\s,;]{4,}"),
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
)


def redact_url(raw_url: str) -> str:
    """Strip URL userinfo and mask sensitive query params/values while preserving route structure."""
    if not raw_url:
        return ""
    try:
        parsed = urlsplit(str(raw_url).strip())
    except ValueError:
        return ""
    if not parsed.scheme or not parsed.hostname:
        return str(raw_url).split("#", 1)[0].split("?", 1)[0]
    netloc = parsed.hostname.lower()
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"
    safe_path = redact_sensitive_text(parsed.path or "/")
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    safe_pairs = [
        (k, "[REDACTED]" if SENSITIVE_PARAM_RE.match(k) else redact_sensitive_text(v))
        for k, v in query_pairs
    ]
    safe_query = urlencode(safe_pairs)
    return urlunsplit((parsed.scheme.lower(), netloc, safe_path, safe_query, ""))


def redact_sensitive_text(text: str) -> str:
    """Mask bearer tokens, JWTs, API keys, cookie assignments, and email addresses."""
    cleaned = str(text or "")
    for pat in SENSITIVE_TEXT_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    return cleaned


def redact_sensitive_data(obj: Any, _depth: int = 0) -> Any:
    """Recursively redact sensitive keys/values inside arbitrary JSON-serializable payloads."""
    if _depth > 20:
        return "[MAX_DEPTH]"
    if isinstance(obj, dict):
        sanitized: dict[str, Any] = {}
        for k, v in obj.items():
            key_str = redact_sensitive_text(str(k))
            if SENSITIVE_PARAM_RE.match(str(k)) or str(k).lower() in {
                "cookie", "cookies", "set-cookie", "authorization", "x-api-key", "passwd", "secretkey"
            }:
                sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = redact_sensitive_data(v, _depth + 1)
        return sanitized
    if isinstance(obj, list):
        return [redact_sensitive_data(item, _depth + 1) for item in obj]
    if isinstance(obj, str):
        if obj.startswith(("http://", "https://")):
            return redact_sensitive_text(redact_url(obj))
        return redact_sensitive_text(obj)
    return obj


SENSITIVE_KEY_NAMES = {
    "cookie", "cookies", "set-cookie", "authorization", "x-api-key", "passwd", "secretkey",
    "password", "secret", "token", "access_token", "refresh_token", "id_token", "api_key", "apikey",
}


def contains_sensitive_leak(obj: Any) -> bool:
    """Return True if unredacted secrets, tokens, emails, or plaintext sensitive dict fields appear."""
    text = json.dumps(obj, ensure_ascii=False)
    for pat in SENSITIVE_TEXT_PATTERNS:
        if pat.search(text):
            return True

    def _walk(node: Any) -> bool:
        if isinstance(node, dict):
            for k, v in node.items():
                ks = str(k).lower()
                if (ks in SENSITIVE_KEY_NAMES or SENSITIVE_PARAM_RE.match(ks)) and isinstance(v, str) and v.strip() and v not in ("[REDACTED]", "[REDACTED_FIELD]"):
                    return True
                if _walk(v):
                    return True
        elif isinstance(node, list):
            return any(_walk(item) for item in node)
        return False

    return _walk(obj)


def stable_evidence_id(
    *,
    url: str,
    route: str,
    device_profile: str,
    interaction_state: str,
    selector: str,
    source: str,
) -> str:
    """Compute deterministic Evidence ID from canonical observation coordinates."""
    payload = "|".join([
        redact_url(url),
        str(route or "/"),
        str(device_profile or "unknown"),
        str(interaction_state or "default"),
        str(selector or ""),
        str(source or "inferred"),
    ])
    return "ev-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def _valid_iso_timestamp(ts: Any) -> bool:
    if not isinstance(ts, str) or not ts.strip():
        return False
    try:
        datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def _valid_viewport(vp: Any) -> bool:
    return (
        isinstance(vp, dict)
        and isinstance(vp.get("width"), (int, float))
        and isinstance(vp.get("height"), (int, float))
        and vp["width"] > 0
        and vp["height"] > 0
    )


def compute_confidence(
    *,
    observed_data: Any,
    css_properties: Any,
    source: str,
    corroborating_sources: list[str] | None = None,
    viewport: dict[str, Any] | None = None,
    device_profile: str = "",
    interaction_state: str = "",
    screenshot_ref: str = "",
    artifact_ref: str = "",
    timestamp: str = "",
    truncated: bool = False,
    conflicts: list[dict[str, Any]] | None = None,
    requested_status: str | None = None,
) -> tuple[float, dict[str, Any], str]:
    """Compute an auditable confidence score, breakdown, and normalized verification status."""
    has_obs = bool(observed_data) or bool(css_properties)
    distinct_sources = {s for s in ([source, *(corroborating_sources or [])]) if s and s != "inferred"}
    is_inferred = (source == "inferred") or (requested_status == "INFERRED")
    conflict_list = list(conflicts or [])

    if not has_obs and not screenshot_ref and not artifact_ref:
        breakdown = {
            "directObservation": 0.0,
            "multiSignalCorroboration": 0.0,
            "contextMatch": 0.0,
            "provenanceValid": 0.0,
            "partialCapturePenalty": 0.0,
            "conflictPenalty": 0.0,
            "cappedByInference": False,
            "rawScore": 0.0,
            "finalScore": 0.0,
        }
        return 0.0, breakdown, "UNKNOWN"

    direct = RUBRIC_WEIGHTS["directObservation"] if (has_obs and source != "inferred") else 0.0
    corrob = RUBRIC_WEIGHTS["multiSignalCorroboration"] if len(distinct_sources) >= 2 else 0.0
    ctx = (
        RUBRIC_WEIGHTS["contextMatch"]
        if (_valid_viewport(viewport) and str(device_profile).strip().lower() not in ("", "unknown") and str(interaction_state).strip() != "")
        else 0.0
    )
    prov = (
        RUBRIC_WEIGHTS["provenanceValid"]
        if ((bool(screenshot_ref) or bool(artifact_ref)) and _valid_iso_timestamp(timestamp))
        else 0.0
    )
    partial_pen = RUBRIC_WEIGHTS["partialCapturePenalty"] if truncated else 0.0
    conflict_pen = RUBRIC_WEIGHTS["conflictPenalty"] if conflict_list else 0.0

    # Determine verificationStatus before applying INFERRED cap so no INFERRED record exceeds 0.65.
    if conflict_list or requested_status == "CONFLICTED":
        status = "CONFLICTED"
    elif is_inferred:
        status = "INFERRED"
    elif direct > 0 and ctx > 0 and requested_status != "UNKNOWN":
        status = "VERIFIED"
    elif requested_status == "UNKNOWN":
        status = "UNKNOWN"
    elif has_obs:
        status = requested_status if requested_status in {"VERIFIED", "INFERRED"} else "INFERRED"
    else:
        status = "UNKNOWN"

    raw = direct + corrob + ctx + prov + partial_pen + conflict_pen
    capped = False
    if (is_inferred or status == "INFERRED") and raw > INFERRED_CONFIDENCE_CAP:
        raw = INFERRED_CONFIDENCE_CAP
        capped = True

    final_score = round(max(0.0, min(1.0, raw)), 4)

    breakdown = {
        "directObservation": round(direct, 4),
        "multiSignalCorroboration": round(corrob, 4),
        "contextMatch": round(ctx, 4),
        "provenanceValid": round(prov, 4),
        "partialCapturePenalty": round(partial_pen, 4),
        "conflictPenalty": round(conflict_pen, 4),
        "cappedByInference": capped,
        "rawScore": round(direct + corrob + ctx + prov + partial_pen + conflict_pen, 4),
        "finalScore": final_score,
    }
    return final_score, breakdown, status


def create_evidence_record(
    *,
    url: str,
    route: str,
    viewport: dict[str, Any] | None,
    device_profile: str,
    selector: str = "",
    component_ref: str = "",
    observed_data: dict[str, Any] | list[Any] | None = None,
    css_properties: dict[str, Any] | None = None,
    interaction_state: str = "default",
    screenshot_ref: str = "",
    artifact_ref: str = "",
    timestamp: str | None = None,
    source: str = "dom_inspector",
    corroborating_sources: list[str] | None = None,
    verification_status: str | None = None,
    inference_explanation: str = "",
    truncated: bool = False,
    conflicts: list[dict[str, Any]] | None = None,
    evidence_id: str | None = None,
) -> dict[str, Any]:
    """Create a validated, secret-sanitized Evidence Record with deterministic Evidence ID and confidence."""
    if source not in EVIDENCE_SOURCES:
        raise ValueError(f"Unsupported evidence source: {source!r}")
    if verification_status is not None and verification_status not in VERIFICATION_STATUSES:
        raise ValueError(f"Invalid verification status: {verification_status!r}")

    safe_url = redact_url(url)
    ts = timestamp or datetime.now(timezone.utc).isoformat()
    safe_obs = redact_sensitive_data(observed_data if observed_data is not None else {})
    safe_css = redact_sensitive_data(css_properties if css_properties is not None else {})
    safe_conflicts = redact_sensitive_data(list(conflicts or []))

    score, breakdown, norm_status = compute_confidence(
        observed_data=safe_obs,
        css_properties=safe_css,
        source=source,
        corroborating_sources=corroborating_sources,
        viewport=viewport,
        device_profile=device_profile,
        interaction_state=interaction_state,
        screenshot_ref=screenshot_ref,
        artifact_ref=artifact_ref,
        timestamp=ts,
        truncated=truncated,
        conflicts=safe_conflicts,
        requested_status=verification_status,
    )

    explanation = redact_sensitive_text(inference_explanation).strip()
    if norm_status == "INFERRED" and not explanation:
        raise ValueError("INFERRED evidence records require non-empty inferenceExplanation")

    eid = evidence_id or stable_evidence_id(
        url=safe_url,
        route=route,
        device_profile=device_profile,
        interaction_state=interaction_state,
        selector=selector or component_ref,
        source=source,
    )

    return {
        "evidenceId": eid,
        "url": safe_url,
        "route": str(route or "/"),
        "viewport": dict(viewport) if isinstance(viewport, dict) else {"width": 0, "height": 0},
        "deviceProfile": str(device_profile or "unknown"),
        "selector": str(selector or ""),
        "componentRef": str(component_ref or ""),
        "observedData": safe_obs,
        "cssProperties": safe_css,
        "interactionState": str(interaction_state or "default"),
        "screenshotRef": str(screenshot_ref or ""),
        "artifactRef": str(artifact_ref or ""),
        "timestamp": ts,
        "source": source,
        "corroboratingSources": sorted({s for s in (corroborating_sources or []) if s}),
        "truncated": bool(truncated),
        "confidenceScore": score,
        "confidenceBreakdown": breakdown,
        "verificationStatus": norm_status,
        "inferenceExplanation": explanation,
        "conflicts": safe_conflicts,
    }


def merge_evidence_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect conflicting cssProperties/observedData across identical (route, deviceProfile, interactionState, selector) coordinates."""
    grouped: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for rec in records:
        key = (
            str(rec.get("route") or "/"),
            str(rec.get("deviceProfile") or "unknown"),
            str(rec.get("interactionState") or "default"),
            str(rec.get("selector") or rec.get("componentRef") or ""),
        )
        grouped.setdefault(key, []).append(rec)

    out: list[dict[str, Any]] = []
    for _key, items in grouped.items():
        if len(items) == 1:
            out.append(items[0])
            continue
        # Compare cssProperties and both dict and top-level non-dict observedData for contradictions
        css_values: dict[str, set[str]] = {}
        obs_values: dict[str, set[str]] = {}
        raw_obs_sigs: set[str] = set()
        for item in items:
            for k, v in (item.get("cssProperties") or {}).items():
                css_values.setdefault(k, set()).add(json.dumps(v, sort_keys=True))
            obs = item.get("observedData")
            if isinstance(obs, dict):
                for k, v in obs.items():
                    if k in ("timestamp",):
                        continue
                    obs_values.setdefault(k, set()).add(json.dumps(v, sort_keys=True))
            elif obs:
                raw_obs_sigs.add(json.dumps(obs, sort_keys=True))
        contradictions = [
            {"property": f"css.{k}", "values": sorted(vs)}
            for k, vs in css_values.items()
            if len(vs) > 1
        ] + [
            {"property": f"observedData.{k}", "values": sorted(vs)}
            for k, vs in obs_values.items()
            if len(vs) > 1
        ]
        if len(raw_obs_sigs) > 1:
            contradictions.append({"property": "observedData", "values": sorted(raw_obs_sigs)})
        for item in items:
            rec = dict(item)
            if contradictions and rec.get("verificationStatus") != "UNKNOWN":
                conflicts = [*list(rec.get("conflicts") or []), *contradictions]
                score, breakdown, status = compute_confidence(
                    observed_data=rec.get("observedData"),
                    css_properties=rec.get("cssProperties"),
                    source=str(rec.get("source") or "dom_inspector"),
                    corroborating_sources=rec.get("corroboratingSources"),
                    viewport=rec.get("viewport"),
                    device_profile=str(rec.get("deviceProfile") or ""),
                    interaction_state=str(rec.get("interactionState") or ""),
                    screenshot_ref=str(rec.get("screenshotRef") or ""),
                    artifact_ref=str(rec.get("artifactRef") or ""),
                    timestamp=str(rec.get("timestamp") or ""),
                    truncated=bool(rec.get("truncated", False)),
                    conflicts=conflicts,
                    requested_status="CONFLICTED",
                )
                rec["conflicts"] = conflicts
                rec["confidenceScore"] = score
                rec["confidenceBreakdown"] = breakdown
                rec["verificationStatus"] = status
            out.append(rec)
    return out


def build_evidence_map(records: list[dict[str, Any]], *, detect_conflicts: bool = True) -> dict[str, Any]:
    """Assemble a schema-validated evidence-map.json summary."""
    processed = merge_evidence_records(records) if detect_conflicts else list(records)
    counts = {s: 0 for s in VERIFICATION_STATUSES}
    scores: list[float] = []
    for rec in processed:
        st = rec.get("verificationStatus", "UNKNOWN")
        counts[st] = counts.get(st, 0) + 1
        if isinstance(rec.get("confidenceScore"), (int, float)):
            scores.append(float(rec["confidenceScore"]))

    mean_conf = round(sum(scores) / len(scores), 4) if scores else 0.0
    return {
        "schema": SCHEMA_VERSION,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "totalRecords": len(processed),
        "statusCounts": counts,
        "meanConfidence": mean_conf,
        "rubricWeights": RUBRIC_WEIGHTS,
        "records": processed,
    }


def validate_evidence_map(evidence_map: dict[str, Any]) -> list[str]:
    """Fail-closed validation of schema, Evidence IDs, confidence bounds, inference rules, and secret hygiene."""
    errors: list[str] = []
    if not isinstance(evidence_map, dict):
        return ["evidence_map must be a JSON object"]
    if evidence_map.get("schema") != SCHEMA_VERSION:
        errors.append(f"Unsupported schema: {evidence_map.get('schema')!r}")
    records = evidence_map.get("records")
    if not isinstance(records, list):
        errors.append("records must be a list")
        return errors

    seen_ids: set[str] = set()
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            errors.append(f"records[{idx}] must be an object")
            continue
        eid = rec.get("evidenceId")
        if not isinstance(eid, str) or not eid.startswith("ev-"):
            errors.append(f"records[{idx}] invalid evidenceId: {eid!r}")
        elif eid in seen_ids:
            errors.append(f"records[{idx}] duplicate evidenceId: {eid}")
        else:
            seen_ids.add(eid)

        status = rec.get("verificationStatus")
        if status not in VERIFICATION_STATUSES:
            errors.append(f"{eid}: invalid verificationStatus {status!r}")
        src = rec.get("source")
        if src not in EVIDENCE_SOURCES:
            errors.append(f"{eid}: invalid source {src!r}")
        if not _valid_iso_timestamp(rec.get("timestamp")):
            errors.append(f"{eid}: invalid timestamp")

        score = rec.get("confidenceScore")
        if not isinstance(score, (int, float)) or isinstance(score, bool) or not (0.0 <= score <= 1.0):
            errors.append(f"{eid}: invalid confidenceScore {score!r}")
        breakdown = rec.get("confidenceBreakdown")
        if not isinstance(breakdown, dict) or abs(float(breakdown.get("finalScore", -1)) - float(score or 0)) > 1e-4:
            errors.append(f"{eid}: confidenceScore mismatch with confidenceBreakdown")

        if status == "INFERRED" and isinstance(score, (int, float)) and float(score) > INFERRED_CONFIDENCE_CAP + 1e-9:
            errors.append(f"{eid}: INFERRED confidenceScore {score} exceeds cap {INFERRED_CONFIDENCE_CAP}")

        # Recompute FULL expected breakdown from record fields so tampering any component fails
        if status in VERIFICATION_STATUSES and src in EVIDENCE_SOURCES:
            expected_score, expected_bd, _ = compute_confidence(
                observed_data=rec.get("observedData"),
                css_properties=rec.get("cssProperties"),
                source=src,
                corroborating_sources=rec.get("corroboratingSources"),
                viewport=rec.get("viewport"),
                device_profile=str(rec.get("deviceProfile") or ""),
                interaction_state=str(rec.get("interactionState") or ""),
                screenshot_ref=str(rec.get("screenshotRef") or ""),
                artifact_ref=str(rec.get("artifactRef") or ""),
                timestamp=str(rec.get("timestamp") or ""),
                truncated=bool(rec.get("truncated", False)),
                conflicts=rec.get("conflicts"),
                requested_status=status,
            )
            if isinstance(score, (int, float)) and abs(expected_score - float(score)) > 1e-4:
                errors.append(f"{eid}: confidenceScore {score} does not match rubric calculation {expected_score}")
            if isinstance(breakdown, dict):
                for bk, bv in expected_bd.items():
                    if breakdown.get(bk) != bv:
                        errors.append(f"{eid}: confidenceBreakdown.{bk} ({breakdown.get(bk)}) does not match rubric calculation ({bv})")

        if status == "INFERRED" and not str(rec.get("inferenceExplanation") or "").strip():
            errors.append(f"{eid}: INFERRED record missing inferenceExplanation")
        if status == "CONFLICTED" and not rec.get("conflicts"):
            errors.append(f"{eid}: CONFLICTED record missing conflicts details")
        if contains_sensitive_leak(rec):
            errors.append(f"{eid}: contains unredacted secret/token/email data")

    return errors


def adapt_completeness_record(rec: dict[str, Any], *, base_url: str = "") -> dict[str, Any]:
    """Bridge legacy scripts/evidence_completeness.py runtime record into deepcloner-evidence-map/v2."""
    route = str(rec.get("route") or rec.get("url") or "/")
    url = base_url.rstrip("/") + route if base_url else str(rec.get("url") or route)
    return create_evidence_record(
        url=url,
        route=route,
        viewport=rec.get("viewport"),
        device_profile=str(rec.get("device") or rec.get("profile") or "unknown"),
        selector="body",
        component_ref="page-root",
        observed_data={
            "domHierarchy": rec.get("domHierarchy") or {},
            "imageCount": len(rec.get("images") or []),
            "svgCount": len(rec.get("svgs") or []),
            "fontCount": len(rec.get("loadedFonts") or []),
            "mediaQueries": rec.get("mediaQueries") or [],
        },
        css_properties=(rec.get("computedStyles") or {}).get("body") or {},
        interaction_state=str(rec.get("interactionState") or "default"),
        screenshot_ref=str(rec.get("screenshotRef") or ""),
        artifact_ref=str(rec.get("artifactRef") or ""),
        timestamp=rec.get("timestamp"),
        source="playwright_runtime",
        corroborating_sources=["dom_inspector"] + (["visual_diff"] if rec.get("screenshotRef") else []),
        truncated=bool((rec.get("domHierarchy") or {}).get("domTruncated", False)),
    )


def adapt_legacy_browser_bundle(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """Bridge legacy deepcloner-browser-evidence/v1 bundle into deepcloner-evidence-map/v2 records."""
    raw_records = bundle.get("records") if bundle.get("format") == "deepcloner-evidence-bundle/v1" else [bundle]
    out: list[dict[str, Any]] = []
    for item in raw_records or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        route = urlsplit(url).path or "/" if url else "/"
        nodes = (item.get("observations") or {}).get("nodes") or []
        out.append(
            create_evidence_record(
                url=url,
                route=route,
                viewport=item.get("viewport"),
                device_profile=str(item.get("deviceProfile") or "manual-browser"),
                selector="document",
                component_ref="manual-snapshot",
                observed_data={"nodeCount": len(nodes), "i18n": item.get("i18n") or {}},
                css_properties={},
                interaction_state=str(item.get("stateLabel") or "default"),
                timestamp=item.get("observedAt"),
                source="manual_bundle",
            )
        )
    return out


def render_evidence_report_md(evidence_map: dict[str, Any]) -> str:
    counts = evidence_map.get("statusCounts") or {}
    lines = [
        "# DeepCloner Evidence Report",
        "",
        f"- **Schema**: `{evidence_map.get('schema')}`",
        f"- **Generated At**: `{evidence_map.get('generatedAt')}`",
        f"- **Total Records**: {evidence_map.get('totalRecords', 0)}",
        f"- **Mean Confidence**: {evidence_map.get('meanConfidence', 0.0)}",
        f"- **Status Breakdown**: `VERIFIED={counts.get('VERIFIED', 0)}`, `INFERRED={counts.get('INFERRED', 0)}`, `UNKNOWN={counts.get('UNKNOWN', 0)}`, `CONFLICTED={counts.get('CONFLICTED', 0)}`",
        "",
        "| Evidence ID | Route | Device | State | Selector / Ref | Status | Confidence | Source |",
        "|---|---|---|---|---|---|---:|---|",
    ]
    for rec in evidence_map.get("records") or []:
        sel = rec.get("selector") or rec.get("componentRef") or "-"
        lines.append(
            f"| `{rec['evidenceId']}` | `{rec['route']}` | `{rec['deviceProfile']}` | `{rec['interactionState']}` | `{sel}` | `{rec['verificationStatus']}` | {rec['confidenceScore']:.2f} | `{rec['source']}` |"
        )
    return "\n".join(lines) + "\n"


def render_confidence_report_md(evidence_map: dict[str, Any]) -> str:
    weights = evidence_map.get("rubricWeights") or RUBRIC_WEIGHTS
    lines = [
        "# DeepCloner Confidence Audit Report",
        "",
        "Confidence is computed deterministically via an auditable additive rubric (never arbitrary percentages):",
        "",
        "```json",
        json.dumps(weights, indent=2),
        "```",
        "",
        f"- `INFERRED` records are strictly capped at `{INFERRED_CONFIDENCE_CAP}` and require an `inferenceExplanation`.",
        "- `CONFLICTED` records apply `conflictPenalty` when corroborating sources disagree.",
        "- `UNKNOWN` records carry `0.00` confidence when no direct evidence or artifact exists.",
        "",
        "## Per-Record Audit",
        "",
    ]
    for rec in evidence_map.get("records") or []:
        bd = rec.get("confidenceBreakdown") or {}
        lines.append(
            f"- `{rec['evidenceId']}` (`{rec['verificationStatus']}`, score `{rec['confidenceScore']:.2f}`): "
            f"direct={bd.get('directObservation')}, corrob={bd.get('multiSignalCorroboration')}, "
            f"ctx={bd.get('contextMatch')}, prov={bd.get('provenanceValid')}, "
            f"partialPen={bd.get('partialCapturePenalty')}, conflictPen={bd.get('conflictPenalty')}"
        )
        if rec.get("inferenceExplanation"):
            lines.append(f"  - Inference: {rec['inferenceExplanation']}")
        if rec.get("conflicts"):
            lines.append(f"  - Conflicts: `{json.dumps(rec['conflicts'])}`")
    return "\n".join(lines) + "\n"


def write_evidence_artifacts(evidence_map: dict[str, Any], out_dir: Path) -> list[str]:
    errors = validate_evidence_map(evidence_map)
    if errors:
        raise ValueError(f"Invalid evidence map: {'; '.join(errors)}")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "evidence-map.json").write_text(json.dumps(evidence_map, indent=2) + "\n", encoding="utf-8")
    (out_dir / "evidence-report.md").write_text(render_evidence_report_md(evidence_map), encoding="utf-8")
    (out_dir / "confidence-report.md").write_text(render_confidence_report_md(evidence_map), encoding="utf-8")
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate or convert evidence records into deepcloner-evidence-map/v2.")
    parser.add_argument("--input", required=True, type=Path, help="Input evidence JSON (map v2, completeness report, or browser bundle).")
    parser.add_argument("--out-dir", type=Path, help="Directory to write evidence-map.json, evidence-report.md, and confidence-report.md.")
    parser.add_argument("--validate-only", action="store_true", help="Validate an existing deepcloner-evidence-map/v2 file.")
    args = parser.parse_args(argv)

    raw = json.loads(args.input.read_text(encoding="utf-8"))
    if args.validate_only or raw.get("schema") == SCHEMA_VERSION:
        errs = validate_evidence_map(raw)
        if errs:
            print(json.dumps({"status": "FAIL", "errors": errs}, indent=2))
            return 1
        if args.out_dir:
            write_evidence_artifacts(raw, args.out_dir)
        print(json.dumps({"status": "PASS", "totalRecords": raw.get("totalRecords", 0)}, indent=2))
        return 0

    if "records" in raw and raw.get("format") != "deepcloner-evidence-bundle/v1":
        records = [adapt_completeness_record(r) for r in (raw.get("records") or []) if isinstance(r, dict)]
    else:
        records = adapt_legacy_browser_bundle(raw)

    emap = build_evidence_map(records)
    if args.out_dir:
        write_evidence_artifacts(emap, args.out_dir)
    print(json.dumps({"status": "PASS", "totalRecords": emap["totalRecords"], "statusCounts": emap["statusCounts"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
