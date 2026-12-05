#!/usr/bin/env python3
"""DeepCloner Accessibility & Performance Intelligence Engine (Phase 10).

Evaluates Semantic HTML, ARIA, keyboard focus, color contrast, form labels,
accessible names, WCAG targets (A/AA/AAA), and Performance / Core Web Vitals
(LCP, INP, CLS, image optimization, lazy loading, JS/CSS weight, render-blocking
resources, caching) without trading away visual fidelity.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_engine  # noqa: E402

SCHEMA_A11Y = "deepcloner-accessibility-intel/v1"
SCHEMA_PERF = "deepcloner-performance-intel/v1"

HEX_COLOR_RE = re.compile(r"^#([0-9a-f]{3}|[0-9a-f]{6})$", re.I)
RGB_COLOR_RE = re.compile(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", re.I)


def parse_css_color(raw: str | None) -> tuple[int, int, int] | None:
    s = str(raw or "").strip()
    m_hex = HEX_COLOR_RE.match(s)
    if m_hex:
        h = m_hex.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m_rgb = RGB_COLOR_RE.match(s)
    if m_rgb:
        return int(m_rgb.group(1)), int(m_rgb.group(2)), int(m_rgb.group(3))
    named = {"black": (0, 0, 0), "white": (255, 255, 255)}
    return named.get(s.lower())


def contrast_ratio(fg: str, bg: str) -> float | None:
    """Compute WCAG 2.x contrast ratio between fg and bg colors."""
    c1 = parse_css_color(fg)
    c2 = parse_css_color(bg)
    if not c1 or not c2:
        return None

    def _rel_lum(rgb: tuple[int, int, int]) -> float:
        vals = []
        for ch in rgb:
            v = ch / 255.0
            vals.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
        return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]

    l1, l2 = _rel_lum(c1), _rel_lum(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


class _A11yPerfHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.has_lang = False
        self.landmarks: set[str] = set()
        self.headings: list[int] = []
        self.positive_tabindex: list[str] = []
        self.label_for_ids: set[str] = set()
        self.inputs: list[dict[str, Any]] = []
        self.buttons: list[dict[str, Any]] = []
        self.render_blocking_scripts: list[str] = []
        self.render_blocking_styles: list[str] = []
        self.images: list[dict[str, Any]] = []
        self._in_head = False
        self._in_label = False
        self._label_has_input = False
        self._in_button = False
        self._button_text: list[str] = []
        self._cur_btn: dict[str, Any] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        a = {k.lower(): (v or "") for k, v in attrs}
        if t == "html" and a.get("lang", "").strip():
            self.has_lang = True
        if t == "head":
            self._in_head = True
        if t in ("header", "nav", "main", "footer") or a.get("role") in ("banner", "navigation", "main", "contentinfo"):
            self.landmarks.add(a.get("role") or t)
        if t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.headings.append(int(t[1]))
        ti = a.get("tabindex", "").strip()
        if ti.isdigit() and int(ti) > 0:
            self.positive_tabindex.append(f"{t}[tabindex={ti}]")
        if t == "label":
            self._in_label = True
            self._label_has_input = False
            if a.get("for"):
                self.label_for_ids.add(a["for"])
        if t in ("input", "select", "textarea"):
            if a.get("type", "").lower() not in ("hidden", "submit", "button"):
                has_accessible = bool(a.get("aria-label") or a.get("aria-labelledby") or (self._in_label) or (a.get("id") and a["id"] in self.label_for_ids))
                self.inputs.append({"tag": t, "id": a.get("id", ""), "hasLabel": has_accessible})
        if t == "button":
            self._in_button = True
            self._button_text = []
            self._cur_btn = {"ariaLabel": a.get("aria-label", "")}
        if t == "img":
            self.images.append({"src": a.get("src", ""), "alt": a.get("alt"), "loading": a.get("loading", "eager")})
        if self._in_head:
            if t == "script" and a.get("src") and ("defer" not in a and "async" not in a and a.get("type") != "module"):
                self.render_blocking_scripts.append(a["src"])
            if t == "link" and a.get("rel", "").lower() == "stylesheet" and a.get("href"):
                self.render_blocking_styles.append(a["href"])

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "head":
            self._in_head = False
        elif t == "label":
            self._in_label = False
        elif t == "button" and self._in_button:
            self._in_button = False
            txt = " ".join("".join(self._button_text).split())
            self.buttons.append({"text": txt, "ariaLabel": self._cur_btn.get("ariaLabel", "")})

    def handle_data(self, data: str) -> None:
        if self._in_button:
            self._button_text.append(data)


def analyze_accessibility(
    *,
    html: str,
    url: str = "https://example.invalid/",
    route: str = "/",
    wcag_target: str = "AA",
    dom_record: dict[str, Any] | None = None,
    external_axe_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Audit semantic HTML, ARIA, keyboard/focus, contrast, labels, and accessible names."""
    parser = _A11yPerfHtmlParser()
    parser.feed(html or "")

    issues: list[dict[str, Any]] = []
    min_contrast = 7.0 if wcag_target == "AAA" else 4.5

    if not parser.has_lang:
        issues.append({"rule": "html-has-lang", "severity": "HIGH", "wcag": "3.1.1", "detail": "Missing lang attribute on <html>."})
    if "main" not in parser.landmarks:
        issues.append({"rule": "landmark-main", "severity": "MEDIUM", "wcag": "1.3.1", "detail": "Missing <main> or role='main' landmark."})
    if parser.headings and parser.headings[0] > 1:
        issues.append({"rule": "heading-order", "severity": "MEDIUM", "wcag": "1.3.1", "detail": f"First heading is h{parser.headings[0]} instead of h1."})
    else:
        for a, b in zip(parser.headings, parser.headings[1:]):
            if b - a > 1:
                issues.append({"rule": "heading-order", "severity": "MEDIUM", "wcag": "1.3.1", "detail": f"Skipped heading level h{a} -> h{b}."})
                break
    if parser.positive_tabindex:
        issues.append({"rule": "tabindex-positive", "severity": "HIGH", "wcag": "2.4.3", "detail": f"Positive tabindex disrupts focus order: {', '.join(parser.positive_tabindex[:5])}"})
    unlabeled_inputs = [i for i in parser.inputs if not i["hasLabel"]]
    if unlabeled_inputs:
        issues.append({"rule": "form-label", "severity": "HIGH", "wcag": "1.3.1", "detail": f"{len(unlabeled_inputs)} form control(s) lack accessible label."})
    unnamed_buttons = [b for b in parser.buttons if not b["text"] and not b["ariaLabel"]]
    if unnamed_buttons:
        issues.append({"rule": "button-name", "severity": "HIGH", "wcag": "4.1.2", "detail": f"{len(unnamed_buttons)} button(s) lack accessible text/aria-label."})
    missing_alt = [im for im in parser.images if im["alt"] is None]
    if missing_alt:
        issues.append({"rule": "img-alt", "severity": "HIGH", "wcag": "1.1.1", "detail": f"{len(missing_alt)} <img> missing alt attribute."})

    # Color contrast audit from computedStyles or domTree
    body_style = ((dom_record or {}).get("computedStyles") or {}).get("body") or {}
    if body_style.get("color") and body_style.get("backgroundColor"):
        ratio = contrast_ratio(str(body_style["color"]), str(body_style["backgroundColor"]))
        if ratio is not None and ratio < min_contrast:
            issues.append({
                "rule": "color-contrast",
                "severity": "HIGH",
                "wcag": "1.4.3",
                "detail": f"Body contrast ratio {ratio}:1 is below WCAG {wcag_target} target ({min_contrast}:1).",
            })

    axe_violations = None
    if isinstance(external_axe_report, dict):
        if "violations" in external_axe_report and isinstance(external_axe_report["violations"], int):
            axe_violations = external_axe_report["violations"]
        elif isinstance(external_axe_report.get("violations"), list):
            axe_violations = len(external_axe_report["violations"])

    status = "FAIL" if (issues or (axe_violations is not None and axe_violations > 0)) else "PASS"
    ev = evidence_engine.create_evidence_record(
        url=url,
        route=route,
        viewport={"width": 1440, "height": 900},
        device_profile="a11y-auditor",
        selector="document",
        component_ref="accessibility",
        observed_data={"issueCount": len(issues), "wcagTarget": wcag_target, "axeViolations": axe_violations},
        source="static_analysis",
        corroborating_sources=["dom_inspector"] if dom_record else [],
    )
    return {
        "schema": SCHEMA_A11Y,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "evidenceId": ev["evidenceId"],
        "wcagTarget": wcag_target,
        "status": status,
        "issueCount": len(issues),
        "axeViolations": axe_violations,
        "issues": issues,
    }


