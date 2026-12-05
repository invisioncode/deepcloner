#!/usr/bin/env python3
"""DeepCloner Standardized Output Contract Builder & Validator (Phase 15).

Scaffolds and validates `deepcloner-output/` containing only genuine, non-empty,
secret-free, scope-appropriate artifacts with root `manifest.json`.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_engine  # noqa: E402

SCHEMA_OUTPUT_MANIFEST = "deepcloner-output-manifest/v2"

CONTRACT_LAYOUT = {
    "blueprint": ("website-overview.md", "routes-map.md", "page-structure.md", "interaction-map.md", "responsive-spec.md", "architecture.md"),
    "design-system": ("DESIGN.md", "design-tokens.json", "typography.md", "component-inventory.md", "theme-spec.md", "evidence-map.json", "preview.html", "preview-dark.html"),
    "assets": ("asset-inventory.json",),
    "api": ("api-inventory.json",),
    "tests": ("test-plan.md", "interaction-tests.json", "e2e-report.md"),
    "qa": ("visual-diff-report.md", "responsive-report.md", "accessibility-report.md", "performance-report.md", "final-quality-report.md"),
}


def materialize_output_contract(
    out_dir: Path,
    *,
    mode: str = "foundation",
    target_url: str = "https://example.invalid/",
    artifacts: dict[str, str | dict[str, Any]] | None = None,
    evidence_ids: list[str] | None = None,
    statuses: dict[str, str] | None = None,
) -> Path:
    """Write ONLY supplied non-empty artifacts into `deepcloner-output/` and emit `manifest.json`."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    supplied = artifacts or {}
    written_files: list[str] = []

    for rel_path, content in supplied.items():
        clean_rel = Path(rel_path)
        if clean_rel.is_absolute() or ".." in clean_rel.parts:
            raise ValueError(f"Unsafe output contract relative path: {rel_path!r}")
        if isinstance(content, dict):
            if not content:
                continue
            text = json.dumps(content, indent=2) + "\n"
        else:
            text = str(content or "")
            if not text.strip():
                continue
        dest = out_dir / clean_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        written_files.append(clean_rel.as_posix())

    manifest = {
        "schema": SCHEMA_OUTPUT_MANIFEST,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "targetUrl": evidence_engine.redact_url(target_url),
        "generatedArtifacts": sorted(written_files),
        "omittedArtifacts": sorted(
            f"{sub}/{fname}"
            for sub, names in CONTRACT_LAYOUT.items()
            for fname in names
            if f"{sub}/{fname}" not in written_files
        ),
        "evidenceIds": list(evidence_ids or []),
        "statuses": dict(statuses or {}),
        "nonEmptyPolicy": "Only verified/scope-applicable artifacts are written; zero empty stubs or fake reports.",
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def validate_output_contract(out_dir: Path) -> list[str]:
    """Fail-closed validation of deepcloner-output/ structure, non-empty content, and secret hygiene."""
    errors: list[str] = []
    manifest_path = out_dir / "manifest.json"
    if not manifest_path.is_file():
        return ["Missing required root manifest.json"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"Malformed manifest.json: {exc}"]

    if manifest.get("schema") != SCHEMA_OUTPUT_MANIFEST:
        errors.append(f"Unsupported manifest schema: {manifest.get('schema')!r}")
    if evidence_engine.contains_sensitive_leak(manifest):
        errors.append("manifest.json contains unredacted secret/token/email data")

    declared = manifest.get("generatedArtifacts")
    if not isinstance(declared, list) or not declared:
        errors.append("generatedArtifacts must be a non-empty list")
        return errors

    for rel in declared:
        target = (out_dir / rel).resolve()
        if not target.is_relative_to(out_dir.resolve()) or not target.is_file():
            errors.append(f"Declared artifact missing on disk: {rel}")
            continue
        raw_text = target.read_text(encoding="utf-8", errors="replace")
        if not raw_text.strip():
            errors.append(f"Empty artifact forbidden: {rel}")
        if evidence_engine.contains_sensitive_leak(raw_text):
            errors.append(f"Artifact contains unredacted secret/token/email data: {rel}")

    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", required=True, type=Path, help="deepcloner-output directory")
    ap.add_argument("--validate", action="store_true")
    args = ap.parse_args(argv)
    errs = validate_output_contract(args.dir)
    print(json.dumps({"status": "PASS" if not errs else "FAIL", "errors": errs}, indent=2))
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
