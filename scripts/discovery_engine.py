#!/usr/bin/env python3
"""DeepCloner Intelligent Website Discovery Engine (Phase 2).

Discovers routes from sitemaps and bounded BFS internal links within allowed
origins, groups dynamic route patterns, detects duplicates/templates,
identifies pagination/tabs/nested nav, tracks coverage under strict crawl
budgets, and emits Evidence ID-linked discovery artifacts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import parse_qsl, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_engine  # noqa: E402

SCHEMA_ROUTE_GRAPH = "deepcloner-route-graph/v1"
SCHEMA_PAGE_INVENTORY = "deepcloner-page-inventory/v1"

UUID_SEG_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
HEX_SEG_RE = re.compile(r"^[0-9a-f]{8,}$", re.I)
NUM_SEG_RE = re.compile(r"^\d+$")
SLUG_MULTI_WORD_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+){2,}$")


@dataclass
class CrawlBudget:
    max_pages: int = 30
    max_depth: int = 3
    max_time_sec: float = 30.0
    max_query_variants_per_path: int = 3


class _HtmlLinkStructureParser(HTMLParser):
    """Stdlib HTML parser extracting links, nav hints, pagination, tabs, forms, and DOM skeleton."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.nav_links: list[str] = []
        self.nested_nav: bool = False
        self.pagination_detected: bool = False
        self.tabs_detected: bool = False
        self.forms_count: int = 0
        self.search_detected: bool = False
        self.title: str = ""
        self._in_title: bool = False
        self._nav_depth: int = 0
        self._ul_depth_in_nav: int = 0
        self._skeleton_tags: list[str] = []
        self.headings: list[str] = []
        self._in_heading: bool = False
        self._heading_buf: list[str] = []
        self._text_len: int = 0
        self.article_count: int = 0
        self.card_list_hints: int = 0
        self.table_count: int = 0
        self.auth_form_detected: bool = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr = {k.lower(): (v or "") for k, v in attrs}
        if t not in ("script", "style", "meta", "link", "noscript"):
            if len(self._skeleton_tags) < 120:
                role = attr.get("role", "")
                self._skeleton_tags.append(f"{t}[{role}]" if role else t)

        if t == "title":
            self._in_title = True
        elif t in ("h1", "h2"):
            self._in_heading = True
            self._heading_buf = []
        elif t == "nav" or attr.get("role") == "navigation":
            self._nav_depth += 1
        elif t in ("ul", "ol") and self._nav_depth > 0:
            self._ul_depth_in_nav += 1
            if self._ul_depth_in_nav >= 2:
                self.nested_nav = True
        elif t == "article":
            self.article_count += 1
        elif t == "table":
            self.table_count += 1
        elif t == "form":
            self.forms_count += 1
            if "search" in attr.get("role", "").lower() or "search" in attr.get("action", "").lower():
                self.search_detected = True
        elif t == "input":
            itype = attr.get("type", "").lower()
            if itype == "password":
                self.auth_form_detected = True
            if itype == "search" or "search" in attr.get("name", "").lower() or "search" in attr.get("aria-label", "").lower():
                self.search_detected = True

        if attr.get("role") in ("tab", "tablist"):
            self.tabs_detected = True
        if attr.get("aria-label", "").lower().find("pagination") >= 0 or attr.get("rel", "").lower() in ("next", "prev"):
            self.pagination_detected = True

        if t == "a" and attr.get("href"):
            href = attr["href"].strip()
            if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                self.links.append(href)
                if self._nav_depth > 0:
                    self.nav_links.append(href)
            if "page=" in href or attr.get("rel", "").lower() in ("next", "prev"):
                self.pagination_detected = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        elif t in ("h1", "h2") and self._in_heading:
            self._in_heading = False
            txt = " ".join("".join(self._heading_buf).split())[:120]
            if txt:
                self.headings.append(txt)
        elif t == "nav" and self._nav_depth > 0:
            self._nav_depth -= 1
        elif t in ("ul", "ol") and self._ul_depth_in_nav > 0:
            self._ul_depth_in_nav -= 1

    def handle_data(self, data: str) -> None:
        cleaned = data.strip()
        if cleaned:
            self._text_len += len(cleaned)
        if self._in_title:
            self.title = (self.title + " " + cleaned).strip()[:120]
        if self._in_heading:
            self._heading_buf.append(data)

    @property
    def skeleton_hash(self) -> str:
        sig = "|".join(self._skeleton_tags[:80])
        return hashlib.sha256(sig.encode("utf-8")).hexdigest()[:12]


