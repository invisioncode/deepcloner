#!/usr/bin/env python3
"""Independent verification harness for external Codex review (Phase 18).

Runs fresh unit tests, JS syntax checks, hardcoded-selector checks, 18-archive
distribution build + SHA256 validation, clean installer check, and optional
10-archetype benchmark execution from scratch without trusting prior reports.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(cmd: list[str], cwd: Path = ROOT) -> tuple[int, str]:
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, check=False)
    return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-benchmarks", action="store_true", help="Also execute live 10-archetype benchmark suite")
    ap.add_argument("--out", type=Path, help="Optional JSON report path")
    args = ap.parse_args(argv)

    py = sys.executable
    results: dict[str, dict] = {}

    # 1. Unit / integration suite
    rc, out = _run([py, "-m", "pytest", "-q"])
    results["pytest"] = {"status": "PASS" if rc == 0 else "FAIL", "exitCode": rc, "tail": out.splitlines()[-5:]}

    # 2. JS syntax check
    node = shutil.which("node")
    if not node:
        results["jsSyntax"] = {"status": "BLOCKED", "detail": "node missing"}
    else:
        js_files = sorted(list((ROOT / "scripts").glob("*.mjs")) + list((ROOT / "extension").glob("*.js")))
        bad = [f.name for f in js_files if _run([node, "--check", str(f)])[0] != 0]
        results["jsSyntax"] = {"status": "PASS" if not bad else "FAIL", "checked": len(js_files), "failedFiles": bad}

    # 3. Distribution build & 18-archive verification + clean install test
    with tempfile.TemporaryDirectory() as td:
        dist_dir = Path(td) / "dist"
        rc_b, _ = _run([py, "scripts/build_distributions.py", "--out", str(dist_dir)])
        rc_v, out_v = _run([py, "scripts/validate_packages.py", "--dir", str(dist_dir), "--generate-checksums", "--verify-checksums"])
        inst_proj = Path(td) / "clean_workspace"
        inst_proj.mkdir()
        rc_i, out_i = _run([py, "universal_installer.py", "--platform", "codex,claude,gemini", "--project", str(inst_proj), "--scope", "project"])
        rc_d, _ = _run([py, "universal_installer.py", "doctor", "--platform", "codex,claude,gemini", "--project", str(inst_proj), "--scope", "project"])
        results["packagingAndInstall"] = {
            "status": "PASS" if (rc_b == 0 and rc_v == 0 and rc_i == 0 and rc_d == 0) else "FAIL",
            "buildExit": rc_b,
            "validateExit": rc_v,
            "installExit": rc_i,
            "doctorExit": rc_d,
            "validateSummary": out_v.splitlines()[:4],
        }

    # 4. Benchmarks (optional live run)
    if args.run_benchmarks:
        with tempfile.TemporaryDirectory() as btd:
            rc_bm, out_bm = _run([py, "benchmark/run_benchmarks.py", "--out-dir", btd])
            results["benchmarks10Archetypes"] = {"status": "PASS" if rc_bm == 0 else "FAIL", "exitCode": rc_bm, "output": out_bm}
    else:
        results["benchmarks10Archetypes"] = {"status": "NOT_TESTED", "detail": "Pass --run-benchmarks to execute live Playwright benchmark"}

    statuses = {v["status"] for v in results.values()}
    overall = "FAIL" if "FAIL" in statuses else ("BLOCKED" if "BLOCKED" in statuses else ("PASS" if "NOT_TESTED" not in statuses else "PARTIAL"))
    report = {"overallStatus": overall, "checks": results}

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 1 if overall in ("FAIL", "BLOCKED") else 0


if __name__ == "__main__":
    raise SystemExit(main())
