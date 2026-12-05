import functools
import http.server
import json
import socketserver
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import auth_session_engine  # noqa: E402
import discovery_engine  # noqa: E402
import evidence_engine  # noqa: E402
import interaction_engine  # noqa: E402
import network_intel  # noqa: E402


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class DiscoveryInteractionAuthNetworkTests(unittest.TestCase):
    def test_live_http_discovery_dynamic_routes_sitemap_and_budget(self):
        with tempfile.TemporaryDirectory() as td:
            site = Path(td) / "site"
            (site / "items").mkdir(parents=True)
            (site / "blog").mkdir(parents=True)

            (site / "index.html").write_text(
                """<!doctype html><html><head><title>Site Home</title></head><body>
                <header><nav><ul><li><a href="/items/101">Item 101</a>
                  <ul><li><a href="/items/102">Item 102</a></li></ul>
                </li><li><a href="/blog/launch-post-update">Post</a></li>
                <li><a href="https://external-site.example.org/out">Out</a></li></ul></nav></header>
                <main><form role="search"><input type="search" name="q"></form>
                <div role="tablist"><button role="tab">Overview</button></div>
                <a rel="next" href="/items/101?page=2">Next</a></main></body></html>""",
                encoding="utf-8",
            )
            for iid in ("101", "102", "103"):
                (site / "items" / f"{iid}.html").write_text(
                    f"<html><head><title>Item {iid}</title></head><body><article>Item {iid}</article><a href='/'>Home</a></body></html>",
                    encoding="utf-8",
                )
            (site / "blog" / "launch-post-update.html").write_text(
                "<html><head><title>Blog</title></head><body><article>" + ("Word " * 160) + "</article></body></html>",
                encoding="utf-8",
            )

            # Use clean clean-path server via custom route handler
            routes_map = {
                "/": (site / "index.html").read_text(encoding="utf-8"),
                "/items/101": (site / "items" / "101.html").read_text(encoding="utf-8"),
                "/items/102": (site / "items" / "102.html").read_text(encoding="utf-8"),
                "/items/103": (site / "items" / "103.html").read_text(encoding="utf-8"),
                "/blog/launch-post-update": (site / "blog" / "launch-post-update.html").read_text(encoding="utf-8"),
                "/items/101?page=2": "<html><head><title>Item 101 p2</title></head><body><article>P2</article></body></html>",
                "/sitemap.xml": "<urlset><url><loc>REPLACE/items/103</loc></url></urlset>",
            }

            class Handler(http.server.BaseHTTPRequestHandler):
                def log_message(self, fmt, *a):
                    pass

                def do_GET(self):
                    if self.path == "/sitemap.xml":
                        body = routes_map["/sitemap.xml"].replace("REPLACE", f"http://127.0.0.1:{self.server.server_port}")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/xml")
                        self.end_headers()
                        self.wfile.write(body.encode())
                        return
                    html = routes_map.get(self.path)
                    if html is None:
                        self.send_response(404)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(html.encode())

            srv = _Server(("127.0.0.1", 0), Handler)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}/"
                res = discovery_engine.discover_website(base, budget=discovery_engine.CrawlBudget(max_pages=4, max_depth=3))
                rg = res["routeGraph"]
                self.assertEqual(rg["metrics"]["visitedRoutes"], 4)
                self.assertEqual(rg["stopReason"], "max_pages_budget")
                self.assertTrue(len(rg["unvisitedRoutes"]) >= 1)
                self.assertTrue(all(u["url"].startswith(f"http://127.0.0.1:{port}") for u in rg["edges"] for u in [{"url": u["to"]}]))

                res_full = discovery_engine.discover_website(base, budget=discovery_engine.CrawlBudget(max_pages=20, max_depth=4))
                patterns = {p["pattern"] for p in res_full["routeGraph"]["routePatterns"]}
                self.assertIn("/items/:id", patterns)
                self.assertIn("/blog/:slug", patterns)

                p0 = res_full["pageInventory"]["pages"][0]
                self.assertTrue(p0["nestedNavDetected"])
                self.assertTrue(p0["paginationDetected"])
                self.assertTrue(p0["tabsDetected"])
                self.assertTrue(p0["searchDetected"])

                out_dir = Path(td) / "out"
                discovery_engine.write_discovery_artifacts(res_full, out_dir)
                for fname in ("routes-map.md", "route-graph.json", "page-inventory.json", "discovery-report.md"):
                    self.assertTrue((out_dir / fname).is_file())
            finally:
                srv.shutdown()
                srv.server_close()

    def test_interaction_state_machine_safety_and_test_generation(self):
        res = interaction_engine.analyze_interactions(
            route="/catalog",
            url="https://example.com/catalog",
            observed_transitions=[
                {
                    "selector": "button#filter-btn",
                    "kind": "click",
                    "trigger": "click",
                    "fromState": "default",
                    "toState": "filtered",
                    "observed": True,
                    "screenshotRef": "shots/filtered.png",
                },
                {
                    "selector": "[role='tab'][data-tab='specs']",
                    "kind": "tabs",
                    "trigger": "click",
                    "fromState": "default",
                    "toState": "specs-open",
                    "observed": True,
                },
            ],
            discovered_controls=[
                {"selector": "button#open-modal", "tag": "button", "attributes": {"aria-haspopup": "dialog"}, "label": "Quick View"},
                {"selector": "button.delete-account", "tag": "button", "label": "Delete Account"},
            ],
        )
        st = res["interactionStates"]
        tc = res["interactionTestCases"]
        self.assertEqual(st["coverage"]["observedTransitions"], 2)
        self.assertEqual(st["coverage"]["unverifiedOrExpected"], 2)
        self.assertEqual(tc["totalTestCases"], 2)
        unverified_notes = " ".join(i["note"] for i in st["unverifiedInteractions"])
        self.assertIn("destructive", unverified_notes.lower())

        # Unobserved transitions and password input values must never crash or leak credentials
        pw_res = interaction_engine.analyze_interactions(
            route="/login",
            url="https://example.com/login",
            discovered_controls=[{"selector": "#cred", "tag": "input", "attributes": {"type": "password"}, "label": "Secret"}],
            observed_transitions=[
                {
                    "selector": "#cred",
                    "kind": "form",
                    "trigger": "type",
                    "inputValue": "SuperSecretPass!99",
                    "domDelta": {"password": "SuperSecretPass!99"},
                    "assertions": ["Confirm user@example.com sees next step"],
                    "observed": True,
                },
                {
                    "selector": "button#maybe",
                    "kind": "click",
                    "observed": False,
                },
            ],
        )
        serialized_pw = json.dumps(pw_res)
        self.assertNotIn("SuperSecretPass!99", serialized_pw)
        self.assertNotIn("user@example.com", serialized_pw)
        self.assertEqual(len(pw_res["interactionStates"]["observedInteractions"]), 1)
        self.assertEqual(pw_res["interactionStates"]["unverifiedInteractions"][0]["classification"], "UNVERIFIED")

        with tempfile.TemporaryDirectory() as td:
            interaction_engine.write_interaction_artifacts(res, Path(td))
            for fname in ("interaction-map.md", "interaction-states.json", "user-flows.md", "interaction-test-cases.json"):
                self.assertTrue((Path(td) / fname).is_file())

    def test_auth_session_boundaries_captcha_and_external_path_check(self):
        with self.assertRaises(ValueError):
            auth_session_engine.validate_external_session_path(ROOT / "session.json", ROOT)

        res = auth_session_engine.analyze_authenticated_app(
            base_url="https://app.example.com",
            session_authorized=True,
            routes=[
                {"route": "/", "guest": {"httpStatus": 200, "finalPath": "/"}, "auth": {"httpStatus": 200, "finalPath": "/"}},
                {
                    "route": "/dashboard",
                    "guest": {"httpStatus": 302, "finalPath": "/login", "visibleControls": ["Sign in"]},
                    "auth": {"httpStatus": 200, "finalPath": "/dashboard", "visibleControls": ["Sign in", "Billing", "Admin Audit Logs"]},
                },
                {
                    "route": "/secret-panel",
                    "guest": {"httpStatus": 401, "finalPath": "/secret-panel"},
                    "auth": {"httpStatus": 403, "finalPath": "/secret-panel"},
                },
                {
                    "route": "/mfa-check",
                    "guest": {"httpStatus": 200, "finalPath": "/mfa-check", "bodyTextHint": "Verify you are human captcha required"},
                },
            ],
        )
        by_route = {r["route"]: r for r in res["authAnalysis"]["routes"]}
        self.assertEqual(by_route["/"]["classification"], "PUBLIC_ROUTE")
        self.assertEqual(by_route["/dashboard"]["classification"], "AUTHENTICATED_ROUTE")
        self.assertEqual(by_route["/secret-panel"]["verificationStatus"], "UNKNOWN")
        self.assertEqual(by_route["/mfa-check"]["classification"], "CHALLENGE_BLOCKED")
        self.assertEqual(by_route["/mfa-check"]["verificationStatus"], "UNKNOWN")
        self.assertFalse(evidence_engine.contains_sensitive_leak(res))

        # 404 / 429 / 500 / absent probe must NOT become PUBLIC_ROUTE / VERIFIED
        err_res = auth_session_engine.analyze_authenticated_app(
            base_url="https://app.example.com",
            routes=[
                {"route": "/missing", "guest": {"httpStatus": 404, "finalPath": "/missing"}},
                {"route": "/rate-limited", "guest": {"httpStatus": 429, "finalPath": "/rate-limited"}},
                {"route": "/server-err", "guest": {"httpStatus": 500, "finalPath": "/server-err"}},
                {"route": "/auth-500-combo", "guest": {"httpStatus": 302, "finalPath": "/login", "visibleControls": ["Login"]}, "auth": {"httpStatus": 500, "finalPath": "/auth-500-combo", "visibleControls": ["Retry"]}},
                {"route": "/absent"},
            ],
        )
        for r in err_res["authAnalysis"]["routes"]:
            self.assertEqual(r["verificationStatus"], "UNKNOWN")
            self.assertNotEqual(r["classification"], "PUBLIC_ROUTE")

    def test_discovery_blocks_cross_origin_redirect_and_marks_non_2xx_unknown(self):
        def fake_fetch(url: str):
            if url.endswith("/redir"):
                return {"status": 200, "finalUrl": "https://evil.other.example/steal", "body": "<a href='/secret'>S</a>"}
            if url.endswith("/missing"):
                return {"status": 404, "finalUrl": url, "body": "<h1>404</h1>"}
            return {"status": 200, "finalUrl": url, "body": "<a href='/redir'>R</a><a href='/missing'>M</a>"}

        disc = discovery_engine.discover_website("https://allowed.example/", fetcher=fake_fetch)
        self.assertTrue(any(b["reason"] == "cross_origin_redirect" for b in disc["routeGraph"]["blockedOrSkipped"]))
        ev_by_route = {e["route"]: e for e in disc["evidenceRecords"]}
        self.assertEqual(ev_by_route["/"]["verificationStatus"], "VERIFIED")
        self.assertEqual(ev_by_route["/missing"]["verificationStatus"], "UNKNOWN")

    def test_network_intel_rest_graphql_ws_and_secret_stripping(self):
        events = [
            {
                "url": "https://api.example.com/v1/orders/12345?page=2&sort=desc&token=topsecret999&who=bob%40example.com",
                "method": "GET",
                "status": 200,
                "route": "/orders",
                "componentRef": "OrdersTable",
                "loadingObserved": True,
                "requestBody": {"authorization": "Bearer abcdefg123456"},
                "responseBody": {"items": [{"id": 1, "total": 49.5}], "nextCursor": "c2", "email": "user@example.com", "alice@example.com": "role"},
            },
            {
                "url": "https://api.example.com/graphql",
                "method": "POST",
                "status": 200,
                "route": "/orders",
                "componentRef": "CreateOrderModal",
                "requestBody": {"operationName": "CreateOrder", "query": "mutation CreateOrder($id: ID!) { createOrder(id: $id) { ok } }", "variables": {"id": "1"}},
                "responseBody": {"data": {"createOrder": {"ok": True}}},
            },
            {
                "url": "wss://ws.example.com/live",
                "method": "WS",
                "wsTopic": "orders.updated",
                "route": "/orders",
                "componentRef": "LiveTicker",
            },
        ]
        res = network_intel.analyze_network_traffic(events=events)
        inv = res["apiInventory"]
        self.assertEqual(inv["protocolCounts"], {"REST": 1, "GraphQL": 1, "WebSocket": 1})
        self.assertEqual(inv["backendStrategy"]["recommendedStrategy"], "BUILD_COMPATIBLE_API")
        serialized = json.dumps(res)
        self.assertNotIn("topsecret999", serialized)
        self.assertNotIn("abcdefg123456", serialized)
        self.assertNotIn("user@example.com", serialized)
        self.assertNotIn("alice@example.com", serialized)
        self.assertNotIn("bob@example.com", serialized)
        self.assertNotIn("bob%40example.com", serialized)

        with tempfile.TemporaryDirectory() as td:
            network_intel.write_network_artifacts(res, Path(td))
            for fname in ("network-analysis.md", "api-inventory.json", "data-dependency-map.json"):
                self.assertTrue((Path(td) / fname).is_file())


if __name__ == "__main__":
    unittest.main()