def analyze_performance(
    *,
    html: str,
    url: str = "https://example.invalid/",
    route: str = "/",
    dom_record: dict[str, Any] | None = None,
    web_vitals: dict[str, float] | None = None,
    bundle_metrics: dict[str, Any] | None = None,
    strict_visual_fidelity: bool = True,
) -> dict[str, Any]:
    """Audit CWV (LCP/INP/CLS), image sizing, lazy-loading, JS/CSS weight, render-blocking & caching."""
    parser = _A11yPerfHtmlParser()
    parser.feed(html or "")

    findings: list[dict[str, Any]] = []
    if parser.render_blocking_scripts:
        findings.append({
            "category": "render_blocking_script",
            "severity": "MEDIUM",
            "detail": f"{len(parser.render_blocking_scripts)} synchronous <script> in <head> without defer/async/module.",
        })

    imgs = (dom_record or {}).get("images") or []
    oversized = []
    missing_lazy = []
    for idx, im in enumerate(imgs):
        nw = int(im.get("naturalWidth") or 0)
        rw = int((im.get("box") or {}).get("width") or 0)
        ry = int((im.get("box") or {}).get("y") or 0)
        if nw > 0 and rw > 0 and nw > rw * 2.2:
            oversized.append(im.get("src") or f"img[{idx}]")
        if ry > 900 and im.get("loading") != "lazy":
            missing_lazy.append(im.get("src") or f"img[{idx}]")
    if oversized:
        findings.append({"category": "oversized_images", "severity": "MEDIUM", "detail": f"{len(oversized)} image(s) served >2.2x rendered width."})
    if missing_lazy:
        findings.append({"category": "missing_lazy_loading", "severity": "LOW", "detail": f"{len(missing_lazy)} below-fold image(s) lack loading='lazy'."})

    bm = bundle_metrics or {}
    js_kb = bm.get("jsBytes", 0) / 1024 if isinstance(bm.get("jsBytes"), (int, float)) else None
    css_kb = bm.get("cssBytes", 0) / 1024 if isinstance(bm.get("cssBytes"), (int, float)) else None
    cache_ok = bm.get("cacheControlPresent")
    if js_kb is not None and js_kb > 350:
        findings.append({"category": "large_js_bundle", "severity": "HIGH", "detail": f"Total JS transfer {js_kb:.1f} KB exceeds 350 KB budget."})
    if cache_ok is False:
        findings.append({"category": "missing_cache_headers", "severity": "LOW", "detail": "Static assets lack Cache-Control caching header."})

    wv = web_vitals or {}
    vitals_status = "NOT_TESTED"
    lcp = wv.get("lcpMs") if isinstance(wv, dict) else None
    inp = wv.get("inpMs") if isinstance(wv, dict) else None
    cls = wv.get("cls") if isinstance(wv, dict) else None
    has_lcp = isinstance(lcp, (int, float)) and not isinstance(lcp, bool)
    has_inp = isinstance(inp, (int, float)) and not isinstance(inp, bool)
    has_cls = isinstance(cls, (int, float)) and not isinstance(cls, bool)
    if has_lcp or has_inp or has_cls:
        vitals_fail = False
        if has_lcp and float(lcp) > 2500:
            findings.append({"category": "lcp_slow", "severity": "HIGH", "detail": f"LCP {lcp}ms > 2500ms budget."})
            vitals_fail = True
        if has_inp and float(inp) > 200:
            findings.append({"category": "inp_slow", "severity": "HIGH", "detail": f"INP {inp}ms > 200ms budget."})
            vitals_fail = True
        if has_cls and float(cls) > 0.1:
            findings.append({"category": "cls_high", "severity": "HIGH", "detail": f"CLS {cls} > 0.10 budget."})
            vitals_fail = True
        vitals_status = "FAIL" if vitals_fail else "PASS"

    high_issues = [f for f in findings if f["severity"] == "HIGH"]
    overall = "FAIL" if (high_issues or vitals_status == "FAIL") else ("PASS" if vitals_status == "PASS" else "NOT_TESTED")
    ev = evidence_engine.create_evidence_record(
        url=url,
        route=route,
        viewport={"width": 1440, "height": 900},
        device_profile="perf-auditor",
        selector="document",
        component_ref="performance",
        observed_data={"vitalsStatus": vitals_status, "webVitals": wv, "jsKb": js_kb, "cssKb": css_kb},
        source="playwright_runtime" if wv else "static_analysis",
    )
    return {
        "schema": SCHEMA_PERF,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "evidenceId": ev["evidenceId"],
        "status": overall,
        "webVitalsStatus": vitals_status,
        "webVitals": wv,
        "strictVisualFidelityGuard": strict_visual_fidelity,
        "findings": findings,
    }


