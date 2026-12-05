"""Authorized Asset & Media Intelligence Pipeline for DeepCloner (Phase 7)."""
from __future__ import annotations

import hashlib
import json
import mimetypes
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_engine  # noqa: E402

AUTHORIZED_LICENSES = {"AUTHORIZED_MIT", "AUTHORIZED_PUBLIC_DOMAIN", "AUTHORIZED_OWNER"}
SCHEMA_ASSET_INVENTORY = "deepcloner-asset-inventory/v2"
THUMB_SUFFIX_RE = re.compile(r"([_-](?:thumb|small|sm|md|lg|\d+x\d+))(?=\.[a-z0-9]+$)", re.I)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def image_dimensions(path: Path) -> list[int] | None:
    try:
        with Image.open(path) as img:
            return [int(img.width), int(img.height)]
    except Exception:
        return None


def build_asset_manifest(
    assets: list[dict[str, Any]],
    strict_fidelity: bool = True,
) -> dict[str, Any]:
    """Validate asset rights and produce ASSET_MANIFEST.json."""
    entries: list[dict[str, Any]] = []
    blocked: list[str] = []

    for idx, item in enumerate(assets):
        license_status = str(item.get("licenseStatus") or "ASSET_RIGHTS_BLOCKED")
        source_url = str(item.get("sourceUrl") or "")
        asset_type = str(item.get("assetType") or "image")
        usage_location = str(item.get("usageLocation") or "")
        evidence_id = str(item.get("evidenceId") or f"ev-{idx + 1:04d}")
        local_path = item.get("localPath")

        content_hash = item.get("contentHash")
        dimensions = item.get("dimensions")
        mime_type = item.get("mimeType") or (mimetypes.guess_type(source_url)[0] or "application/octet-stream")

        if local_path and Path(local_path).is_file():
            p = Path(local_path)
            content_hash = content_hash or sha256_file(p)
            dimensions = dimensions or image_dimensions(p)

        if license_status in AUTHORIZED_LICENSES and item.get("downloadStatus") == "REUSED_EXACT":
            status = "AUTHORIZED_REUSED"
        else:
            status = "ASSET_RIGHTS_BLOCKED"
            blocked.append(source_url or usage_location)

        entries.append({
            "evidenceId": evidence_id,
            "sourceUrl": source_url,
            "assetType": asset_type,
            "contentHash": content_hash,
            "dimensions": dimensions,
            "mimeType": mime_type,
            "usageLocation": usage_location,
            "licenseStatus": license_status,
            "downloadStatus": item.get("downloadStatus") or "BLOCKED",
            "localPath": str(item.get("relativePath") or local_path or ""),
            "status": status,
        })

    overall = "PASS" if (not blocked or not strict_fidelity) else "ASSET_RIGHTS_BLOCKED"
    return {
        "schema": "deepcloner-asset-manifest/v1",
        "strictFidelity": strict_fidelity,
        "status": overall,
        "totalAssets": len(entries),
        "authorizedCount": len(entries) - len(blocked),
        "blockedCount": len(blocked),
        "assets": entries,
    }


def copy_authorized_asset(
    src_file: Path,
    dest_file: Path,
    *,
    source_url: str,
    usage_location: str,
    license_status: str,
    evidence_id: str,
    relative_path: str,
) -> dict[str, Any]:
    """Copy an authorized asset verbatim without altering or inventing SVG substitutes."""
    if license_status not in AUTHORIZED_LICENSES:
        return {
            "sourceUrl": source_url,
            "assetType": "image",
            "usageLocation": usage_location,
            "licenseStatus": "ASSET_RIGHTS_BLOCKED",
            "downloadStatus": "BLOCKED",
            "evidenceId": evidence_id,
        }
    dest_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_file, dest_file)
    return {
        "sourceUrl": source_url,
        "assetType": "image",
        "contentHash": sha256_file(dest_file),
        "dimensions": image_dimensions(dest_file),
        "mimeType": mimetypes.guess_type(dest_file.name)[0] or "application/octet-stream",
        "usageLocation": usage_location,
        "licenseStatus": license_status,
        "downloadStatus": "REUSED_EXACT",
        "localPath": str(dest_file),
        "relativePath": relative_path,
        "evidenceId": evidence_id,
    }


