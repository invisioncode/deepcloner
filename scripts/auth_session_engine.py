#!/usr/bin/env python3
"""DeepCloner Authenticated Application Intelligence Engine (Phase 4).

Safely analyzes user-authorized authenticated sessions vs guest sessions:
compares public vs protected routes, detects redirects/401/403/timeouts,
identifies role-based UI hints, refuses CAPTCHA/MFA/access-control bypasses,
marks inaccessible content UNKNOWN/NOT_ACCESSIBLE, and never persists
passwords, cookies, or tokens into outputs.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_engine  # noqa: E402

SCHEMA_AUTH_ANALYSIS = "deepcloner-auth-analysis/v1"

CHALLENGE_RE = re.compile(r"(?i)\b(?:captcha|hcaptcha|recaptcha|turnstile|verify you are human|two-factor|2fa|mfa code|one-time password)\b")
LOGIN_PATH_RE = re.compile(r"(?i)/(?:login|signin|sign-in|auth|sso|oauth)(?:/|$)")
ADMIN_ROLE_HINT_RE = re.compile(r"(?i)\b(?:admin|administrator|moderator|owner|billing|audit logs|team settings)\b")


def validate_external_session_path(session_path: Path, project_root: Path | None = None) -> Path:
    """Verify session/storageState path stays outside the workspace repository."""
    resolved = Path(session_path).expanduser().resolve()
    root = (project_root or Path.cwd()).resolve()
    if resolved == root or resolved.is_relative_to(root):
        raise ValueError(
            f"Refusing session path inside project/repository directory ({resolved}); "
            "store authorized session files outside Git workspaces (e.g., ~/.deepcloner/profiles/)."
        )
    return resolved


def classify_guest_vs_auth_route(
    *,
    route: str,
    url: str,
    guest_probe: dict[str, Any] | None = None,
    auth_probe: dict[str, Any] | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """Classify a single route using guest and user-authorized authenticated observations."""
    g = guest_probe or {}
    a = auth_probe or {}

    g_status = g.get("httpStatus")
    a_status = a.get("httpStatus")
    g_final = str(g.get("finalPath") or route)
    a_final = str(a.get("finalPath") or route)
    g_text = str(g.get("bodyTextHint") or "")
    a_text = str(a.get("bodyTextHint") or "")

    # Hard refusal on CAPTCHA / MFA challenges — never bypass or infer behind gate
    if CHALLENGE_RE.search(f"{g_text} {a_text}"):
        return (
            "CHALLENGE_BLOCKED",
            "UNKNOWN",
            {
                "access": "NOT_ACCESSIBLE",
                "reason": "CAPTCHA or MFA challenge detected; user must authenticate interactively in local browser.",
                "bypassAttempted": False,
            },
        )

    # Check if authenticated probe also lost session or hit access control
    if auth_probe:
        if a_status is None or (isinstance(a_status, int) and a_status >= 400):
            return (
                "UNAVAILABLE_OR_ERROR" if a_status not in (401, 403) else "PERMISSION_RESTRICTED",
                "UNKNOWN",
                {
                    "access": "NOT_ACCESSIBLE",
                    "guestStatus": g_status,
                    "authStatus": a_status,
                    "reason": "Authenticated probe failed or lacked permission; internal UI left UNKNOWN.",
                },
            )
        if g_status == 200 and not LOGIN_PATH_RE.search(g_final) and LOGIN_PATH_RE.search(a_final):
            return (
                "SESSION_TIMEOUT",
                "VERIFIED",
                {
                    "access": "EXPIRED",
                    "guestStatus": g_status,
                    "authRedirectedTo": a_final,
                    "reason": "Authorized session redirected to login; session likely timed out.",
                },
            )

    guest_redirected_to_login = LOGIN_PATH_RE.search(g_final) and not LOGIN_PATH_RE.search(route)
    guest_denied = g_status in (401, 403) or guest_redirected_to_login

    if guest_denied and (not auth_probe or a_status in (None, 401, 403) or (isinstance(a_status, int) and a_status >= 400) or LOGIN_PATH_RE.search(a_final)):
        return (
            "PROTECTED_NOT_ACCESSIBLE",
            "UNKNOWN",
            {
                "access": "NOT_ACCESSIBLE",
                "guestStatus": g_status,
                "guestRedirectedTo": g_final if guest_redirected_to_login else None,
                "reason": "Protected route without valid accessible session; content marked UNKNOWN.",
            },
        )

    if g_status is None or (isinstance(g_status, int) and g_status >= 400):
        # Allow guest_denied 401/403 already handled above; all other 4xx/5xx/None guest probes cannot prove role/public state
        if not guest_denied:
            return (
                "UNAVAILABLE_OR_ERROR",
                "UNKNOWN",
                {
                    "access": "NOT_ACCESSIBLE",
                    "guestStatus": g_status,
                    "authStatus": a_status,
                    "reason": "Route could not be loaded (missing probe, 404, 429, or 5xx error); content remains UNKNOWN.",
                },
            )

    g_controls = set(g.get("visibleControls") or [])
    a_controls = set(a.get("visibleControls") or [])
    role_only_controls = sorted(a_controls - g_controls)
    role_hints: list[str] = []
    if any(ADMIN_ROLE_HINT_RE.search(c) for c in role_only_controls) or ADMIN_ROLE_HINT_RE.search(a_text):
        role_hints.append("elevated_or_admin_controls_observed")
    if role_only_controls:
        role_hints.append("authenticated_specific_controls")

    if guest_denied and a_status == 200 and not LOGIN_PATH_RE.search(a_final):
        return (
            "AUTHENTICATED_ROUTE",
            "VERIFIED",
            {
                "access": "AUTHORIZED_ONLY",
                "guestStatus": g_status,
                "authStatus": a_status,
                "guestRedirectedTo": g_final if guest_redirected_to_login else None,
                "roleHints": role_hints,
                "authOnlyControls": role_only_controls[:20],
            },
        )

    if role_only_controls:
        return (
            "ROLE_BASED_UI",
            "VERIFIED",
            {
                "access": "PUBLIC_PLUS_ROLE_UI",
                "guestStatus": g_status,
                "authStatus": a_status,
                "roleHints": role_hints,
                "authOnlyControls": role_only_controls[:20],
            },
        )

    if g_status is None or (isinstance(g_status, int) and g_status >= 400):
        return (
            "UNAVAILABLE_OR_ERROR",
            "UNKNOWN",
            {
                "access": "NOT_ACCESSIBLE",
                "guestStatus": g_status,
                "authStatus": a_status,
                "reason": "Route could not be loaded (missing probe, 404, 429, or 5xx error); content remains UNKNOWN.",
            },
        )

    return (
        "PUBLIC_ROUTE",
        "VERIFIED",
        {
            "access": "PUBLIC",
            "guestStatus": g_status,
            "authStatus": a_status,
        },
    )


def analyze_authenticated_app(
    *,
    base_url: str,
    routes: list[dict[str, Any]],
    session_authorized: bool = False,
    session_profile_path: Path | None = None,
    project_root: Path | None = None,
) -> dict[str, Any]:
    """Analyze guest vs authenticated route matrix, detecting protected redirects, roles, and timeouts."""
    if session_profile_path is not None:
        validate_external_session_path(session_profile_path, project_root)

    parsed_base = urlsplit(base_url)
    origin = f"{parsed_base.scheme}://{parsed_base.netloc}" if parsed_base.scheme and parsed_base.netloc else ""

    route_entries: list[dict[str, Any]] = []
    evidence_records: list[dict[str, Any]] = []
    counts: dict[str, int] = {}

    for item in routes:
        route = str(item.get("route") or "/")
        url = str(item.get("url") or (origin + route))
        guest = item.get("guest")
        auth = item.get("auth") if session_authorized else None

        classification, ver_status, detail = classify_guest_vs_auth_route(
            route=route,
            url=url,
            guest_probe=guest,
            auth_probe=auth,
        )
        counts[classification] = counts.get(classification, 0) + 1

        # UNKNOWN status keeps empty observedData when protected & inaccessible
        obs_payload = {} if ver_status == "UNKNOWN" else evidence_engine.redact_sensitive_data(detail)
        ev = evidence_engine.create_evidence_record(
            url=url,
            route=route,
            viewport={"width": 1440, "height": 900},
            device_profile="auth-inspector",
            selector="document",
            component_ref=f"auth:{classification.lower()}",
            observed_data=obs_payload,
            css_properties={},
            interaction_state="authenticated" if (session_authorized and auth) else "guest",
            source="playwright_runtime" if (guest or auth) else "dom_inspector",
            verification_status=ver_status,
        )
        evidence_records.append(ev)

        safe_detail = evidence_engine.redact_sensitive_data(detail)
        route_entries.append({
            "evidenceId": ev["evidenceId"],
            "route": route,
            "url": evidence_engine.redact_url(url),
            "classification": classification,
            "verificationStatus": ver_status,
            "detail": safe_detail,
        })

    report = {
        "schema": SCHEMA_AUTH_ANALYSIS,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "baseUrl": evidence_engine.redact_url(base_url),
        "sessionAuthorized": bool(session_authorized),
        "secretsPersisted": False,
        "bypassAttempted": False,
        "summary": counts,
        "routes": route_entries,
    }
    return {"authAnalysis": report, "evidenceRecords": evidence_records}


def write_auth_artifacts(result: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = result["authAnalysis"]
    (out_dir / "auth-analysis.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# Authenticated Application Analysis",
        "",
        f"- **Base URL**: `{doc['baseUrl']}`",
        f"- **User-Authorized Session**: `{doc['sessionAuthorized']}`",
        "- **Security Policy**: Passwords, cookies, and tokens are omitted; CAPTCHA/MFA/ACL gates are never bypassed; inaccessible views remain `UNKNOWN / NOT_ACCESSIBLE`.",
        "",
        "| Route | Classification | Verification | Access | Evidence ID |",
        "|---|---|---|---|---|",
    ]
    for r in doc["routes"]:
        access = (r.get("detail") or {}).get("access", "-")
        lines.append(
            f"| `{r['route']}` | `{r['classification']}` | `{r['verificationStatus']}` | `{access}` | `{r['evidenceId']}` |"
        )
    (out_dir / "auth-analysis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, type=Path, help="Guest/Auth probe JSON file")
    ap.add_argument("--out-dir", required=True, type=Path)
    args = ap.parse_args(argv)

    raw = json.loads(args.input.read_text(encoding="utf-8"))
    res = analyze_authenticated_app(
        base_url=str(raw.get("baseUrl") or "https://example.invalid"),
        routes=raw.get("routes") or [],
        session_authorized=bool(raw.get("sessionAuthorized", False)),
    )
    write_auth_artifacts(res, args.out_dir)
    print(json.dumps(res["authAnalysis"]["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