def write_a11y_perf_artifacts(a11y: dict[str, Any], perf: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "accessibility-report.json").write_text(json.dumps(a11y, indent=2) + "\n", encoding="utf-8")
    (out_dir / "performance-report.json").write_text(json.dumps(perf, indent=2) + "\n", encoding="utf-8")

    a_lines = [
        "# Accessibility Intelligence Report",
        "",
        f"- **Status**: `{a11y['status']}` (WCAG Target: `{a11y['wcagTarget']}`)",
        f"- **Evidence ID**: `{a11y['evidenceId']}`",
        f"- **Issues Found**: {a11y['issueCount']}",
        "",
    ]
    if a11y["issues"]:
        a_lines.extend(["| Rule | Severity | WCAG | Detail |", "|---|---|---|---|"])
        for i in a11y["issues"]:
            a_lines.append(f"| `{i['rule']}` | `{i['severity']}` | `{i['wcag']}` | {i['detail']} |")
    else:
        a_lines.append("Zero accessibility violations detected across checked semantics, ARIA, labels, and contrast.")
    (out_dir / "accessibility-report.md").write_text("\n".join(a_lines) + "\n", encoding="utf-8")

    p_lines = [
        "# Performance Intelligence Report",
        "",
        f"- **Overall Status**: `{perf['status']}` (Web Vitals runtime: `{perf['webVitalsStatus']}`)",
        f"- **Evidence ID**: `{perf['evidenceId']}`",
        "- **Fidelity Guard**: Optimizations must not compromise observed visual layout, fonts, or exact assets in strict mode.",
        "",
    ]
    if perf["findings"]:
        p_lines.extend(["| Category | Severity | Detail |", "|---|---|---|"])
        for f in perf["findings"]:
            p_lines.append(f"| `{f['category']}` | `{f['severity']}` | {f['detail']} |")
    else:
        p_lines.append("No performance budget violations detected.")
    (out_dir / "performance-report.md").write_text("\n".join(p_lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--html", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--wcag", default="AA", choices=("A", "AA", "AAA"))
    args = ap.parse_args(argv)
    html_text = args.html.read_text(encoding="utf-8")
    a11y = analyze_accessibility(html=html_text, wcag_target=args.wcag)
    perf = analyze_performance(html=html_text)
    write_a11y_perf_artifacts(a11y, perf, args.out_dir)
    print(json.dumps({"a11y": a11y["status"], "perf": perf["status"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
