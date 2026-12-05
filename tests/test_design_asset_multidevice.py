import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import adaptive_ui  # noqa: E402
import asset_pipeline  # noqa: E402
import design_intel  # noqa: E402
import device_profiles  # noqa: E402
import evidence_engine  # noqa: E402


def _sample_record(*, theme: str = "light", route: str = "/") -> dict:
    bg = "rgb(20, 20, 22)" if theme == "dark" else "rgb(255, 255, 255)"
    fg = "rgb(245, 245, 247)" if theme == "dark" else "rgb(17, 24, 39)"
    return {
        "url": f"https://example.com{route}",
        "route": route,
        "device": "desktop-chromium",
        "theme": theme,
        "interactionState": "default",
        "viewport": {"width": 1440, "height": 900},
        "cssVariables": {"--brand": "#2563eb"},
        "mediaQueries": ["(max-width: 768px)", "(min-width: 1024px)"],
        "loadedFonts": [{"family": "Inter", "weight": "400", "style": "normal"}],
        "computedStyles": {
            "body": {"backgroundColor": bg, "color": fg, "fontFamily": "Inter, sans-serif", "fontSize": "16px"},
            "header": {"backgroundColor": bg, "color": fg, "fontFamily": "Inter, sans-serif", "fontSize": "14px", "borderRadius": "0px", "border": "1px solid #e5e7eb", "padding": "16px", "fontWeight": "600", "boxShadow": "none"},
        },
        "domTree": [
            {"tag": "h1", "style": {"fontFamily": "Inter, sans-serif", "fontSize": "36px", "color": fg, "backgroundColor": "transparent", "padding": "0px", "margin": "0px 0px 16px"}},
            {"tag": "button", "style": {"fontFamily": "Inter, sans-serif", "fontSize": "15px", "color": "#ffffff", "backgroundColor": "#2563eb", "borderRadius": "8px", "padding": "10px 16px", "fontWeight": "600", "boxShadow": "0 1px 2px rgba(0,0,0,0.1)", "border": "0px"}},
        ],
        "images": [
            {"src": "https://cdn.example.com/hero-1200x800.jpg", "srcset": "hero-600.jpg 600w, hero-1200.jpg 1200w", "loading": "lazy", "naturalWidth": 1200, "naturalHeight": 800, "box": {"x": 0, "y": 100, "width": 600, "height": 400}},
            {"src": "https://cdn.example.com/hero-thumb.jpg", "naturalWidth": 120, "naturalHeight": 120, "box": {"x": 0, "y": 550, "width": 120, "height": 120}},
        ],
        "svgs": [{"width": "24", "height": "24", "viewBox": "0 0 24 24", "className": "icon-cart"}],
        "videos": [{"src": "https://cdn.example.com/intro.mp4", "preload": "none", "box": {"x": 0, "y": 700, "width": 640, "height": 360}}],
    }


