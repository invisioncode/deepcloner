#!/usr/bin/env python3
"""DeepCloner Architecture Intelligence Engine (Phase 11).

Inspects target workspaces before code generation to detect framework/version,
architecture, dependencies, routing, state management, existing components, and
design systems; builds an Architecture Blueprint promoting minimal diffs and
existing-code reuse without destroying working foundations.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_ARCHITECTURE = "deepcloner-architecture/v1"


def inspect_target_workspace(project_dir: Path | None) -> dict[str, Any]:
    """Detect existing framework, dependencies, routing, state, design system, and reusable components."""
    if project_dir is None or not project_dir.is_dir():
        return {
            "projectPresent": False,
            "framework": "static-html-esm",
            "frameworkVersion": None,
            "architecturePattern": "clean-greenfield-scaffold",
            "dependencies": {},
            "routing": "declarative-or-hash-routes",
            "stateManagement": "lightweight-store",
            "designSystem": "css-variables-and-tokens",
            "existingComponents": [],
            "testsPresent": False,
        }

    deps: dict[str, str] = {}
    framework = "static-web"
    fw_version: str | None = None
    pkg_json = project_dir / "package.json"
    if pkg_json.is_file():
        try:
            pkg = json.loads(pkg_json.read_text(encoding="utf-8"))
            all_deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
            deps = {k: str(v) for k, v in list(all_deps.items())[:40]}
            if "next" in all_deps:
                framework, fw_version = "nextjs", str(all_deps["next"])
            elif "nuxt" in all_deps:
                framework, fw_version = "nuxt", str(all_deps["nuxt"])
            elif "react" in all_deps:
                framework, fw_version = "react", str(all_deps["react"])
            elif "vue" in all_deps:
                framework, fw_version = "vue", str(all_deps["vue"])
            elif "svelte" in all_deps:
                framework, fw_version = "svelte", str(all_deps["svelte"])
            else:
                framework = "node-web"
        except (OSError, json.JSONDecodeError):
            pass
    elif (project_dir / "composer.json").is_file():
        framework = "laravel-or-php"
    elif (project_dir / "pubspec.yaml").is_file():
        framework = "flutter"
    elif (project_dir / "pyproject.toml").is_file() or (project_dir / "requirements.txt").is_file():
        framework = "python-web"

    routing = "static-files"
    if (project_dir / "app").is_dir() or (project_dir / "src" / "app").is_dir():
        routing = "file-based-app-router"
    elif (project_dir / "pages").is_dir() or (project_dir / "src" / "pages").is_dir():
        routing = "file-based-pages-router"
    elif any((project_dir / d).is_dir() for d in ("src/routes", "routes")):
        routing = "explicit-route-table"

    state_mgmt = "local-component-state"
    for pkg_name, label in (
        ("zustand", "zustand"),
        ("@reduxjs/toolkit", "redux-toolkit"),
        ("redux", "redux"),
        ("pinia", "pinia"),
        ("@tanstack/react-query", "react-query"),
    ):
        if pkg_name in deps:
            state_mgmt = label
            break

    design_sys = "custom-css"
    if "tailwindcss" in deps or (project_dir / "tailwind.config.js").is_file() or (project_dir / "tailwind.config.ts").is_file():
        design_sys = "tailwindcss"
    elif (project_dir / "DESIGN.md").is_file() or (project_dir / "design-tokens.json").is_file():
        design_sys = "design-tokens-manifest"

    comp_dirs = [project_dir / d for d in ("components", "src/components", "src/ui") if (project_dir / d).is_dir()]
    existing_comps: list[str] = []
    for cd in comp_dirs:
        for p in sorted(cd.rglob("*")):
            if p.is_file() and p.suffix in (".tsx", ".jsx", ".vue", ".svelte", ".mjs", ".js"):
                existing_comps.append(p.relative_to(project_dir).as_posix())
            if len(existing_comps) >= 40:
                break

    tests_present = any((project_dir / d).is_dir() for d in ("tests", "test", "__tests__", "e2e"))

    return {
        "projectPresent": True,
        "framework": framework,
        "frameworkVersion": fw_version,
        "architecturePattern": f"{framework}:{routing}",
        "dependencies": deps,
        "routing": routing,
        "stateManagement": state_mgmt,
        "designSystem": design_sys,
        "existingComponents": existing_comps,
        "testsPresent": tests_present,
    }


def build_architecture_blueprint(
    *,
    project_dir: Path | None = None,
    route_graph: dict[str, Any] | None = None,
    layout_strategy: dict[str, Any] | None = None,
    api_inventory: dict[str, Any] | None = None,
    asset_inventory: dict[str, Any] | None = None,
    design_tokens: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate an Architecture Blueprint respecting existing framework, minimal changes, and code reuse."""
    detected = inspect_target_workspace(project_dir)
    patterns = (route_graph or {}).get("routePatterns") or []
    endpoints = (api_inventory or {}).get("endpoints") or []
    backend_strategy = ((api_inventory or {}).get("backendStrategy") or {}).get("recommendedStrategy") or "STATIC_IMPLEMENTATION"
    strategy = (layout_strategy or {}).get("primaryStrategy") or "RESPONSIVE_WEB_DESIGN"

    component_tree = {
        "root": "AppShell",
        "layoutStrategy": strategy,
        "reusableExistingComponents": detected["existingComponents"],
        "observedRegions": sorted((design_tokens or {}).get("components", {}).keys()),
        "templateModules": sorted({t for p in patterns for t in p.get("templates", [])}),
    }

    reuse_recommendations = []
    if detected["projectPresent"]:
        reuse_recommendations.append(
            f"Preserve existing `{detected['framework']}` runtime and `{detected['routing']}` structure; avoid framework migration."
        )
    if detected["existingComponents"]:
        reuse_recommendations.append(
            f"Extend {len(detected['existingComponents'])} existing component(s) via minimal diffs instead of duplicating UI primitives."
        )
    reuse_recommendations.append("Centralize localized text in `src/i18n/` and `src/locales/*.json` rather than hardcoding template copy.")

    doc = {
        "schema": SCHEMA_ARCHITECTURE,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "detectedWorkspace": detected,
        "preserveExistingArchitecture": True,
        "componentTree": component_tree,
        "routeStructure": [p.get("pattern") for p in patterns] or ["/"],
        "dataFlow": {
            "pattern": "unidirectional-state-to-view",
            "endpointCount": len(endpoints),
            "backendIntegration": backend_strategy,
        },
        "stateManagement": {
            "store": detected["stateManagement"],
            "states": ["default", "loading", "empty", "success", "error"],
        },
        "apiIntegration": {
            "strategy": backend_strategy,
            "protocols": sorted({e.get("protocol") for e in endpoints if e.get("protocol")}),
        },
        "assetStrategy": {
            "totalTrackedAssets": (asset_inventory or {}).get("totalAssets", 0),
            "rule": "Reuse authorized exact assets only; block unverified remote asset mirroring in strict mode.",
        },
        "testingStrategy": {
            "layers": ["unit", "integration", "interaction_e2e", "responsive_multi_device", "visual_regression", "accessibility", "performance"],
            "existingTestsDetected": detected["testsPresent"],
        },
        "reuseRecommendations": reuse_recommendations,
    }
    return doc