def normalize_in_scope_url(raw_url: str, base_url: str, allowed_origins: set[str]) -> str | None:
    """Resolve URL against base_url, enforce http/https & allowed_origins, strip fragment & credentials."""
    try:
        resolved = urljoin(base_url, str(raw_url).strip())
        u = urlsplit(resolved)
    except ValueError:
        return None
    if u.scheme.lower() not in ("http", "https") or not u.hostname:
        return None
    if u.username or u.password:
        return None
    port_part = f":{u.port}" if u.port else ""
    origin = f"{u.scheme.lower()}://{u.hostname.lower()}{port_part}"
    if origin not in allowed_origins:
        return None
    path = u.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    query_items = sorted(parse_qsl(u.query, keep_blank_values=False))
    from urllib.parse import urlencode
    clean_q = urlencode(query_items)
    return urlunsplit((u.scheme.lower(), f"{u.hostname.lower()}{port_part}", path, clean_q, ""))


def generalize_route_pattern(path: str, sibling_paths: list[str] | None = None) -> tuple[str, bool]:
    """Infer route pattern such as /products/:id or /blog/:slug without hardcoding specific domains."""
    segs = [s for s in (path or "/").split("/") if s]
    if not segs:
        return "/", False
    out: list[str] = []
    dynamic = False
    for idx, seg in enumerate(segs):
        if NUM_SEG_RE.match(seg) or UUID_SEG_RE.match(seg) or HEX_SEG_RE.match(seg):
            out.append(":id")
            dynamic = True
        elif idx == len(segs) - 1 and SLUG_MULTI_WORD_RE.match(seg):
            out.append(":slug")
            dynamic = True
        else:
            out.append(seg)

    # Also detect variable segment across siblings sharing same prefix & length
    if sibling_paths and not dynamic:
        same_len = [
            [s for s in sp.split("/") if s]
            for sp in sibling_paths
            if len([s for s in sp.split("/") if s]) == len(segs)
        ]
        if len(same_len) >= 3:
            for idx in range(len(segs)):
                vals_at_idx = {row[idx] for row in same_len}
                prefix_match = sum(1 for row in same_len if row[:idx] == segs[:idx])
                if prefix_match >= 3 and len(vals_at_idx) >= 3 and idx > 0:
                    out[idx] = ":param"
                    dynamic = True

    return "/" + "/".join(out), dynamic


def classify_template(parsed: _HtmlLinkStructureParser, path: str, http_status: int | None = None) -> str:
    """Classify page template from generic HTML semantics (never target-specific selectors)."""
    low = path.lower()
    if parsed.auth_form_detected or (http_status in (401, 403) or "/login" in low or "/signin" in low):
        return "auth_gate"
    if parsed.table_count >= 1 or "dashboard" in low or "metrics" in low:
        return "dashboard"
    if parsed.article_count >= 3 or parsed.pagination_detected:
        return "list_catalog"
    if parsed.forms_count >= 1 and ("settings" in low or "profile" in low or "checkout" in low or "contact" in low):
        return "form"
    if path in ("/", "") or low in ("/home", "/index.html"):
        return "landing"
    if parsed.article_count == 1 or (parsed._text_len > 600 and parsed.forms_count == 0):
        return "article_or_detail"
    if len(parsed.links) >= 4:
        return "directory"
    return "unknown"