class DesignAssetMultiDeviceTests(unittest.TestCase):
    def test_design_mode_a_faithful_isolation_and_unknown_preservation(self):
        with self.assertRaises(ValueError):
            design_intel.build_design_intelligence(
                mode=design_intel.MODE_FAITHFUL,
                records=[_sample_record()],
                profile_id="linear-precision",
            )

        res = design_intel.build_design_intelligence(mode=design_intel.MODE_FAITHFUL, records=[_sample_record(theme="light")])
        self.assertIsNone(res["tokens"]["externalProfileApplied"])
        self.assertIsNotNone(res["previewHtml"])
        self.assertIsNone(res["previewDarkHtml"])  # No dark evidence -> no dark preview fabricated
        self.assertEqual(evidence_engine.validate_evidence_map(res["evidenceMap"]), [])

        # Missing evidence leaves unknown explicitly tagged UNKNOWN
        empty_res = design_intel.build_design_intelligence(mode=design_intel.MODE_FAITHFUL, records=[])
        self.assertEqual(empty_res["tokens"]["colors"]["light"]["background"], "UNKNOWN")
        self.assertIsNone(empty_res["previewHtml"])

        # Dark-only capture produces dark preview ONLY, and dual light+dark avoids duplicate evidenceIds
        dark_only = design_intel.build_design_intelligence(mode=design_intel.MODE_FAITHFUL, records=[_sample_record(theme="dark")])
        self.assertIsNone(dark_only["previewHtml"])
        self.assertIsNotNone(dark_only["previewDarkHtml"])
        self.assertEqual(dark_only["tokens"]["responsive"]["themesObserved"], ["dark"])

        both = design_intel.build_design_intelligence(
            mode=design_intel.MODE_FAITHFUL,
            records=[_sample_record(theme="light"), _sample_record(theme="dark")],
        )
        self.assertEqual(evidence_engine.validate_evidence_map(both["evidenceMap"]), [])
        # Mixed captures must keep light background light and dark background dark
        self.assertEqual(both["tokens"]["colors"]["light"]["background"], "rgb(255, 255, 255)")
        self.assertEqual(both["tokens"]["colors"]["dark"]["background"], "rgb(20, 20, 22)")

        # Two same-theme captures at different widths on same device produce unique evidenceIds
        vp1 = _sample_record(theme="light")
        vp1["viewport"] = {"width": 800, "height": 600}
        vp2 = _sample_record(theme="light")
        vp2["viewport"] = {"width": 1000, "height": 600}
        multi_vp = design_intel.build_design_intelligence(mode=design_intel.MODE_FAITHFUL, records=[vp1, vp2])
        self.assertEqual(evidence_engine.validate_evidence_map(multi_vp["evidenceMap"]), [])

        # Re-writing light-only into the same dir must remove stale preview-dark.html
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            design_intel.write_design_artifacts(both, out)
            self.assertTrue((out / "preview-dark.html").is_file())
            design_intel.write_design_artifacts(res, out)
            self.assertFalse((out / "preview-dark.html").exists())

    def test_design_mode_b_inspired_profiles_and_attribution(self):
        res = design_intel.build_design_intelligence(
            mode=design_intel.MODE_INSPIRED,
            profile_id="anthropic-editorial",
            brand_overrides={"colors": {"primary": "#ff5500"}},
            site_name="Demo Brand",
        )
        self.assertEqual(res["tokens"]["externalProfileApplied"], "anthropic-editorial")
        self.assertEqual(res["tokens"]["externalProfileAttribution"]["license"], "MIT")
        self.assertEqual(res["tokens"]["colors"]["light"]["primary"], "#ff5500")
        self.assertIsNotNone(res["previewHtml"])
        self.assertIsNotNone(res["previewDarkHtml"])
        self.assertIn("awesome-design-md", res["designMd"])

        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            design_intel.write_design_artifacts(res, out)
            for fname in ("DESIGN.md", "design-tokens.json", "component-inventory.md", "typography.md", "theme-spec.md", "preview.html", "preview-dark.html", "evidence-map.json"):
                self.assertTrue((out / fname).is_file())

    def test_asset_media_intelligence_classification_and_usage(self):
        res = asset_pipeline.analyze_media_assets(records=[_sample_record(route="/"), _sample_record(route="/shop")])
        inv = res["assetInventory"]
        self.assertTrue(inv["autoDownloadForbidden"])
        self.assertGreaterEqual(inv["countsByType"].get("image", 0), 2)
        self.assertEqual(inv["countsByType"].get("icon"), 1)
        self.assertEqual(inv["countsByType"].get("video"), 1)
        self.assertEqual(inv["countsByType"].get("font"), 1)

        with tempfile.TemporaryDirectory() as td:
            asset_pipeline.write_asset_intelligence_artifacts(res, Path(td))
            for fname in ("asset-inventory.json", "asset-mapping.md", "asset-usage-report.md"):
                self.assertTrue((Path(td) / fname).is_file())

    def test_multidevice_laptop_profile_and_overflow_touch_target_checks(self):
        laptop = device_profiles.get_profile("laptop")
        self.assertEqual(laptop["viewport"], {"width": 1280, "height": 800})
        snaps = [
            {
                "device": "desktop-chromium",
                "browser": "chromium",
                "viewport": {"width": 1440, "height": 900},
                "navigationItems": ["Home", "Catalog"],
                "componentHierarchy": ["header", "main", "footer"],
                "cssBreakpoints": [768, 1200],
            },
            {
                "device": "iphone",
                "browser": "webkit",
                "viewport": {"width": 390, "height": 844},
                "navigationItems": ["Home", "Catalog"],
                "componentHierarchy": ["header", "main", "footer"],
                "cssBreakpoints": [768, 1200],
                "horizontalOverflow": True,
                "touchTargets": [{"tag": "button", "width": 18, "height": 18, "visible": True}],
            },
        ]
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            adaptive_ui.generate_multi_device_artifacts(snaps, out)
            written = adaptive_ui.write_responsive_artifacts(snaps, out)
            for fname in ("device-matrix.json", "responsive-spec.md", "responsive-report.md"):
                self.assertIn(fname, written)
                self.assertTrue((out / fname).is_file())
            matrix = json.loads((out / "device-matrix.json").read_text(encoding="utf-8"))
            cats = {f["category"] for f in matrix["findings"]}
            self.assertIn("horizontal_overflow", cats)
            self.assertIn("touch_target_too_small", cats)


if __name__ == "__main__":
    unittest.main()
