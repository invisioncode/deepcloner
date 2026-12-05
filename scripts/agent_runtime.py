#!/usr/bin/env python3
"""DeepCloner Cross-Agent Compatibility & Capability Detection Protocol (Phase 13).

Provides a single source of truth across Codex, Claude Code, Gemini CLI,
Antigravity, Cursor, GitHub Copilot, OpenCode, Cline, Windsurf, Qoder, Amp,
and Grok Build: detects local runtime capabilities (Node, Python, Playwright,
host CLIs), selects controlled fallbacks when headless browser tools are absent,
and never equates packaging presence or PATH lookup with live runtime execution.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "adapters" / "registry.json"


def load_registry(path: Path | None = None) -> dict[str, Any]:
    reg_path = path or REGISTRY_PATH
    return json.loads(reg_path.read_text(encoding="utf-8"))


def detect_runtime_capabilities() -> dict[str, Any]:
    """Detect Python/Node/Playwright/host CLI readiness without executing untrusted commands."""
    node_exe = shutil.which("node")
    py_pillow = importlib.util.find_spec("PIL") is not None
    py_playwright = importlib.util.find_spec("playwright") is not None
    node_pw_local = (ROOT / "node_modules" / "playwright").is_dir()

    can_capture_browser = bool(py_playwright or (node_exe and node_pw_local))
    fallback_mode = None if can_capture_browser else "BROWSER_EXTENSION_OR_MANUAL_BUNDLE"

    return {
        "pythonExecutable": sys.executable,
        "pythonPillow": py_pillow,
        "pythonPlaywright": py_playwright,
        "nodeExecutable": bool(node_exe),
        "nodePlaywrightLocal": node_pw_local,
        "canAutomateBrowserCapture": can_capture_browser,
        "recommendedFallback": fallback_mode,
    }


def evaluate_host_compatibility(
    *,
    registry_path: Path | None = None,
    verified_live_hosts: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Evaluate all registered AI coding hosts with strict distinction between packaging and live runtime test status."""
    reg = load_registry(registry_path)
    caps = detect_runtime_capabilities()
    live_map = verified_live_hosts or {}
    hosts: list[dict[str, Any]] = []

    for key, meta in (reg.get("platforms") or {}).items():
        exe = meta.get("executable")
        cli_on_path = bool(shutil.which(exe)) if exe else None
        live_status = live_map.get(key) or meta.get("live_discovery") or "NOT_TESTED"
        hosts.append({
            "host": key,
            "displayName": meta.get("display_name"),
            "classification": meta.get("classification"),
            "archiveName": meta.get("archive_name"),
            "invocation": meta.get("invocation"),
            "cliOnPath": cli_on_path,
            "liveRuntimeStatus": live_status,
            "fallbackSupported": True,
            "fallbackInstruction": (
                "Full local Playwright capture available."
                if caps["canAutomateBrowserCapture"]
                else "No browser Playwright runtime detected; export sanitized bundle via Browser Companion (extension/) and import with scripts/import_evidence.py."
            ),
        })

    return {
        "schema": "deepcloner-agent-compatibility/v1",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "version": reg.get("version"),
        "sharedProtocolPath": "adapters/shared-protocol.md",
        "capabilities": caps,
        "totalHosts": len(hosts),
        "liveTestedHosts": sum(1 for h in hosts if h["liveRuntimeStatus"] == "PASS"),
        "hosts": hosts,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, help="Optional JSON report path")
    args = ap.parse_args(argv)
    rep = evaluate_host_compatibility()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"totalHosts": rep["totalHosts"], "canCaptureBrowser": rep["capabilities"]["canAutomateBrowserCapture"], "fallback": rep["capabilities"]["recommendedFallback"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