def write_asset_manifest(manifest: dict[str, Any], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def _classify_image_role(src: str, width: int, height: int) -> str:
    low = src.lower()
    if "logo" in low or "brand" in low:
        return "logo"
    if "thumb" in low or (width > 0 and height > 0 and max(width, height) <= 180):
        return "thumbnail"
    if "hero" in low or "banner" in low or (width >= 900 and height >= 360):
        return "hero"
    return "content_image"


def analyze_media_assets(
    *,
    records: list[dict[str, Any]],
    authorized_assets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build deep Asset & Media Intelligence inventory classifying images/SVGs/icons/videos/fonts without unauthorized downloading."""
    auth_by_url = {
        str(a.get("sourceUrl") or ""): a
        for a in (authorized_assets or [])
        if isinstance(a, dict)
    }

    items: dict[str, dict[str, Any]] = {}
    evidence_records: list[dict[str, Any]] = []
    seen_hashes: dict[str, str] = {}
    stem_groups: dict[str, list[str]] = {}

    def _register(
        *,
        key: str,
        asset_type: str,
        role: str,
        source_url: str,
        route: str,
        component_ref: str,
        natural_w: int,
        natural_h: int,
        rendered_w: int,
        rendered_h: int,
        lazy: bool,
        responsive: bool,
        license_status: str,
        content_hash: str | None,
    ) -> None:
        safe_url = evidence_engine.redact_url(source_url) if source_url.startswith(("http://", "https://")) else source_url
        ev = evidence_engine.create_evidence_record(
            url=safe_url or f"https://example.invalid{route}",
            route=route,
            viewport={"width": 1440, "height": 900},
            device_profile="asset-analyzer",
            selector=component_ref,
            component_ref=component_ref,
            observed_data={"assetType": asset_type, "role": role, "natural": [natural_w, natural_h], "lazy": lazy, "responsive": responsive},
            source="dom_inspector",
        )
        evidence_records.append(ev)

        nat_ratio = round(natural_w / natural_h, 3) if natural_w > 0 and natural_h > 0 else None
        ren_ratio = round(rendered_w / rendered_h, 3) if rendered_w > 0 and rendered_h > 0 else None
        ratio_distortion = bool(nat_ratio and ren_ratio and abs(nat_ratio - ren_ratio) > 0.25)

        entry = items.setdefault(key, {
            "assetId": "asset-" + hashlib.sha256(key.encode()).hexdigest()[:10],
            "assetType": asset_type,
            "role": role,
            "sourceUrl": safe_url,
            "contentHash": content_hash,
            "dimensions": [natural_w, natural_h] if (natural_w or natural_h) else None,
            "renderedDimensions": [rendered_w, rendered_h] if (rendered_w or rendered_h) else None,
            "naturalAspectRatio": nat_ratio,
            "renderedAspectRatio": ren_ratio,
            "aspectRatioDistortion": ratio_distortion,
            "lazyLoaded": lazy,
            "responsiveSrcset": responsive,
            "duplicateOf": seen_hashes.get(content_hash) if content_hash and content_hash in seen_hashes and seen_hashes[content_hash] != safe_url else None,
            "licenseStatus": license_status,
            "reusableWithoutExtraPermission": license_status in AUTHORIZED_LICENSES,
            "usedByRoutes": set(),
            "usedByComponents": set(),
            "evidenceIds": [],
        })
        if content_hash and content_hash not in seen_hashes:
            seen_hashes[content_hash] = safe_url
        entry["usedByRoutes"].add(route)
        entry["usedByComponents"].add(component_ref)
        entry["evidenceIds"].append(ev["evidenceId"])
        if lazy:
            entry["lazyLoaded"] = True
        if responsive:
            entry["responsiveSrcset"] = True

        if asset_type == "image" and safe_url:
            stem = THUMB_SUFFIX_RE.sub("", urlsplit(safe_url).path or safe_url)
            stem_groups.setdefault(stem, []).append(entry["assetId"])

    for rec in records:
        route = str(rec.get("route") or "/")
        for idx, img in enumerate(rec.get("images") or []):
            src = str(img.get("currentSrc") or img.get("src") or img.get("dataSrc") or "")
            auth = auth_by_url.get(src, {})
            box = img.get("box") or {}
            nw, nh = int(img.get("naturalWidth") or 0), int(img.get("naturalHeight") or 0)
            rw, rh = int(box.get("width") or 0), int(box.get("height") or 0)
            lazy = (img.get("loading") == "lazy") or bool(img.get("dataSrc"))
            responsive = bool(img.get("srcset") or img.get("sizes") or img.get("inPicture"))
            _register(
                key=f"img|{src or idx}",
                asset_type="image",
                role=_classify_image_role(src, nw or rw, nh or rh),
                source_url=src,
                route=route,
                component_ref=f"img[{idx}]",
                natural_w=nw,
                natural_h=nh,
                rendered_w=rw,
                rendered_h=rh,
                lazy=lazy,
                responsive=responsive,
                license_status=str(auth.get("licenseStatus") or "UNVERIFIED_RIGHTS"),
                content_hash=auth.get("contentHash"),
            )

        for idx, svg in enumerate(rec.get("svgs") or []):
            vb = str(svg.get("viewBox") or "")
            cls = str(svg.get("className") or "")
            w = int(float(svg["width"])) if str(svg.get("width", "")).isdigit() else 0
            h = int(float(svg["height"])) if str(svg.get("height", "")).isdigit() else 0
            is_icon = (w <= 48 and h <= 48) or ("icon" in cls.lower())
            _register(
                key=f"svg|{cls}|{vb}|{w}x{h}",
                asset_type="icon" if is_icon else "svg",
                role="ui_icon" if is_icon else "illustration",
                source_url=f"inline://svg/{cls or idx}",
                route=route,
                component_ref=f"svg[{idx}]",
                natural_w=w,
                natural_h=h,
                rendered_w=w,
                rendered_h=h,
                lazy=False,
                responsive=bool(vb),
                license_status="OBSERVED_INLINE_SVG",
                content_hash=hashlib.sha256(f"{cls}|{vb}|{w}|{h}".encode()).hexdigest()[:16],
            )

        for idx, vid in enumerate(rec.get("videos") or []):
            vsrc = str(vid.get("src") or f"video[{idx}]")
            box = vid.get("box") or {}
            _register(
                key=f"video|{vsrc}",
                asset_type="video",
                role="video_media",
                source_url=vsrc,
                route=route,
                component_ref=f"video[{idx}]",
                natural_w=0,
                natural_h=0,
                rendered_w=int(box.get("width") or 0),
                rendered_h=int(box.get("height") or 0),
                lazy=vid.get("preload") == "none",
                responsive=False,
                license_status=str(auth_by_url.get(vsrc, {}).get("licenseStatus") or "UNVERIFIED_RIGHTS"),
                content_hash=None,
            )

        for fidx, font in enumerate(rec.get("loadedFonts") or []):
            fam = str(font.get("family") or f"font-{fidx}")
            weight = str(font.get("weight") or "400")
            _register(
                key=f"font|{fam}|{weight}|{font.get('style', 'normal')}",
                asset_type="font",
                role="webfont",
                source_url=f"font://{fam}@{weight}",
                route=route,
                component_ref="document.fonts",
                natural_w=0,
                natural_h=0,
                rendered_w=0,
                rendered_h=0,
                lazy=False,
                responsive=True,
                license_status="FONT_LICENSE_REVIEW_REQUIRED",
                content_hash=None,
            )

    thumbnail_pairs = [
        {"stem": stem, "assetIds": ids}
        for stem, ids in stem_groups.items()
        if len(ids) >= 2
    ]

    assets_list: list[dict[str, Any]] = []
    type_counts: dict[str, int] = {}
    for entry in items.values():
        at = entry["assetType"]
        type_counts[at] = type_counts.get(at, 0) + 1
        assets_list.append({
            **entry,
            "usedByRoutes": sorted(entry["usedByRoutes"]),
            "usedByComponents": sorted(entry["usedByComponents"]),
        })

    inventory = {
        "schema": SCHEMA_ASSET_INVENTORY,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "autoDownloadForbidden": True,
        "totalAssets": len(assets_list),
        "countsByType": type_counts,
        "thumbnailOrVariantPairs": thumbnail_pairs,
        "assets": assets_list,
    }
    return {"assetInventory": inventory, "evidenceRecords": evidence_records}


def write_asset_intelligence_artifacts(result: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    inv = result["assetInventory"]
    (out_dir / "asset-inventory.json").write_text(json.dumps(inv, indent=2) + "\n", encoding="utf-8")

    map_lines = [
        "# Asset Mapping by Route & Component",
        "",
        "| Asset ID | Type | Role | Routes | Components | Rights Status | Evidence IDs |",
        "|---|---|---|---|---|---|---|",
    ]
    for a in inv["assets"]:
        map_lines.append(
            f"| `{a['assetId']}` | `{a['assetType']}` | `{a['role']}` | `{', '.join(a['usedByRoutes'])}` | `{', '.join(a['usedByComponents'])}` | `{a['licenseStatus']}` | `{', '.join(a['evidenceIds'])}` |"
        )
    (out_dir / "asset-mapping.md").write_text("\n".join(map_lines) + "\n", encoding="utf-8")

    usage_lines = [
        "# Asset & Media Usage Report",
        "",
        f"- **Total Assets**: {inv['totalAssets']}",
        f"- **Counts By Type**: `{json.dumps(inv['countsByType'])}`",
        f"- **Thumbnail / Size Variant Groups**: {len(inv['thumbnailOrVariantPairs'])}",
        f"- **Distorted Aspect Ratios**: {sum(1 for a in inv['assets'] if a['aspectRatioDistortion'])}",
        f"- **Lazy Loaded Images**: {sum(1 for a in inv['assets'] if a['lazyLoaded'])}",
        f"- **Responsive (`srcset`/`sizes`/`<picture>`) Images**: {sum(1 for a in inv['assets'] if a['responsiveSrcset'])}",
        "- **Download Policy**: Unauthorized assets are never auto-downloaded (`UNVERIFIED_RIGHTS`).",
        "",
    ]
    (out_dir / "asset-usage-report.md").write_text("\n".join(usage_lines) + "\n", encoding="utf-8")