def write_architecture_artifacts(arch: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "architecture-blueprint.json").write_text(json.dumps(arch, indent=2) + "\n", encoding="utf-8")
    det = arch["detectedWorkspace"]
    lines = [
        "# Target & Reconstruction Architecture Blueprint",
        "",
        "## 1. Detected Stack & Reuse Policy",
        f"- **Workspace Present**: `{det['projectPresent']}`",
        f"- **Framework**: `{det['framework']}` (`{det['frameworkVersion'] or 'unversioned'}`)",
        f"- **Routing**: `{det['routing']}`",
        f"- **State Management**: `{det['stateManagement']}`",
        f"- **Design System**: `{det['designSystem']}`",
        "- **Modification Policy**: Minimal targeted edits; preserve existing framework and architecture.",
        "",
        "## 2. Component Tree",
        "```json",
        json.dumps(arch["componentTree"], indent=2),
        "```",
        "",
        "## 3. Route Structure",
        *[f"- `{r}`" for r in arch["routeStructure"]],
        "",
        "## 4. Data Flow & State Management",
        f"- **Data Flow**: `{arch['dataFlow']['pattern']}` (`backendIntegration={arch['dataFlow']['backendIntegration']}`)",
        f"- **State Store**: `{arch['stateManagement']['store']}` across `{', '.join(arch['stateManagement']['states'])}`",
        "",
        "## 5. API Integration, Asset & Testing Strategy",
        f"- **API Strategy**: `{arch['apiIntegration']['strategy']}` (`protocols={arch['apiIntegration']['protocols'] or ['none']}`)",
        f"- **Asset Strategy**: {arch['assetStrategy']['rule']}",
        f"- **Testing Layers**: `{', '.join(arch['testingStrategy']['layers'])}`",
        "",
        "## 6. Code Reuse Recommendations",
        *[f"- {r}" for r in arch["reuseRecommendations"]],
        "",
    ]
    (out_dir / "architecture.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project-dir", type=Path, help="Optional existing project root to inspect")
    ap.add_argument("--out-dir", required=True, type=Path)
    args = ap.parse_args(argv)
    arch = build_architecture_blueprint(project_dir=args.project_dir)
    write_architecture_artifacts(arch, args.out_dir)
    print(json.dumps({"framework": arch["detectedWorkspace"]["framework"], "routing": arch["detectedWorkspace"]["routing"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
