import json
import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import a11y_perf_intel  # noqa: E402
import agent_runtime  # noqa: E402
import architecture_intel  # noqa: E402
import autonomous_qa  # noqa: E402
import component_visual_diff  # noqa: E402
import output_contract  # noqa: E402


class VisualA11yArchTests(unittest.TestCase):
    def test_visual_10_category_root_cause_and_reports(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            orig_png = d / "orig.png"
            recon_png = d / "recon.png"
            diff_png = d / "diff.png"
            im1 = Image.new("RGB", (400, 300), (255, 255, 255))
            im2 = Image.new("RGB", (400, 300), (255, 255, 255))
            ImageDraw.Draw(im2).rectangle([20, 20, 250, 180], fill=(20, 40, 220))
            im1.save(orig_png)
            im2.save(recon_png)

            res = component_visual_diff.compare_screen_pair(
                profile_id="iphone",
                actual_engine="webkit",
                state="drawer-open",
                original_path=orig_png,
                reconstructed_path=recon_png,
                diff_path=diff_png,
                dpr=3.0,
            )
            self.assertEqual(res["status"], "FAIL")
            self.assertIn("perceptualSimilarity", res)

            orig_rec = {
                "device": "iphone",
                "interactionState": "drawer-open",
                "computedStyles": {
                    "header": {"display": "flex", "flexDirection": "row", "height": "64px", "padding": "16px", "fontFamily": "Inter", "backgroundColor": "#ffffff", "box": {"width": 390, "height": 64}},
                    "footer": {"display": "block", "height": "80px"},
                },
                "images": [{"src": "a.png", "naturalWidth": 100, "box": {"width": 100, "height": 100}}],
            }
            recon_rec = {
                "device": "iphone",
                "interactionState": "drawer-open",
                "computedStyles": {
                    "header": {"display": "block", "flexDirection": "column", "height": "90px", "padding": "4px", "fontFamily": "Arial", "backgroundColor": "#111111", "box": {"width": 390, "height": 90}},
                },
                "images": [],
            }
            causes = component_visual_diff.classify_visual_root_causes(res, orig_record=orig_rec, recon_record=recon_rec)
            cats = {c["category"] for c in causes}
            for expected in ("Missing component", "Wrong layout", "Wrong dimensions", "Wrong spacing", "Wrong font", "Wrong color", "Wrong asset", "Incorrect responsive behavior", "Incorrect state"):
                self.assertIn(expected, cats)

            out_dir = d / "reports"
            component_visual_diff.write_visual_reconstruction_reports([res], out_dir, orig_records=[orig_rec], recon_records=[recon_rec])
            for fname in ("visual-regression.json", "visual-diff-report.md", "visual-root-cause.md"):
                self.assertTrue((out_dir / fname).is_file())

    def test_a11y_contrast_landmarks_and_perf_cwv(self):
        bad_html = """<!doctype html><html><body><h3>Jump</h3><input type="text"><button></button><img src="a.jpg"><script src="app.js"></script></body></html>"""
        bad_dom = {
            "computedStyles": {"body": {"color": "#999999", "backgroundColor": "#ffffff"}},
            "images": [{"src": "a.jpg", "naturalWidth": 2400, "box": {"width": 300, "y": 1400}, "loading": "eager"}],
        }
        a11y = a11y_perf_intel.analyze_accessibility(html=bad_html, dom_record=bad_dom, wcag_target="AA")
        self.assertEqual(a11y["status"], "FAIL")
        rules = {i["rule"] for i in a11y["issues"]}
        self.assertTrue({"html-has-lang", "landmark-main", "heading-order", "form-label", "button-name", "img-alt", "color-contrast"} <= rules)

        perf = a11y_perf_intel.analyze_performance(
            html=bad_html,
            dom_record=bad_dom,
            web_vitals={"lcpMs": 3200, "inpMs": 100, "cls": 0.05},
            bundle_metrics={"jsBytes": 420 * 1024, "cssBytes": 40 * 1024, "cacheControlPresent": False},
        )
        self.assertEqual(perf["status"], "FAIL")
        self.assertEqual(perf["webVitalsStatus"], "FAIL")
        with tempfile.TemporaryDirectory() as td:
            a11y_perf_intel.write_a11y_perf_artifacts(a11y, perf, Path(td))
            self.assertTrue((Path(td) / "accessibility-report.md").is_file())
            self.assertTrue((Path(td) / "performance-report.md").is_file())

        perf_null = a11y_perf_intel.analyze_performance(html="<main></main>", web_vitals={"lcpMs": None, "unrelated": 1})
        self.assertEqual(perf_null["webVitalsStatus"], "NOT_TESTED")
        self.assertEqual(perf_null["status"], "NOT_TESTED")

        arch_empty = architecture_intel.build_architecture_blueprint()
        self.assertEqual(arch_empty["componentTree"]["observedRegions"], [])
        self.assertEqual(arch_empty["componentTree"]["templateModules"], [])

    def test_architecture_intel_detects_nextjs_tailwind_and_preserves_stack(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "src" / "app").mkdir(parents=True)
            (proj / "src" / "components").mkdir(parents=True)
            (proj / "tests").mkdir()
            (proj / "src" / "components" / "NavBar.tsx").write_text("export function NavBar() { return null; }", encoding="utf-8")
            (proj / "package.json").write_text(json.dumps({
                "dependencies": {"next": "15.1.0", "react": "19.0.0", "zustand": "5.0.0", "tailwindcss": "4.0.0"}
            }), encoding="utf-8")

            arch = architecture_intel.build_architecture_blueprint(project_dir=proj)
            det = arch["detectedWorkspace"]
            self.assertEqual(det["framework"], "nextjs")
            self.assertEqual(det["routing"], "file-based-app-router")
            self.assertEqual(det["stateManagement"], "zustand")
            self.assertEqual(det["designSystem"], "tailwindcss")
            self.assertEqual(det["existingComponents"], ["src/components/NavBar.tsx"])
            self.assertTrue(arch["preserveExistingArchitecture"])

            out = proj / "arch_out"
            architecture_intel.write_architecture_artifacts(arch, out)
            self.assertTrue((out / "architecture.md").is_file())
            self.assertTrue((out / "architecture-blueprint.json").is_file())

    def test_autonomous_qa_bounds_scope_guard_and_blocked_never_pass(self):
        ok, errs = autonomous_qa.validate_repair_scope(files_to_edit=["src/styles.css", ".env"], max_files=5)
        self.assertFalse(ok)
        self.assertTrue(any("sensitive" in e for e in errs))

        sess = autonomous_qa.run_bounded_repair_cycle(
            screen_results=[],
            layer_results={"unit": "PASS", "e2e": "BLOCKED", "visual": "NOT_TESTED"},
            iteration=4,
            max_iterations=3,
        )
        self.assertNotEqual(sess["qualitySummary"]["overallStatus"], "PASS")
        self.assertEqual(sess["nextAction"], "ESCALATE_BUDGET_EXHAUSTED")

        tp = autonomous_qa.synthesize_test_plan(route_patterns=[{"pattern": "/cart", "templates": ["cart"], "evidenceIds": ["ev-123"]}])
        with tempfile.TemporaryDirectory() as td:
            autonomous_qa.write_qa_artifacts(sess, tp, Path(td))
            self.assertTrue((Path(td) / "tests" / "test-plan.md").is_file())
            self.assertTrue((Path(td) / "qa" / "final-quality-report.md").is_file())

    def test_agent_runtime_and_output_contract_rejects_empty_and_secrets(self):
        compat = agent_runtime.evaluate_host_compatibility()
        self.assertEqual(compat["totalHosts"], 12)
        self.assertIn("capabilities", compat)

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "deepcloner-output"
            mpath = output_contract.materialize_output_contract(
                out,
                mode="foundation",
                target_url="https://example.com/?token=bad999",
                artifacts={"blueprint/routes-map.md": "# Routes\n- `/`\n", "qa/empty.md": "   "},
                evidence_ids=["ev-1"],
                statuses={"visual": "PASS"},
            )
            self.assertTrue(mpath.is_file())
            self.assertFalse((out / "qa" / "empty.md").exists())
            self.assertEqual(output_contract.validate_output_contract(out), [])

            # Inject an empty artifact and confirm fail-closed validation rejects it
            (out / "blueprint" / "routes-map.md").write_text("", encoding="utf-8")
            errs = output_contract.validate_output_contract(out)
            self.assertTrue(any("Empty artifact" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
