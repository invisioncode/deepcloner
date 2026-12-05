import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import evidence_engine  # noqa: E402


class EvidenceEngineTests(unittest.TestCase):
    def test_verified_record_rubric_math_and_artifacts(self):
        rec = evidence_engine.create_evidence_record(
            url="https://user:pass@example.com/products?token=secret123&page=2#top",
            route="/products",
            viewport={"width": 1440, "height": 900},
            device_profile="desktop-chromium",
            selector="main.catalog",
            component_ref="catalog-grid",
            observed_data={"itemCount": 12},
            css_properties={"display": "grid", "gap": "16px"},
            interaction_state="default",
            screenshot_ref="screenshots/products.png",
            source="playwright_runtime",
            corroborating_sources=["dom_inspector"],
        )
        self.assertEqual(rec["verificationStatus"], "VERIFIED")
        self.assertEqual(rec["confidenceScore"], 1.0)
        self.assertNotIn("user:pass", rec["url"])
        self.assertNotIn("secret123", rec["url"])
        self.assertIn("token=%5BREDACTED%5D", rec["url"])
        self.assertIn("page=2", rec["url"])

        emap = evidence_engine.build_evidence_map([rec])
        self.assertEqual(evidence_engine.validate_evidence_map(emap), [])

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            evidence_engine.write_evidence_artifacts(emap, out_dir)
            self.assertTrue((out_dir / "evidence-map.json").is_file())
            self.assertTrue((out_dir / "evidence-report.md").is_file())
            self.assertTrue((out_dir / "confidence-report.md").is_file())

    def test_inferred_record_capped_and_requires_explanation(self):
        with self.assertRaises(ValueError):
            evidence_engine.create_evidence_record(
                url="https://example.com/api",
                route="/api",
                viewport={"width": 1440, "height": 900},
                device_profile="desktop-chromium",
                observed_data={"pagination": True},
                source="inferred",
                verification_status="INFERRED",
                inference_explanation="",
            )

        rec = evidence_engine.create_evidence_record(
            url="https://example.com/items",
            route="/items",
            viewport={"width": 1440, "height": 900},
            device_profile="desktop-chromium",
            observed_data={"pagination": True},
            source="inferred",
            screenshot_ref="shots/items.png",
            corroborating_sources=["dom_inspector", "network_observer"],
            inference_explanation="Inferred cursor pagination from observed ?cursor= query changes.",
        )
        self.assertEqual(rec["verificationStatus"], "INFERRED")
        self.assertLessEqual(rec["confidenceScore"], evidence_engine.INFERRED_CONFIDENCE_CAP)

    def test_unknown_and_conflicted_detection(self):
        unk = evidence_engine.create_evidence_record(
            url="https://example.com/admin",
            route="/admin",
            viewport={"width": 1440, "height": 900},
            device_profile="desktop-chromium",
            source="dom_inspector",
        )
        self.assertEqual(unk["verificationStatus"], "UNKNOWN")
        self.assertEqual(unk["confidenceScore"], 0.0)

        r1 = evidence_engine.create_evidence_record(
            url="https://example.com/",
            route="/",
            viewport={"width": 1440, "height": 900},
            device_profile="desktop-chromium",
            selector="header",
            css_properties={"height": "64px"},
            source="dom_inspector",
        )
        r2 = evidence_engine.create_evidence_record(
            url="https://example.com/",
            route="/",
            viewport={"width": 1440, "height": 900},
            device_profile="desktop-chromium",
            selector="header",
            css_properties={"height": "88px"},
            source="visual_diff",
        )
        emap = evidence_engine.build_evidence_map([r1, r2])
        self.assertEqual(emap["statusCounts"]["CONFLICTED"], 2)
        for rec in emap["records"]:
            self.assertEqual(rec["verificationStatus"], "CONFLICTED")
            self.assertLess(rec["confidenceScore"], 0.4)

    def test_validator_rejects_unredacted_secrets_and_tampered_scores(self):
        rec = evidence_engine.create_evidence_record(
            url="https://example.com/",
            route="/",
            viewport={"width": 1280, "height": 720},
            device_profile="desktop-chromium",
            observed_data={"title": "Home"},
            source="dom_inspector",
        )
        import copy
        emap = evidence_engine.build_evidence_map([copy.deepcopy(rec)])
        emap["records"][0]["confidenceScore"] = 0.99
        errs = evidence_engine.validate_evidence_map(emap)
        self.assertTrue(any("mismatch" in e for e in errs))

        emap2 = evidence_engine.build_evidence_map([copy.deepcopy(rec)])
        emap2["records"][0]["observedData"] = {"leak": "Bearer supersecretvalue12345"}
        errs2 = evidence_engine.validate_evidence_map(emap2)
        self.assertTrue(any("unredacted" in e for e in errs2))

        # Coordinated tampering of BOTH confidenceScore and breakdown.finalScore must fail
        emap3 = evidence_engine.build_evidence_map([copy.deepcopy(rec)])
        emap3["records"][0]["confidenceScore"] = 1.0
        emap3["records"][0]["confidenceBreakdown"]["finalScore"] = 1.0
        errs3 = evidence_engine.validate_evidence_map(emap3)
        self.assertTrue(any("rubric calculation" in e for e in errs3))

        # Plaintext password dict key must fail leak check
        emap4 = evidence_engine.build_evidence_map([copy.deepcopy(rec)])
        emap4["records"][0]["observedData"] = {"password": "hunter2_value"}
        errs4 = evidence_engine.validate_evidence_map(emap4)
        self.assertTrue(any("unredacted" in e for e in errs4))

        # Tampering only breakdown component OR x-api-key query param must fail/redact
        emap5 = evidence_engine.build_evidence_map([copy.deepcopy(rec)])
        emap5["records"][0]["confidenceBreakdown"]["directObservation"] = 0.99
        errs5 = evidence_engine.validate_evidence_map(emap5)
        self.assertTrue(any("confidenceBreakdown" in e for e in errs5))

        api_rec = evidence_engine.create_evidence_record(
            url="https://example.com/v1?x-api-key=secret987654",
            route="/v1",
            viewport={"width": 1280, "height": 800},
            device_profile="",
            observed_data={"ok": True},
            source="dom_inspector",
            inference_explanation="Blank profile fallback test",
        )
        self.assertNotIn("secret987654", api_rec["url"])
        self.assertEqual(evidence_engine.validate_evidence_map(evidence_engine.build_evidence_map([api_rec])), [])

    def test_inferred_fallback_from_dom_inspector_never_exceeds_cap_and_observed_data_conflicts(self):
        # dom_inspector without viewport/context falls back to INFERRED and MUST stay <= 0.65
        inf_rec = evidence_engine.create_evidence_record(
            url="https://example.com/",
            route="/",
            viewport=None,
            device_profile="",
            observed_data={"title": "Home"},
            screenshot_ref="shots/home.png",
            source="dom_inspector",
            corroborating_sources=["playwright_runtime"],
            inference_explanation="Missing viewport context; inferred structure only.",
        )
        self.assertEqual(inf_rec["verificationStatus"], "INFERRED")
        self.assertLessEqual(inf_rec["confidenceScore"], evidence_engine.INFERRED_CONFIDENCE_CAP)

        # Contradicting observedData across two sources must mark CONFLICTED
        a = evidence_engine.create_evidence_record(
            url="https://example.com/",
            route="/",
            viewport={"width": 1440, "height": 900},
            device_profile="desktop-chromium",
            selector="button#buy",
            observed_data={"disabled": True},
            source="dom_inspector",
        )
        b = evidence_engine.create_evidence_record(
            url="https://example.com/",
            route="/",
            viewport={"width": 1440, "height": 900},
            device_profile="desktop-chromium",
            selector="button#buy",
            observed_data={"disabled": False},
            source="playwright_runtime",
        )
        emap = evidence_engine.build_evidence_map([a, b])
        self.assertEqual(emap["statusCounts"]["CONFLICTED"], 2)

        # Contradictory top-level list observedData must also mark CONFLICTED
        l1 = evidence_engine.create_evidence_record(
            url="https://example.com/", route="/", viewport={"width": 1440, "height": 900},
            device_profile="desktop-chromium", selector="ul.items", observed_data=["a", "b"], source="dom_inspector",
        )
        l2 = evidence_engine.create_evidence_record(
            url="https://example.com/", route="/", viewport={"width": 1440, "height": 900},
            device_profile="desktop-chromium", selector="ul.items", observed_data=["a", "c"], source="playwright_runtime",
        )
        emap_list = evidence_engine.build_evidence_map([l1, l2])
        self.assertEqual(emap_list["statusCounts"]["CONFLICTED"], 2)

    def test_legacy_bundle_and_completeness_adaptation(self):
        legacy = {
            "schema": "deepcloner-browser-evidence/v1",
            "url": "https://example.com/pricing?email=alice@example.com",
            "stateLabel": "default",
            "viewport": {"width": 1440, "height": 900},
            "observedAt": "2026-12-05T00:00:00+00:00",
            "observations": {"nodes": [{"tag": "h1", "role": "heading", "text": "Pricing"}]},
        }
        adapted = evidence_engine.adapt_legacy_browser_bundle(legacy)
        self.assertEqual(len(adapted), 1)
        self.assertNotIn("alice@example.com", json.dumps(adapted))
        emap = evidence_engine.build_evidence_map(adapted)
        self.assertEqual(evidence_engine.validate_evidence_map(emap), [])


if __name__ == "__main__":
    unittest.main()