def parse_sitemap_xml(xml_text: str, allowed_origins: set[str], base_url: str) -> list[str]:
    """Parse sitemap <loc> entries safely within allowed_origins."""
    urls: list[str] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return urls
    for elem in root.iter():
        if elem.tag.endswith("loc") and elem.text:
            norm = normalize_in_scope_url(elem.text.strip(), base_url, allowed_origins)
            if norm and norm not in urls:
                urls.append(norm)
    return urls


def _origin_of(raw_url: str) -> str:
    p = urlsplit(str(raw_url).strip())
    if not p.scheme or not p.hostname:
        return ""
    port = f":{p.port}" if p.port else ""
    return f"{p.scheme.lower()}://{p.hostname.lower()}{port}"


def _default_http_fetcher(url: str, timeout: float = 8.0, allowed_origins: set[str] | None = None) -> dict[str, Any]:
    from urllib.request import HTTPRedirectHandler, build_opener

    origins = allowed_origins or {_origin_of(url)}

    class _ScopeRedirectHandler(HTTPRedirectHandler):
        def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
            target = urljoin(req.full_url, newurl)
            if _origin_of(target) not in origins:
                raise PermissionError(f"blocked_cross_origin_redirect:{_origin_of(target)}")
            return super().redirect_request(req, fp, code, msg, headers, target)

    opener = build_opener(_ScopeRedirectHandler)
    req = Request(url, headers={"User-Agent": "DeepCloner-Discovery/1.0"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            raw = resp.read(512 * 1024)
            body = raw.decode("utf-8", errors="replace") if ("html" in ctype or "xml" in ctype or "text" in ctype or not ctype) else ""
            return {"status": resp.status, "finalUrl": resp.geturl(), "contentType": ctype, "body": body}
    except PermissionError as exc:
        return {"status": 302, "finalUrl": url, "contentType": "", "body": "", "blockedReason": str(exc)}
    except URLError as exc:
        code = getattr(exc, "code", None)
        return {"status": int(code) if isinstance(code, int) else None, "finalUrl": url, "contentType": "", "body": "", "error": str(exc)}


def discover_website(
    start_url: str,
    *,
    budget: CrawlBudget | None = None,
    allowed_origins: set[str] | None = None,
    fetcher: Any | None = None,
    sitemap_urls: list[str] | None = None,
) -> dict[str, Any]:
    """Run bounded breadth-first discovery from start_url (+ sitemap) producing route graph & coverage."""
    cfg = budget or CrawlBudget()
    start_parts = urlsplit(start_url)
    if start_parts.scheme.lower() not in ("http", "https") or not start_parts.hostname:
        raise ValueError(f"Invalid start_url: {start_url!r}")
    port_part = f":{start_parts.port}" if start_parts.port else ""
    default_origin = f"{start_parts.scheme.lower()}://{start_parts.hostname.lower()}{port_part}"
    origins = set(allowed_origins or {default_origin})
    fetch = fetcher or (lambda u: _default_http_fetcher(u, allowed_origins=origins))

    norm_start = normalize_in_scope_url(start_url, start_url, origins)
    assert norm_start is not None
    queue: deque[tuple[str, int, str | None]] = deque([(norm_start, 0, None)])
    discovered_order: list[str] = [norm_start]
    discovered_set: set[str] = {norm_start}
    edges: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    evidence_records: list[dict[str, Any]] = []
    blocked_or_skipped: list[dict[str, Any]] = []
    query_counts_by_path: dict[str, int] = {}
    body_hashes: dict[str, str] = {}
    duplicates: list[dict[str, Any]] = []

    # Probe sitemap.xml cleanly (blocking cross-origin finalUrl even from custom fetchers)
    if sitemap_urls is None:
        sm_url_req = f"{default_origin}/sitemap.xml"
        sm_resp = fetch(sm_url_req)
        sm_final = normalize_in_scope_url(sm_resp.get("finalUrl") or sm_url_req, default_origin, origins)
        if not sm_resp.get("blockedReason") and sm_final is not None and sm_resp.get("status") == 200 and sm_resp.get("body"):
            sitemap_urls = parse_sitemap_xml(sm_resp["body"], origins, default_origin)
        else:
            sitemap_urls = []
            if sm_resp.get("blockedReason") or (sm_resp.get("finalUrl") and sm_final is None):
                blocked_or_skipped.append({"url": sm_url_req, "reason": sm_resp.get("blockedReason") or "sitemap_cross_origin_redirect"})
    for sm_url in sitemap_urls:
        norm = normalize_in_scope_url(sm_url, default_origin, origins)
        if norm and norm not in discovered_set:
            discovered_set.add(norm)
            discovered_order.append(norm)
            queue.append((norm, 1, "sitemap.xml"))

    started = time.monotonic()
    stop_reason = "completed"
    visited: set[str] = set()

    while queue:
        if len(pages) >= cfg.max_pages:
            stop_reason = "max_pages_budget"
            break
        if (time.monotonic() - started) >= cfg.max_time_sec:
            stop_reason = "max_time_budget"
            break

        cur_url, depth, parent_url = queue.popleft()
        if cur_url in visited:
            continue
        if depth > cfg.max_depth:
            blocked_or_skipped.append({"url": evidence_engine.redact_url(cur_url), "reason": "max_depth_exceeded", "depth": depth})
            continue

        cur_parts = urlsplit(cur_url)
        if cur_parts.query:
            cnt = query_counts_by_path.get(cur_parts.path, 0)
            if cnt >= cfg.max_query_variants_per_path:
                blocked_or_skipped.append({"url": evidence_engine.redact_url(cur_url), "reason": "query_variant_cap"})
                continue
            query_counts_by_path[cur_parts.path] = cnt + 1

        visited.add(cur_url)
        resp = fetch(cur_url)
        status = resp.get("status")
        raw_final = resp.get("finalUrl") or cur_url
        norm_final = normalize_in_scope_url(raw_final, cur_url, origins)
        if resp.get("blockedReason") or norm_final is None:
            blocked_or_skipped.append({
                "url": evidence_engine.redact_url(cur_url),
                "reason": resp.get("blockedReason") or "cross_origin_redirect",
            })
            continue
        body = resp.get("body") or ""
        final_url = norm_final
        final_path = urlsplit(final_url).path or "/"

        parser = _HtmlLinkStructureParser()
        is_http_ok = isinstance(status, int) and 200 <= status < 300
        if body and is_http_ok:
            parser.feed(body)

        is_blocked = (not is_http_ok) or (parser.auth_form_detected and "/login" in final_path.lower())
        body_sig = hashlib.sha256(body.strip().encode("utf-8")).hexdigest()[:12] if body.strip() else ""
        duplicate_of = None
        if body_sig and body_sig in body_hashes and body_hashes[body_sig] != final_url:
            duplicate_of = body_hashes[body_sig]
            duplicates.append({"url": evidence_engine.redact_url(final_url), "duplicateOf": evidence_engine.redact_url(duplicate_of), "hash": body_sig})
        elif body_sig:
            body_hashes[body_sig] = final_url

        template = classify_template(parser, final_path, status) if is_http_ok else ("auth_gate" if status in (401, 403) else "unknown")
        child_urls: list[str] = []
        for raw_href in parser.links:
            nxt = normalize_in_scope_url(raw_href, final_url, origins)
            if not nxt:
                continue
            child_urls.append(nxt)
            edges.append({
                "from": evidence_engine.redact_url(final_url),
                "to": evidence_engine.redact_url(nxt),
                "source": "nav" if raw_href in parser.nav_links else "link",
            })
            if nxt not in discovered_set:
                discovered_set.add(nxt)
                discovered_order.append(nxt)
                if depth + 1 <= cfg.max_depth:
                    queue.append((nxt, depth + 1, final_url))
                else:
                    blocked_or_skipped.append({"url": evidence_engine.redact_url(nxt), "reason": "max_depth_exceeded", "depth": depth + 1})

        ev = evidence_engine.create_evidence_record(
            url=final_url,
            route=final_path,
            viewport={"width": 1440, "height": 900},
            device_profile="discovery-crawler",
            selector="document",
            component_ref=f"template:{template}",
            observed_data=(
                {
                    "httpStatus": status,
                    "title": parser.title,
                    "template": template,
                    "skeletonHash": parser.skeleton_hash,
                    "linksFound": len(child_urls),
                    "paginationDetected": parser.pagination_detected,
                    "tabsDetected": parser.tabs_detected,
                    "nestedNavDetected": parser.nested_nav,
                    "formsCount": parser.forms_count,
                    "searchDetected": parser.search_detected,
                }
                if is_http_ok
                else {}
            ),
            css_properties={},
            interaction_state="default",
            source="dom_inspector",
            verification_status="VERIFIED" if is_http_ok else "UNKNOWN",
        )
        evidence_records.append(ev)

        pages.append({
            "evidenceId": ev["evidenceId"],
            "url": evidence_engine.redact_url(final_url),
            "path": final_path,
            "query": evidence_engine.redact_url(final_url).split("?", 1)[1] if "?" in evidence_engine.redact_url(final_url) else "",
            "depth": depth,
            "discoveredFrom": evidence_engine.redact_url(parent_url) if parent_url else "seed",
            "httpStatus": status,
            "title": parser.title,
            "template": template,
            "skeletonHash": parser.skeleton_hash,
            "duplicateOf": evidence_engine.redact_url(duplicate_of) if duplicate_of else None,
            "paginationDetected": parser.pagination_detected,
            "tabsDetected": parser.tabs_detected,
            "nestedNavDetected": parser.nested_nav,
            "searchDetected": parser.search_detected,
            "formsCount": parser.forms_count,
            "restrictedAccess": bool(is_blocked),
        })

    # Post-pass: infer dynamic route patterns using all discovered paths
    all_paths = [urlsplit(u).path or "/" for u in discovered_order]
    route_patterns: dict[str, dict[str, Any]] = {}
    for p in pages:
        pat, is_dyn = generalize_route_pattern(p["path"], all_paths)
        p["routePattern"] = pat
        p["isDynamicRoute"] = is_dyn
        entry = route_patterns.setdefault(pat, {
            "pattern": pat,
            "isDynamic": is_dyn,
            "templates": set(),
            "visitedUrls": [],
            "evidenceIds": [],
        })
        entry["templates"].add(p["template"])
        entry["visitedUrls"].append(p["url"])
        entry["evidenceIds"].append(p["evidenceId"])

    unvisited = [
        {"url": evidence_engine.redact_url(u), "path": urlsplit(u).path or "/"}
        for u in discovered_order
        if u not in visited
    ]
    total_discovered = len(discovered_set)
    coverage_ratio = round(len(visited) / total_discovered, 4) if total_discovered else 0.0

    formatted_patterns = [
        {
            "pattern": v["pattern"],
            "isDynamic": v["isDynamic"],
            "templates": sorted(v["templates"]),
            "sampleCount": len(v["visitedUrls"]),
            "visitedUrls": v["visitedUrls"],
            "evidenceIds": v["evidenceIds"],
        }
        for v in route_patterns.values()
    ]

    route_graph = {
        "schema": SCHEMA_ROUTE_GRAPH,
        "startUrl": evidence_engine.redact_url(norm_start),
        "allowedOrigins": sorted(origins),
        "stopReason": stop_reason,
        "exhausted": len(unvisited) == 0 and stop_reason == "completed",
        "budget": {
            "maxPages": cfg.max_pages,
            "maxDepth": cfg.max_depth,
            "maxTimeSec": cfg.max_time_sec,
            "maxQueryVariantsPerPath": cfg.max_query_variants_per_path,
        },
        "metrics": {
            "discoveredRoutes": total_discovered,
            "visitedRoutes": len(visited),
            "unvisitedRoutes": len(unvisited),
            "routeCoverage": coverage_ratio,
            "distinctTemplates": len({p["template"] for p in pages}),
            "distinctRoutePatterns": len(formatted_patterns),
            "duplicateCount": len(duplicates),
        },
        "routePatterns": formatted_patterns,
        "edges": edges,
        "unvisitedRoutes": unvisited,
        "blockedOrSkipped": blocked_or_skipped,
        "duplicates": duplicates,
    }

    page_inventory = {
        "schema": SCHEMA_PAGE_INVENTORY,
        "startUrl": evidence_engine.redact_url(norm_start),
        "pages": pages,
    }

    return {
        "routeGraph": route_graph,
        "pageInventory": page_inventory,
        "evidenceRecords": evidence_records,
    }


def write_discovery_artifacts(discovery: dict[str, Any], out_dir: Path) -> None:
    """Write routes-map.md, route-graph.json, page-inventory.json, and discovery-report.md."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rg = discovery["routeGraph"]
    pi = discovery["pageInventory"]
    (out_dir / "route-graph.json").write_text(json.dumps(rg, indent=2) + "\n", encoding="utf-8")
    (out_dir / "page-inventory.json").write_text(json.dumps(pi, indent=2) + "\n", encoding="utf-8")

    rm_lines = [
        "# Discovered Routes Map",
        "",
        f"- **Start URL**: `{rg['startUrl']}`",
        f"- **Route Coverage**: `{rg['metrics']['visitedRoutes']} / {rg['metrics']['discoveredRoutes']}` (`{rg['metrics']['routeCoverage']:.1%}`)",
        f"- **Stop Reason**: `{rg['stopReason']}` (exhausted: `{rg['exhausted']}`)",
        "",
        "| Route Pattern | Dynamic | Templates | Samples | Evidence IDs |",
        "|---|---|---|---:|---|",
    ]
    for pat in rg["routePatterns"]:
        rm_lines.append(
            f"| `{pat['pattern']}` | `{pat['isDynamic']}` | `{', '.join(pat['templates'])}` | {pat['sampleCount']} | `{', '.join(pat['evidenceIds'])}` |"
        )
    if rg["unvisitedRoutes"]:
        rm_lines.extend(["", "## Unvisited / Out-of-Budget Routes", ""])
        for u in rg["unvisitedRoutes"]:
            rm_lines.append(f"- `{u['path']}` ({u['url']})")
    (out_dir / "routes-map.md").write_text("\n".join(rm_lines) + "\n", encoding="utf-8")

    dr_lines = [
        "# Discovery Intelligence Report",
        "",
        f"- **Visited Pages**: {rg['metrics']['visitedRoutes']}",
        f"- **Discovered URLs**: {rg['metrics']['discoveredRoutes']}",
        f"- **Distinct Templates**: {rg['metrics']['distinctTemplates']}",
        f"- **Duplicate Pages Detected**: {rg['metrics']['duplicateCount']}",
        f"- **Coverage**: `{rg['metrics']['routeCoverage']:.1%}`",
        "",
        "## Page Inventory",
        "",
        "| Path | Template | HTTP | Pagination | Tabs | Nested Nav | Search | Restricted | Evidence ID |",
        "|---|---|---:|---|---|---|---|---|---|",
    ]
    for p in pi["pages"]:
        dr_lines.append(
            f"| `{p['path']}` | `{p['template']}` | {p['httpStatus']} | `{p['paginationDetected']}` | `{p['tabsDetected']}` | `{p['nestedNavDetected']}` | `{p['searchDetected']}` | `{p['restrictedAccess']}` | `{p['evidenceId']}` |"
        )
    (out_dir / "discovery-report.md").write_text("\n".join(dr_lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("url", help="Authorized start URL")
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--max-pages", type=int, default=25)
    ap.add_argument("--max-depth", type=int, default=3)
    ap.add_argument("--max-time", type=float, default=30.0)
    args = ap.parse_args(argv)

    res = discover_website(
        args.url,
        budget=CrawlBudget(max_pages=args.max_pages, max_depth=args.max_depth, max_time_sec=args.max_time),
    )
    write_discovery_artifacts(res, args.out_dir)
    print(json.dumps(res["routeGraph"]["metrics"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
