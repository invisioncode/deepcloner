#!/usr/bin/env python3
"""DeepCloner Design Intelligence Engine (Phase 6).

Extracts typography, color system, spacing/layout, component styles, elevation,
themes, and responsive tokens from captured evidence, generating DESIGN.md,
design-tokens.json, component-inventory.md, typography.md, theme-spec.md,
preview.html, preview-dark.html, and a design evidence-map.json.

Strictly enforces two independent operating modes:
- Mode A (`faithful`): Original captured site is the sole source of truth.
  External design profiles and aesthetic beautification are forbidden; unknown
  values stay explicit `UNKNOWN`.
- Mode B (`design_inspired`): Loads curated on-demand profiles (attributed to
  VoltAgent/awesome-design-md, MIT license), supports brand overrides and token
  blending without contaminating Mode A artifacts.
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_engine  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PROFILE_REGISTRY_PATH = ROOT / "adapters" / "design-profiles" / "registry.json"

MODE_FAITHFUL = "faithful"
MODE_INSPIRED = "design_inspired"
VALID_DESIGN_MODES = (MODE_FAITHFUL, MODE_INSPIRED)

SCHEMA_DESIGN_TOKENS = "deepcloner-design-tokens/v1"


def load_profile_registry(path: Path | None = None) -> dict[str, Any]:
    reg_path = path or PROFILE_REGISTRY_PATH
    if not reg_path.is_file():
        return {"schema": "deepcloner-design-profile-registry/v1", "profiles": []}
    return json.loads(reg_path.read_text(encoding="utf-8"))


def get_design_profile(profile_id: str, registry_path: Path | None = None) -> dict[str, Any]:
    reg = load_profile_registry(registry_path)
    for prof in reg.get("profiles") or []:
        if prof.get("id") == profile_id:
            return prof
    raise ValueError(f"Unknown design profile ID: {profile_id!r}")


def _is_transparent(color: str | None) -> bool:
    c = str(color or "").strip().lower()
    return not c or c in ("transparent", "rgba(0, 0, 0, 0)", "none", "initial", "inherit")


def _extract_spacing_values(records: list[dict[str, Any]]) -> list[str]:
    vals: Counter[str] = Counter()
    for rec in records:
        nodes = rec.get("domTree") or []
        for n in nodes:
            st = n.get("style") or {}
            for prop in ("padding", "margin", "gap"):
                raw = str(st.get(prop) or "").strip()
                if raw and raw not in ("0px", "normal", "auto", "0px 0px"):
                    for token in raw.split():
                        if token.endswith(("px", "rem", "em")) and token != "0px":
                            vals[token] += 1
    return [k for k, _ in vals.most_common(12)]


def _extract_component_styles(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = {
        "button": [],
        "input": [],
        "navigation": [],
        "cardOrArticle": [],
        "header": [],
        "footer": [],
    }
    for rec in records:
        cs = rec.get("computedStyles") or {}
        if cs.get("header"):
            buckets["header"].append(cs["header"])
        if cs.get("footer"):
            buckets["footer"].append(cs["footer"])
        for n in rec.get("domTree") or []:
            tag = str(n.get("tag") or "").lower()
            st = n.get("style") or {}
            if not st:
                continue
            if tag == "button":
                buckets["button"].append(st)
            elif tag in ("input", "select", "textarea"):
                buckets["input"].append(st)
            elif tag == "nav":
                buckets["navigation"].append(st)
            elif tag == "article":
                buckets["cardOrArticle"].append(st)

    summary: dict[str, dict[str, Any]] = {}
    for comp, styles in buckets.items():
        if not styles:
            continue
        rep = styles[0]
        summary[comp] = {
            "countObserved": len(styles),
            "backgroundColor": rep.get("backgroundColor") or "UNKNOWN",
            "color": rep.get("color") or "UNKNOWN",
            "borderRadius": rep.get("borderRadius") or "UNKNOWN",
            "border": rep.get("border") or "UNKNOWN",
            "padding": rep.get("padding") or "UNKNOWN",
            "fontSize": rep.get("fontSize") or "UNKNOWN",
            "fontWeight": rep.get("fontWeight") or "UNKNOWN",
            "boxShadow": rep.get("boxShadow") or "UNKNOWN",
        }
    return summary


def build_design_intelligence(
    *,
    mode: str = MODE_FAITHFUL,
    records: list[dict[str, Any]] | None = None,
    profile_id: str | None = None,
    brand_overrides: dict[str, Any] | None = None,
    site_name: str = "Target Website",
    registry_path: Path | None = None,
) -> dict[str, Any]:
    """Build complete Design Intelligence tokens, docs, previews, and Evidence IDs."""
    if mode not in VALID_DESIGN_MODES:
        raise ValueError(f"Unsupported design mode: {mode!r}")

    if mode == MODE_FAITHFUL and profile_id:
        raise ValueError("Faithful Reconstruction mode (Mode A) strictly forbids external design profiles.")
    if mode == MODE_FAITHFUL and brand_overrides:
        raise ValueError("Faithful Reconstruction mode (Mode A) strictly forbids brand style overrides.")

    recs = list(records or [])
    evidence_records: list[dict[str, Any]] = []
    token_evidence_ids: list[str] = []

    profile_used: dict[str, Any] | None = None
    if mode == MODE_INSPIRED and profile_id:
        profile_used = get_design_profile(profile_id, registry_path)

    # Aggregate raw style signals from records
    font_families: Counter[str] = Counter()
    font_sizes_by_tag: dict[str, Counter[str]] = {"h1": Counter(), "h2": Counter(), "body": Counter(), "button": Counter()}
    bg_colors: Counter[str] = Counter()
    text_colors: Counter[str] = Counter()
    bg_by_theme: dict[str, Counter[str]] = {}
    text_by_theme: dict[str, Counter[str]] = {}
    radii: Counter[str] = Counter()
    shadows: Counter[str] = Counter()
    borders: Counter[str] = Counter()
    css_vars: dict[str, str] = {}
    media_queries: list[str] = []
    themes_seen: dict[str, dict[str, str]] = {}

    for rec in recs:
        url = str(rec.get("url") or "https://example.invalid" + str(rec.get("route") or "/"))
        route = str(rec.get("route") or "/")
        device = str(rec.get("device") or rec.get("profile") or "desktop-chromium")
        vp = rec.get("viewport") or (rec.get("runtimeMetadata") and {"width": rec["runtimeMetadata"].get("innerWidth", 1440), "height": rec["runtimeMetadata"].get("innerHeight", 900)}) or {"width": 1440, "height": 900}
        theme = str(rec.get("theme") or "light").lower()
        body_style = (rec.get("computedStyles") or {}).get("body") or {}
        themes_seen.setdefault(theme, {})
        bg_t = bg_by_theme.setdefault(theme, Counter())
        fg_t = text_by_theme.setdefault(theme, Counter())

        for k, v in (rec.get("cssVariables") or {}).items():
            css_vars[str(k)] = str(v)
        for mq in rec.get("mediaQueries") or []:
            if mq not in media_queries:
                media_queries.append(str(mq))

        if body_style:
            if not _is_transparent(body_style.get("backgroundColor")):
                c_bg = str(body_style["backgroundColor"])
                bg_colors[c_bg] += 5
                bg_t[c_bg] += 5
                themes_seen[theme]["background"] = c_bg
            if not _is_transparent(body_style.get("color")):
                c_fg = str(body_style["color"])
                text_colors[c_fg] += 5
                fg_t[c_fg] += 5
                themes_seen[theme]["text"] = c_fg
            if body_style.get("fontFamily"):
                font_families[str(body_style["fontFamily"])] += 5
            if body_style.get("fontSize"):
                font_sizes_by_tag["body"][str(body_style["fontSize"])] += 5

        for n in rec.get("domTree") or []:
            tag = str(n.get("tag") or "").lower()
            st = n.get("style") or {}
            ff = st.get("fontFamily")
            fs = st.get("fontSize")
            bg = st.get("backgroundColor")
            fg = st.get("color")
            br = st.get("borderRadius")
            bs = st.get("boxShadow")
            bd = st.get("border")
            if ff:
                font_families[str(ff)] += 1
            if tag in font_sizes_by_tag and fs:
                font_sizes_by_tag[tag][str(fs)] += 1
            if not _is_transparent(bg):
                bg_colors[str(bg)] += 1
                bg_t[str(bg)] += 1
                themes_seen[theme].setdefault("background", str(bg))
            if not _is_transparent(fg):
                text_colors[str(fg)] += 1
                fg_t[str(fg)] += 1
                themes_seen[theme].setdefault("text", str(fg))
            if br and br not in ("0px", "normal"):
                radii[str(br)] += 1
            if bs and bs != "none":
                shadows[str(bs)] += 1
            if bd and not str(bd).startswith("0px"):
                borders[str(bd)] += 1

        vp_w = vp.get("width", 0) if isinstance(vp, dict) else 0
        vp_h = vp.get("height", 0) if isinstance(vp, dict) else 0
        ev = evidence_engine.create_evidence_record(
            url=url,
            route=route,
            viewport=vp,
            device_profile=device,
            selector=f"document[theme={theme}][vp={vp_w}x{vp_h}]",
            component_ref=f"design-tokens:{theme}",
            observed_data={
                "cssVarCount": len(rec.get("cssVariables") or {}),
                "loadedFonts": rec.get("loadedFonts") or [],
                "theme": theme,
            },
            css_properties=body_style,
            interaction_state=str(rec.get("interactionState") or "default"),
            screenshot_ref=str(rec.get("screenshotRef") or ""),
            source="dom_inspector",
            corroborating_sources=["playwright_runtime"] if body_style else [],
        )
        evidence_records.append(ev)
        token_evidence_ids.append(ev["evidenceId"])

    if profile_used is not None:
        ev_prof = evidence_engine.create_evidence_record(
            url="https://github.com/VoltAgent/awesome-design-md",
            route=f"/{profile_used['id']}",
            viewport={"width": 1440, "height": 900},
            device_profile="design-profile-registry",
            selector=":root",
            component_ref=f"profile:{profile_used['id']}",
            observed_data={
                "profileId": profile_used["id"],
                "sourceRef": profile_used["sourceRef"],
                "license": profile_used["license"],
                "version": profile_used["version"],
            },
            css_properties={},
            interaction_state="default",
            source="inferred",
            verification_status="INFERRED",
            inference_explanation=f"Design-Inspired Generation (Mode B) applying MIT profile {profile_used['id']}.",
        )
        evidence_records.append(ev_prof)
        token_evidence_ids.append(ev_prof["evidenceId"])

    def _top_or_unknown(counter: Counter[str], n: int = 1) -> Any:
        if not counter:
            return "UNKNOWN" if n == 1 else []
        if n == 1:
            return counter.most_common(1)[0][0]
        return [k for k, _ in counter.most_common(n)]

    spacing_scale = _extract_spacing_values(recs)
    comp_styles = _extract_component_styles(recs)

    if mode == MODE_FAITHFUL:
        primary_font = _top_or_unknown(font_families, 1)
        accent = (comp_styles.get("button") or {}).get("backgroundColor") or "UNKNOWN"
        colors_section: dict[str, Any] = {}
        if "light" in themes_seen or not themes_seen:
            l_bg_cnt = bg_by_theme.get("light", Counter())
            l_fg_cnt = text_by_theme.get("light", Counter())
            light_surface = themes_seen.get("light", {}).get("background") or _top_or_unknown(l_bg_cnt, 1)
            light_text = themes_seen.get("light", {}).get("text") or _top_or_unknown(l_fg_cnt, 1)
            colors_section["light"] = {
                "background": light_surface,
                "surface": _top_or_unknown(l_bg_cnt, 3)[1] if len(l_bg_cnt) > 1 else "UNKNOWN",
                "text": light_text,
                "primaryAccent": accent,
                "paletteObserved": _top_or_unknown(l_bg_cnt, 8),
                "textPaletteObserved": _top_or_unknown(l_fg_cnt, 6),
            }
        if "dark" in themes_seen:
            d_bg_cnt = bg_by_theme.get("dark", Counter())
            d_fg_cnt = text_by_theme.get("dark", Counter())
            colors_section["dark"] = {
                "background": themes_seen["dark"].get("background") or _top_or_unknown(d_bg_cnt, 1),
                "text": themes_seen["dark"].get("text") or _top_or_unknown(d_fg_cnt, 1),
                "primaryAccent": accent,
                "paletteObserved": _top_or_unknown(d_bg_cnt, 8),
                "textPaletteObserved": _top_or_unknown(d_fg_cnt, 6),
            }
        typography_section = {
            "primaryFontFamily": primary_font,
            "familiesObserved": _top_or_unknown(font_families, 5),
            "scale": {
                k: _top_or_unknown(cnt, 1)
                for k, cnt in font_sizes_by_tag.items()
            },
        }
        spacing_section = {"observedValues": spacing_scale}
        shapes_section = {
            "radiiObserved": _top_or_unknown(radii, 6),
            "bordersObserved": _top_or_unknown(borders, 5),
            "shadowsObserved": _top_or_unknown(shadows, 5),
        }
    else:
        ptok = (profile_used or {}).get("tokens") or {}
        colors_section = json.loads(json.dumps(ptok.get("colors") or {}))
        # Merge any observed base colors or explicit brand overrides
        if brand_overrides:
            for k, v in (brand_overrides.get("colors") or {}).items():
                colors_section.setdefault("light", {})[k] = v
        if not colors_section:
            colors_section = {
                "light": {
                    "background": _top_or_unknown(bg_colors, 1),
                    "text": _top_or_unknown(text_colors, 1),
                    "primary": (comp_styles.get("button") or {}).get("backgroundColor") or "#2563eb",
                }
            }
        typography_section = dict(ptok.get("typography") or {})
        if not typography_section and font_families:
            typography_section = {"sans": _top_or_unknown(font_families, 1)}
        if brand_overrides and brand_overrides.get("typography"):
            typography_section.update(brand_overrides["typography"])
        spacing_section = dict(ptok.get("spacing") or {"observedValues": spacing_scale})
        shapes_section = dict(ptok.get("shapes") or {"radiiObserved": _top_or_unknown(radii, 6)})

    breakpoints = sorted({
        int(m.group(1))
        for mq in media_queries
        for m in [re.search(r"(?:min|max)-width\s*:\s*(\d+)px", mq)]
        if m
    })

    tokens_doc: dict[str, Any] = {
        "schema": SCHEMA_DESIGN_TOKENS,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "externalProfileApplied": profile_used["id"] if profile_used else None,
        "externalProfileAttribution": {
            "sourceRef": profile_used["sourceRef"],
            "license": profile_used["license"],
            "version": profile_used["version"],
        } if profile_used else None,
        "siteName": site_name,
        "cssVariables": css_vars,
        "colors": colors_section,
        "typography": typography_section,
        "spacing": spacing_section,
        "elevationAndShapes": shapes_section,
        "components": comp_styles,
        "responsive": {
            "mediaQueries": media_queries,
            "breakpointsPx": breakpoints,
            "themesObserved": sorted(colors_section.keys()),
        },
        "evidenceIds": token_evidence_ids,
    }

    has_sufficient_light_preview = bool(
        isinstance(colors_section.get("light"), dict)
        and colors_section["light"].get("background") not in (None, "UNKNOWN", "")
        and colors_section["light"].get("text") not in (None, "UNKNOWN", "")
    )
    has_dark_preview = bool(
        isinstance(colors_section.get("dark"), dict)
        and colors_section["dark"].get("background") not in (None, "UNKNOWN", "")
        and colors_section["dark"].get("text") not in (None, "UNKNOWN", "")
    )

    preview_html = _render_preview_html(tokens_doc, theme="light") if has_sufficient_light_preview else None
    preview_dark_html = _render_preview_html(tokens_doc, theme="dark") if has_dark_preview else None

    design_md = _render_design_md(tokens_doc)
    comp_md = _render_component_inventory_md(tokens_doc)
    typo_md = _render_typography_md(tokens_doc)
    theme_md = _render_theme_spec_md(tokens_doc)
    emap = evidence_engine.build_evidence_map(evidence_records)

    return {
        "tokens": tokens_doc,
        "designMd": design_md,
        "componentInventoryMd": comp_md,
        "typographyMd": typo_md,
        "themeSpecMd": theme_md,
        "previewHtml": preview_html,
        "previewDarkHtml": preview_dark_html,
        "evidenceMap": emap,
    }


def _render_design_md(tok: dict[str, Any]) -> str:
    mode_label = (
        "Mode A — Faithful Reconstruction (original site tokens only; unknowns marked `UNKNOWN`)"
        if tok["mode"] == MODE_FAITHFUL
        else f"Mode B — Design-Inspired Generation (profile: `{tok.get('externalProfileApplied')}`)"
    )
    lines = [
        f"# DESIGN.md — {tok['siteName']}",
        "",
        f"- **Mode**: {mode_label}",
        f"- **Evidence IDs**: `{', '.join(tok.get('evidenceIds') or []) or 'NONE'}`",
    ]
    if tok.get("externalProfileAttribution"):
        attr = tok["externalProfileAttribution"]
        lines.append(f"- **Attribution**: `{attr['sourceRef']}` (`{attr['license']}`, `v{attr['version']}`)")

    lines.extend(["", "## Colors", "```json", json.dumps(tok["colors"], indent=2), "```"])
    lines.extend(["", "## Typography", "```json", json.dumps(tok["typography"], indent=2), "```"])
    lines.extend(["", "## Layout & Spacing", "```json", json.dumps(tok["spacing"], indent=2), "```"])
    lines.extend(["", "## Elevation, Borders & Shapes", "```json", json.dumps(tok["elevationAndShapes"], indent=2), "```"])
    lines.extend(["", "## Responsive & Themes", f"- **Themes**: `{', '.join(tok['responsive']['themesObserved'])}`", f"- **Breakpoints (px)**: `{tok['responsive']['breakpointsPx']}`"])
    lines.extend(["", "## Do's and Don'ts"])
    if tok["mode"] == MODE_FAITHFUL:
        lines.extend([
            "- **Do**: Reproduce observed colors, spacing, radii, and fonts verbatim using linked `evidenceIds`.",
            "- **Don't**: Apply external design presets or invent values for any field marked `UNKNOWN`.",
        ])
    else:
        lines.extend([
            "- **Do**: Apply cohesive tokens across surfaces, text hierarchy, buttons, and cards cleanly.",
            "- **Don't**: Claim Mode B aesthetic choices represent original site ground truth in Mode A.",
        ])
    return "\n".join(lines) + "\n"


def _render_component_inventory_md(tok: dict[str, Any]) -> str:
    lines = ["# Component Design Inventory", ""]
    comps = tok.get("components") or {}
    if not comps:
        lines.append("No observed component style snapshots yet.")
    else:
        lines.extend([
            "| Component | Observed Count | Background | Text | Radius | Padding | Font Size |",
            "|---|---:|---|---|---|---|---|",
        ])
        for name, spec in comps.items():
            lines.append(
                f"| `{name}` | {spec['countObserved']} | `{spec['backgroundColor']}` | `{spec['color']}` | `{spec['borderRadius']}` | `{spec['padding']}` | `{spec['fontSize']}` |"
            )
    return "\n".join(lines) + "\n"


def _render_typography_md(tok: dict[str, Any]) -> str:
    return "# Typography Specification\n\n```json\n" + json.dumps(tok["typography"], indent=2) + "\n```\n"


def _render_theme_spec_md(tok: dict[str, Any]) -> str:
    return "# Theme & Breakpoint Specification\n\n```json\n" + json.dumps({"colors": tok["colors"], "responsive": tok["responsive"]}, indent=2) + "\n```\n"


def _render_preview_html(tok: dict[str, Any], theme: str = "light") -> str:
    palette = (tok["colors"].get(theme) or tok["colors"].get("light") or {})
    bg = html_lib.escape(str(palette.get("background") or "#ffffff"))
    surface = html_lib.escape(str(palette.get("surface") or bg))
    fg = html_lib.escape(str(palette.get("text") or "#111111"))
    accent = html_lib.escape(str(palette.get("primary") or palette.get("primaryAccent") or "#2563eb"))
    typo = tok.get("typography") or {}
    font = html_lib.escape(str(typo.get("primaryFontFamily") or typo.get("sans") or "system-ui, sans-serif"))
    title = html_lib.escape(f"{tok['siteName']} — {theme.title()} Design Preview")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{title}</title>
<style>
  body {{ margin: 0; padding: 32px; background: {bg}; color: {fg}; font-family: {font}; }}
  .card {{ background: {surface}; border: 1px solid rgba(128,128,128,0.25); border-radius: 8px; padding: 24px; max-width: 720px; }}
  .btn {{ display: inline-block; padding: 10px 16px; border-radius: 6px; background: {accent}; color: #ffffff; text-decoration: none; font-weight: 600; }}
</style>
</head>
<body>
  <main class="card">
    <h1>{title}</h1>
    <p>Generated strictly from <code>design-tokens.json</code> ({html_lib.escape(tok['mode'])} mode).</p>
    <a class="btn" href="#tokens">Primary Action</a>
  </main>
</body>
</html>
"""


