#!/usr/bin/env python3
"""DeepCloner Network & API Intelligence Engine (Phase 5).

Classifies observed REST, GraphQL, and WebSocket traffic into structural
API inventories and route/component data dependency maps without logging
secrets, cookies, authorization headers, API keys, or PII. Distinguishes
OBSERVED vs INFERRED endpoints and recommends backend implementation options.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_engine  # noqa: E402

SCHEMA_API_INVENTORY = "deepcloner-api-inventory/v1"
SCHEMA_DATA_DEPENDENCY = "deepcloner-data-dependency-map/v1"

BACKEND_STRATEGIES = (
    "REUSE_EXISTING_BACKEND",
    "BUILD_COMPATIBLE_API",
    "MOCK_PROTOTYPE_DATA",
    "STATIC_IMPLEMENTATION",
)

PAGINATION_KEYS = {"page", "per_page", "limit", "offset", "cursor", "next", "after", "before", "pageSize"}
FILTER_KEYS = {"q", "query", "search", "filter", "sort", "order", "category", "status", "tag", "locale"}


def _schema_shape(value: Any, depth: int = 0) -> Any:
    """Extract structural types only (never raw scalar secret/PII values)."""
    if depth >= 6:
        return "max_depth"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        if not value:
            return ["unknown"]
        return [_schema_shape(value[0], depth + 1)]
    if isinstance(value, dict):
        return {
            evidence_engine.redact_sensitive_text(str(k)): (
                "[REDACTED_FIELD]"
                if (evidence_engine.SENSITIVE_PARAM_RE.match(str(k)) or str(k).lower() in evidence_engine.SENSITIVE_KEY_NAMES)
                else _schema_shape(v, depth + 1)
            )
            for k, v in list(value.items())[:40]
        }
    return type(value).__name__


def _detect_protocol(req: dict[str, Any]) -> str:
    scheme = urlsplit(str(req.get("url") or "")).scheme.lower()
    rtype = str(req.get("protocol") or req.get("type") or "").lower()
    path = urlsplit(str(req.get("url") or "")).path.lower()
    if scheme in ("ws", "wss") or "websocket" in rtype or rtype == "ws":
        return "WebSocket"
    body = req.get("requestBody")
    if "graphql" in path or (isinstance(body, dict) and ("query" in body or "operationName" in body)):
        return "GraphQL"
    return "REST"


def _extract_graphql_info(req: dict[str, Any]) -> dict[str, Any]:
    body = req.get("requestBody")
    op_name = "anonymous"
    op_type = "query"
    var_keys: list[str] = []
    if isinstance(body, dict):
        op_name = str(body.get("operationName") or "anonymous")
        q_text = str(body.get("query") or "")
        if re.match(r"^\s*mutation\b", q_text):
            op_type = "mutation"
        elif re.match(r"^\s*subscription\b", q_text):
            op_type = "subscription"
        if isinstance(body.get("variables"), dict):
            var_keys = sorted(str(k) for k in body["variables"].keys())
    return {"operationName": op_name, "operationType": op_type, "variableKeys": var_keys}


def recommend_backend_strategy(
    *,
    endpoints: list[dict[str, Any]],
    has_mutations: bool,
    authorized_backend_reuse: bool = False,
    prototype_only: bool = False,
) -> dict[str, Any]:
    """Recommend an explicit non-defaulting backend integration strategy for the Blueprint."""
    if not endpoints:
        strategy = "STATIC_IMPLEMENTATION"
        rationale = "Zero dynamic REST/GraphQL/WebSocket API traffic observed; static rendering suffices."
    elif authorized_backend_reuse:
        strategy = "REUSE_EXISTING_BACKEND"
        rationale = "Owner-authorized integration permits connecting directly to the existing backend endpoints."
    elif prototype_only:
        strategy = "MOCK_PROTOTYPE_DATA"
        rationale = "Prototype scope without backend ownership; mock responses matching observed shapes cleanly."
    else:
        strategy = "BUILD_COMPATIBLE_API"
        rationale = (
            "Dynamic API requests/mutations observed without existing backend ownership; implement clean "
            "compatible endpoints without assuming private server database schemas."
        )

    return {
        "recommendedStrategy": strategy,
        "rationale": rationale,
        "hasMutations": has_mutations,
        "options": [
            {"id": "REUSE_EXISTING_BACKEND", "description": "Connect to existing authorized API endpoints."},
            {"id": "BUILD_COMPATIBLE_API", "description": "Implement compatible new backend routes per approved contract."},
            {"id": "MOCK_PROTOTYPE_DATA", "description": "Use deterministic local fixtures/mock data for UI prototype."},
            {"id": "STATIC_IMPLEMENTATION", "description": "Serve static data without runtime API layer."},
        ],
    }


def analyze_network_traffic(
    *,
    events: list[dict[str, Any]],
    page_route: str = "/",
    authorized_backend_reuse: bool = False,
    prototype_only: bool = False,
) -> dict[str, Any]:
    """Analyze captured HTTP/GraphQL/WebSocket events safely and map component data dependencies."""
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    evidence_records: list[dict[str, Any]] = []
    deps: list[dict[str, Any]] = []
    has_mutations = False

    for ev in events:
        raw_url = str(ev.get("url") or "")
        if not raw_url:
            continue
        parsed = urlsplit(raw_url)
        if parsed.scheme.lower() not in ("http", "https", "ws", "wss"):
            continue
        safe_url = evidence_engine.redact_url(raw_url)
        safe_path = evidence_engine.redact_sensitive_text(parsed.path or "/")
        clean_path = re.sub(r"/[0-9a-f]{8,}(?=/|$)", "/:id", safe_path, flags=re.I)
        clean_path = re.sub(r"/\d{2,}(?=/|$)", "/:id", clean_path)
        protocol = _detect_protocol(ev)
        method = str(ev.get("method") or ("WS" if protocol == "WebSocket" else "GET")).upper()
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            has_mutations = True

        q_keys = [k for k, _ in parse_qsl(parsed.query, keep_blank_values=True)]
        pagination_params = sorted(k for k in q_keys if k in PAGINATION_KEYS)
        filter_params = sorted(k for k in q_keys if k in FILTER_KEYS)
        status = ev.get("status")
        inferred_only = bool(ev.get("inferred", False))

        req_shape = _schema_shape(ev.get("requestBody")) if ev.get("requestBody") is not None else None
        resp_shape = _schema_shape(ev.get("responseBody")) if ev.get("responseBody") is not None else None
        gql = _extract_graphql_info(ev) if protocol == "GraphQL" else None
        if gql and gql["operationType"] == "mutation":
            has_mutations = True

        key = (protocol, method, clean_path + (f"#{gql['operationName']}" if gql else ""))
        entry = grouped.setdefault(key, {
            "endpointId": "api-" + hashlib.sha256("|".join(key).encode()).hexdigest()[:10],
            "protocol": protocol,
            "method": method,
            "pathPattern": clean_path,
            "sampleUrl": safe_url,
            "classification": "INFERRED" if inferred_only else "OBSERVED",
            "statusesObserved": set(),
            "paginationParams": set(),
            "filterParams": set(),
            "loadingStateObserved": False,
            "errorHandlingObserved": False,
            "requestSchemaShape": req_shape,
            "responseSchemaShape": resp_shape,
            "graphql": gql,
            "wsTopics": set(),
            "routes": set(),
            "components": set(),
            "evidenceIds": [],
        })

        if isinstance(status, int):
            entry["statusesObserved"].add(status)
            if status >= 400:
                entry["errorHandlingObserved"] = True
        if ev.get("loadingObserved"):
            entry["loadingStateObserved"] = True
        if ev.get("errorUiObserved"):
            entry["errorHandlingObserved"] = True
        entry["paginationParams"].update(pagination_params)
        entry["filterParams"].update(filter_params)
        if ev.get("wsTopic"):
            entry["wsTopics"].add(evidence_engine.redact_sensitive_text(str(ev["wsTopic"])))
        route_ref = str(ev.get("route") or page_route)
        comp_ref = str(ev.get("componentRef") or "page")
        entry["routes"].add(route_ref)
        entry["components"].add(comp_ref)

        ev_rec = evidence_engine.create_evidence_record(
            url=safe_url,
            route=route_ref,
            viewport={"width": 1440, "height": 900},
            device_profile="network-observer",
            selector=comp_ref,
            component_ref=comp_ref,
            observed_data={
                "protocol": protocol,
                "method": method,
                "pathPattern": clean_path,
                "status": status,
                "paginationParams": pagination_params,
                "filterParams": filter_params,
                "responseShape": resp_shape,
            },
            interaction_state=str(ev.get("interactionState") or "default"),
            source="inferred" if inferred_only else "network_observer",
            verification_status="INFERRED" if inferred_only else "VERIFIED",
            inference_explanation="Inferred from client bundle or reference clues rather than live network event." if inferred_only else "",
        )
        evidence_records.append(ev_rec)
        entry["evidenceIds"].append(ev_rec["evidenceId"])
        deps.append({
            "route": route_ref,
            "componentRef": comp_ref,
            "endpointId": entry["endpointId"],
            "evidenceId": ev_rec["evidenceId"],
            "triggersOnState": str(ev.get("interactionState") or "default"),
            "loadingObserved": bool(ev.get("loadingObserved", False)),
            "errorUiObserved": bool(ev.get("errorUiObserved", False)),
        })

    endpoints_out: list[dict[str, Any]] = []
    for v in grouped.values():
        endpoints_out.append({
            "endpointId": v["endpointId"],
            "protocol": v["protocol"],
            "method": v["method"],
            "pathPattern": v["pathPattern"],
            "sampleUrl": v["sampleUrl"],
            "classification": v["classification"],
            "statusesObserved": sorted(v["statusesObserved"]),
            "paginationParams": sorted(v["paginationParams"]),
            "filterParams": sorted(v["filterParams"]),
            "loadingStateObserved": v["loadingStateObserved"],
            "errorHandlingObserved": v["errorHandlingObserved"],
            "requestSchemaShape": v["requestSchemaShape"],
            "responseSchemaShape": v["responseSchemaShape"],
            "graphql": v["graphql"],
            "wsTopics": sorted(v["wsTopics"]),
            "routes": sorted(v["routes"]),
            "components": sorted(v["components"]),
            "evidenceIds": v["evidenceIds"],
        })

    strategy = recommend_backend_strategy(
        endpoints=endpoints_out,
        has_mutations=has_mutations,
        authorized_backend_reuse=authorized_backend_reuse,
        prototype_only=prototype_only,
    )

    api_inventory = {
        "schema": SCHEMA_API_INVENTORY,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "secretsStripped": True,
        "totalEndpoints": len(endpoints_out),
        "protocolCounts": {
            p: sum(1 for e in endpoints_out if e["protocol"] == p)
            for p in ("REST", "GraphQL", "WebSocket")
        },
        "observedCount": sum(1 for e in endpoints_out if e["classification"] == "OBSERVED"),
        "inferredCount": sum(1 for e in endpoints_out if e["classification"] == "INFERRED"),
        "backendStrategy": strategy,
        "endpoints": endpoints_out,
    }

    dep_map = {
        "schema": SCHEMA_DATA_DEPENDENCY,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "dependencies": deps,
    }

    return {
        "apiInventory": api_inventory,
        "dataDependencyMap": dep_map,
        "evidenceRecords": evidence_records,
    }


def write_network_artifacts(result: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    inv = result["apiInventory"]
    dep = result["dataDependencyMap"]
    (out_dir / "api-inventory.json").write_text(json.dumps(inv, indent=2) + "\n", encoding="utf-8")
    (out_dir / "data-dependency-map.json").write_text(json.dumps(dep, indent=2) + "\n", encoding="utf-8")

    strat = inv["backendStrategy"]
    lines = [
        "# Network & API Intelligence Analysis",
        "",
        f"- **Endpoints Discovered**: {inv['totalEndpoints']} (`OBSERVED={inv['observedCount']}`, `INFERRED={inv['inferredCount']}`)",
        f"- **Protocols**: `REST={inv['protocolCounts']['REST']}`, `GraphQL={inv['protocolCounts']['GraphQL']}`, `WebSocket={inv['protocolCounts']['WebSocket']}`",
        f"- **Recommended Backend Option**: `{strat['recommendedStrategy']}` — {strat['rationale']}",
        "- **Privacy Guarantee**: Cookies, authorization headers, tokens, API keys, and raw values are never persisted.",
        "",
        "| Endpoint ID | Protocol | Method | Path Pattern | Class | Pagination | Filtering | Evidence IDs |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for e in inv["endpoints"]:
        lines.append(
            f"| `{e['endpointId']}` | `{e['protocol']}` | `{e['method']}` | `{e['pathPattern']}` | `{e['classification']}` | `{', '.join(e['paginationParams']) or '-'}` | `{', '.join(e['filterParams']) or '-'}` | `{', '.join(e['evidenceIds'])}` |"
        )
    (out_dir / "network-analysis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, type=Path, help="Captured network events JSON")
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--reuse-backend", action="store_true")
    ap.add_argument("--prototype-only", action="store_true")
    args = ap.parse_args(argv)

    raw = json.loads(args.input.read_text(encoding="utf-8"))
    events = raw if isinstance(raw, list) else (raw.get("events") or raw.get("resources") or [])
    res = analyze_network_traffic(
        events=events,
        authorized_backend_reuse=args.reuse_backend,
        prototype_only=args.prototype_only,
    )
    write_network_artifacts(res, args.out_dir)
    print(json.dumps({
        "totalEndpoints": res["apiInventory"]["totalEndpoints"],
        "strategy": res["apiInventory"]["backendStrategy"]["recommendedStrategy"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