def write_design_artifacts(design: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "DESIGN.md").write_text(design["designMd"], encoding="utf-8")
    (out_dir / "design-tokens.json").write_text(json.dumps(design["tokens"], indent=2) + "\n", encoding="utf-8")
    (out_dir / "component-inventory.md").write_text(design["componentInventoryMd"], encoding="utf-8")
    (out_dir / "typography.md").write_text(design["typographyMd"], encoding="utf-8")
    (out_dir / "theme-spec.md").write_text(design["themeSpecMd"], encoding="utf-8")
    (out_dir / "evidence-map.json").write_text(json.dumps(design["evidenceMap"], indent=2) + "\n", encoding="utf-8")
    preview_path = out_dir / "preview.html"
    if design["previewHtml"]:
        preview_path.write_text(design["previewHtml"], encoding="utf-8")
    elif preview_path.exists():
        preview_path.unlink()

    preview_dark_path = out_dir / "preview-dark.html"
    if design["previewDarkHtml"]:
        preview_dark_path.write_text(design["previewDarkHtml"], encoding="utf-8")
    elif preview_dark_path.exists():
        preview_dark_path.unlink()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=VALID_DESIGN_MODES, default=MODE_FAITHFUL)
    ap.add_argument("--input", type=Path, help="Evidence records JSON file")
    ap.add_argument("--profile", help="Design-inspired profile ID (Mode B only)")
    ap.add_argument("--site-name", default="Target Website")
    ap.add_argument("--out-dir", required=True, type=Path)
    args = ap.parse_args(argv)

    records: list[dict[str, Any]] = []
    if args.input and args.input.is_file():
        raw = json.loads(args.input.read_text(encoding="utf-8"))
        records = raw if isinstance(raw, list) else (raw.get("records") or [])

    res = build_design_intelligence(
        mode=args.mode,
        records=records,
        profile_id=args.profile,
        site_name=args.site_name,
    )
    write_design_artifacts(res, args.out_dir)
    print(json.dumps({"mode": args.mode, "profile": args.profile, "previewLight": bool(res["previewHtml"]), "previewDark": bool(res["previewDarkHtml"])}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
