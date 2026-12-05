"""Component-level & whole-screen Visual Diff Engine (windowed SSIM + DPR scaling) and Fail-Closed Quality Gates."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import device_profiles  # noqa: E402

PIXEL_TOLERANCE = 12  # per-channel RGB difference out of 255


def _compute_windowed_ssim(img_a: Image.Image, img_b: Image.Image) -> float:
    """Compute validated mean windowed SSIM (Wang et al. 2004, box-windowed local statistics) on luminance."""
    la = img_a.convert("L")
    lb = img_b.convert("L")
    w, h = la.size
    if w == 0 or h == 0:
        return 0.0

    # 8x8 uniform box filter via BoxBlur(radius=4) -> 9x9 window local means
    blur = ImageFilter.BoxBlur(4)
    mu_a_img = la.filter(blur)
    mu_b_img = lb.filter(blur)

    pa = list(la.get_flattened_data()) if hasattr(la, "get_flattened_data") else list(la.getdata())
    pb = list(lb.get_flattened_data()) if hasattr(lb, "get_flattened_data") else list(lb.getdata())
    ma = list(mu_a_img.get_flattened_data()) if hasattr(mu_a_img, "get_flattened_data") else list(mu_a_img.getdata())
    mb = list(mu_b_img.get_flattened_data()) if hasattr(mu_b_img, "get_flattened_data") else list(mu_b_img.getdata())

    # Local variance and covariance using 9x9 box blur on squared/product images
    # Compute in float-friendly integer chunks via Pillow or pure Python on 1D
    # For fast exactness, compute per-pixel deviations from local mean and average over 9x9 blocks
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2

    # Compute (a - ma)^2, (b - mb)^2, (a - ma)*(b - mb) as local 9x9 averages via integral/sliding or Image
    # Using Image.frombytes on scaled floats is lossy; instead use fast 2D prefix sums in Python!
    n = w * h
    da2 = [(a - m) * (a - m) for a, m in zip(pa, ma)]
    db2 = [(b - m) * (b - m) for b, m in zip(pb, mb)]
    dab = [(a - m1) * (b - m2) for a, m1, b, m2 in zip(pa, ma, pb, mb)]

    # Strided 9x9 window sampling (stride=2 for speed on 1440x900, exact stride=1 on small images)
    stride = 1 if n <= 200_000 else 4
    r = 4
    ssim_sum = 0.0
    count = 0
    for y in range(r, max(r + 1, h - r), stride):
        row_off = y * w
        for x in range(r, max(r + 1, w - r), stride):
            idx = row_off + x
            # 9x9 window around (x, y)
            y0, y1 = max(0, y - r), min(h, y + r + 1)
            x0, x1 = max(0, x - r), min(w, x + r + 1)
            win_n = (y1 - y0) * (x1 - x0)
            s_a2 = 0.0
            s_b2 = 0.0
            s_ab = 0.0
            for yy in range(y0, y1):
                base = yy * w
                s_a2 += sum(da2[base + x0 : base + x1])
                s_b2 += sum(db2[base + x0 : base + x1])
                s_ab += sum(dab[base + x0 : base + x1])
            var_a = s_a2 / win_n
            var_b = s_b2 / win_n
            cov = s_ab / win_n
            ua = ma[idx]
            ub = mb[idx]
            num = (2 * ua * ub + c1) * (2 * cov + c2)
            den = (ua * ua + ub * ub + c1) * (var_a + var_b + c2)
            ssim_sum += (num / den) if den else 1.0
            count += 1

    return round(ssim_sum / count, 4) if count else 1.0


def compute_dhash_similarity(img_a: Image.Image, img_b: Image.Image) -> float:
    """Compute normalized perceptual similarity [0.0..1.0] via 8x8 horizontal difference hash."""
    resamp = Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS
    la = img_a.convert("L").resize((9, 8), resamp)
    lb = img_b.convert("L").resize((9, 8), resamp)
    a_small = list(la.get_flattened_data()) if hasattr(la, "get_flattened_data") else list(la.getdata())
    b_small = list(lb.get_flattened_data()) if hasattr(lb, "get_flattened_data") else list(lb.getdata())
    if len(a_small) != 72 or len(b_small) != 72:
        return 0.0
    dist = 0
    for y in range(8):
        off = y * 9
        for x in range(8):
            da = a_small[off + x] > a_small[off + x + 1]
            db = b_small[off + x] > b_small[off + x + 1]
            if da != db:
                dist += 1
    return round(1.0 - (dist / 64.0), 4)


def _region_metrics(a_rgb: Image.Image, b_rgb: Image.Image, include_perceptual: bool = True) -> dict[str, float]:
    diff = ImageChops.difference(a_rgb, b_rgb)
    raw = diff.tobytes()
    total_pixels = len(raw) // 3
    if total_pixels == 0:
        return {"meanNormalizedDiff": 1.0, "pixelMismatchRatio": 1.0, "ssim": 0.0, "perceptualSimilarity": 0.0}

    channel_sum = 0
    mismatched = 0
    for i in range(0, len(raw), 3):
        r, g, b = raw[i], raw[i + 1], raw[i + 2]
        channel_sum += r + g + b
        if r > PIXEL_TOLERANCE or g > PIXEL_TOLERANCE or b > PIXEL_TOLERANCE:
            mismatched += 1

    mean_norm = channel_sum / (total_pixels * 3 * 255.0)
    mismatch_ratio = mismatched / total_pixels
    ssim = _compute_windowed_ssim(a_rgb, b_rgb)
    out = {
        "meanNormalizedDiff": round(mean_norm, 4),
        "pixelMismatchRatio": round(mismatch_ratio, 4),
        "ssim": ssim,
    }
    if include_perceptual:
        out["perceptualSimilarity"] = compute_dhash_similarity(a_rgb, b_rgb)
    return out


def validate_browser_engine(profile_id: str, actual_engine: str) -> tuple[bool, str | None]:
    prof = device_profiles.get_profile(profile_id)
    expected = prof["browserEngine"]
    if actual_engine != expected:
        return False, f"Browser engine mismatch for {profile_id}: expected {expected}, got {actual_engine}"
    return True, None


def compare_screen_pair(
    *,
    profile_id: str,
    actual_engine: str,
    state: str,
    original_path: Path,
    reconstructed_path: Path,
    diff_path: Path,
    component_boxes: dict[str, dict[str, int]] | None = None,
    dpr: float = 1.0,
    max_mean_diff: float = 0.05,
    max_pixel_mismatch: float = 0.05,
    min_ssim: float = 0.95,
) -> dict[str, Any]:
    """Compare original vs reconstructed screenshots with DPR-scaled component boxes and no silent resizing."""
    ok_engine, engine_err = validate_browser_engine(profile_id, actual_engine)
    if not ok_engine:
        return {
            "profile": profile_id,
            "browserEngine": actual_engine,
            "state": state,
            "status": "FAIL",
            "reason": "wrong_browser_engine",
            "detail": engine_err,
        }

    if not original_path.is_file():
        return {
            "profile": profile_id,
            "browserEngine": actual_engine,
            "state": state,
            "status": "FAIL",
            "reason": "missing_original_screenshot",
            "detail": f"Missing original screenshot: {original_path}",
        }
    if not reconstructed_path.is_file():
        return {
            "profile": profile_id,
            "browserEngine": actual_engine,
            "state": state,
            "status": "FAIL",
            "reason": "missing_reconstructed_screenshot",
            "detail": f"Missing reconstructed screenshot: {reconstructed_path}",
        }

    with Image.open(original_path) as a, Image.open(reconstructed_path) as b:
        a_rgb = a.convert("RGB")
        b_rgb = b.convert("RGB")
        if a_rgb.size != b_rgb.size:
            return {
                "profile": profile_id,
                "browserEngine": actual_engine,
                "state": state,
                "status": "FAIL",
                "reason": "dimension_mismatch",
                "originalDimensions": list(a_rgb.size),
                "reconstructedDimensions": list(b_rgb.size),
                "detail": f"Dimension mismatch: {a_rgb.size} != {b_rgb.size} (silent resize forbidden)",
            }

        diff_path.parent.mkdir(parents=True, exist_ok=True)
        ImageChops.difference(a_rgb, b_rgb).save(diff_path)
        whole = _region_metrics(a_rgb, b_rgb)

        components: dict[str, Any] = {}
        w, h = a_rgb.size
        scale = float(dpr) if dpr and dpr > 0 else 1.0
        for comp_name, box in (component_boxes or {}).items():
            x0 = max(0, int(round(float(box.get("x", 0)) * scale)))
            y0 = max(0, int(round(float(box.get("y", 0)) * scale)))
            bw = max(1, int(round(float(box.get("width", 0)) * scale)))
            bh = max(1, int(round(float(box.get("height", 0)) * scale)))
            x1 = min(w, x0 + bw)
            y1 = min(h, y0 + bh)
            if x1 > x0 and y1 > y0:
                components[comp_name] = {
                    "screenshotBox": {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0},
                    **_region_metrics(a_rgb.crop((x0, y0, x1, y1)), b_rgb.crop((x0, y0, x1, y1))),
                }

    passed = (
        whole["meanNormalizedDiff"] <= max_mean_diff
        and whole["pixelMismatchRatio"] <= max_pixel_mismatch
        and whole["ssim"] >= min_ssim
    )
    return {
        "profile": profile_id,
        "browserEngine": actual_engine,
        "state": state,
        "dimensions": list(a_rgb.size),
        "dpr": dpr,
        **whole,
        "components": components,
        "thresholds": {
            "maxMeanDiff": max_mean_diff,
            "maxPixelMismatch": max_pixel_mismatch,
            "minSsim": min_ssim,
        },
        "status": "PASS" if passed else "FAIL",
        "reason": None if passed else "visual_threshold_exceeded",
    }


def evaluate_visual_functional_gate(
    *,
    required_pairs: list[tuple[str, str]],
    screen_results: list[dict[str, Any]],
    e2e_results: dict[str, str],
    i18n_status: str,
) -> dict[str, Any]:
    """Evaluate functional + visual fidelity gate (separate from aggregated CI security/a11y/perf gate)."""
    by_key = {(r["profile"], r["state"]): r for r in screen_results}
    missing_pairs = [f"{p}:{s}" for p, s in required_pairs if (p, s) not in by_key]
    failed_screens = [f"{r['profile']}:{r['state']}" for r in screen_results if r.get("status") != "PASS"]
    failed_e2e = [k for k, v in e2e_results.items() if v != "PASS"]

    checks = {
        "requiredPairsComplete": "PASS" if (required_pairs and not missing_pairs) else "FAIL",
        "visualFidelity": "PASS" if (required_pairs and not failed_screens and not missing_pairs) else "FAIL",
        "functionalE2E": "PASS" if (e2e_results and not failed_e2e) else "FAIL",
        "i18n": i18n_status,
    }
    blocking = [k for k, v in checks.items() if v != "PASS"]
    return {
        "schema": "deepcloner-visual-functional-gate/v1",
        "overallStatus": "PASS" if not blocking else "FAIL",
        "checks": checks,
        "blockingChecks": blocking,
        "missingPairs": missing_pairs,
        "failedScreens": failed_screens,
        "failedE2E": failed_e2e,
        "totalScreens": len(screen_results),
        "passedScreens": len(screen_results) - len(failed_screens),
    }


def aggregate_final_gate(
    *,
    visual_functional_gate_path: Path | None,
    completeness_path: Path | None,
    asset_manifest_path: Path | None,
    axe_report_path: Path | None,
    lighthouse_manifest_path: Path | None,
    security_gate_path: Path | None,
    required_a11y_keys: list[str] | None = None,
    required_lhci_urls: list[str] | None = None,
    required_devices: list[str] | None = None,
    expected_commit: str | None = None,
    require_provenance: bool = False,
    min_lhci_score: float = 0.9,
    min_lhci_perf_score: float = 0.9,
) -> dict[str, Any]:
    """Aggregate actual result files into final benchmark Quality Gate. Missing/empty/stale files FAIL/BLOCK."""
    provenance_errors: list[str] = []

    def _check_provenance(data: Any, label: str) -> bool:
        if not expected_commit:
            return True
        if isinstance(data, list):
            if not data:
                if require_provenance:
                    provenance_errors.append(f"{label}:empty_report")
                    return False
                return True
            return all(_check_provenance(item, label) for item in data)
        if isinstance(data, dict):
            commit = data.get("commit") or (data.get("provenance") or {}).get("commit")
            if commit is None:
                if require_provenance:
                    provenance_errors.append(f"{label}:missing_commit")
                    return False
                return True
            if commit != expected_commit:
                provenance_errors.append(f"{label}:commit_mismatch({commit}!={expected_commit})")
                return False
            return True
        if require_provenance:
            provenance_errors.append(f"{label}:invalid_provenance_type")
            return False
        return True

    def _read_status(path: Path | None, key: str = "overallStatus", pass_val: str = "PASS", label: str = "") -> str:
        gate_label = label or key
        if path is None or not path.is_file():
            return "BLOCKED"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return "FAIL"
        if not _check_provenance(data, gate_label):
            return "FAIL"

        if key == "axe":
            if not isinstance(data, dict) or not data:
                return "FAIL"
            if required_a11y_keys:
                if any(k not in data for k in required_a11y_keys):
                    return "FAIL"
            entries = {k: v for k, v in data.items() if k not in ("commit", "provenance")}
            if not entries:
                return "FAIL"
            for entry in entries.values():
                if isinstance(entry, int):
                    if entry != 0:
                        return "FAIL"
                elif isinstance(entry, dict) and "violations" in entry:
                    if int(entry["violations"]) != 0:
                        return "FAIL"
                else:
                    return "FAIL"
            return "PASS"

        if key == "lhci":
            runs = data.get("runs") if isinstance(data, dict) and isinstance(data.get("runs"), list) else data
            if not isinstance(runs, list) or not runs:
                return "FAIL"
            urls_seen: list[str] = []
            for run in runs:
                if not isinstance(run, dict):
                    return "FAIL"
                summary = run.get("summary")
                if not isinstance(summary, dict):
                    return "FAIL"
                a11y = summary.get("accessibility")
                bp = summary.get("best-practices")
                perf = summary.get("performance")
                if (
                    not isinstance(a11y, (int, float))
                    or not isinstance(bp, (int, float))
                    or not isinstance(perf, (int, float))
                ):
                    return "FAIL"
                if a11y < min_lhci_score or bp < min_lhci_score or perf < min_lhci_perf_score:
                    return "FAIL"
                if isinstance(run.get("url"), str):
                    urls_seen.append(run["url"])
            if required_lhci_urls:
                for req in required_lhci_urls:
                    if not any(req in u for u in urls_seen):
                        return "FAIL"
            return "PASS"

        if not isinstance(data, dict):
            return "FAIL"
        if key == "overallStatus" and required_devices and path == visual_functional_gate_path:
            # Verify expected devices appear in visual-functional gate or aren't missing
            failed_or_missing = set(data.get("missingPairs") or [])
            if failed_or_missing:
                return "FAIL"
            total = int(data.get("totalScreens") or 0)
            if total < len(required_devices):
                return "FAIL"
        val = data.get(key) or data.get("status")
        return "PASS" if val == pass_val else "FAIL"

    vf_status = _read_status(visual_functional_gate_path, "overallStatus", "PASS", label="visualAndFunctional")
    comp_status = _read_status(completeness_path, "status", "PASS", label="evidenceCompleteness")
    if comp_status == "PASS" and required_devices and completeness_path and completeness_path.is_file():
        comp_data = json.loads(completeness_path.read_text(encoding="utf-8"))
        records = [r for r in (comp_data.get("records") or []) if isinstance(r, dict)]
        seen_devices = {r.get("device") or r.get("profile") for r in records}
        if seen_devices and not set(required_devices).issubset(seen_devices):
            comp_status = "FAIL"
        else:
            for rec in records:
                dev = rec.get("device") or rec.get("profile")
                eng = rec.get("browserEngine")
                if dev in device_profiles.BUILTIN_PROFILES and eng:
                    expected_eng = device_profiles.get_profile(dev)["browserEngine"]
                    if eng != expected_eng:
                        comp_status = "FAIL"
                        break
    asset_status = _read_status(asset_manifest_path, "status", "PASS", label="assetAuthorization")
    a11y_status = _read_status(axe_report_path, "axe", label="accessibility")
    perf_status = _read_status(lighthouse_manifest_path, "lhci", label="performance")
    sec_status = _read_status(security_gate_path, "overallStatus", "PASS", label="security")

    checks = {
        "visualAndFunctional": vf_status,
        "evidenceCompleteness": comp_status,
        "assetAuthorization": asset_status,
        "accessibility": a11y_status,
        "performance": perf_status,
        "security": sec_status,
    }
    blocking = [k for k, v in checks.items() if v != "PASS"]
    overall = "PASS" if not blocking else ("BLOCKED" if any(checks[k] == "BLOCKED" for k in blocking) else "FAIL")
    return {
        "schema": "deepcloner-benchmark-quality-gate/v2",
        "overallStatus": overall,
        "checks": checks,
        "blockingChecks": blocking,
        "provenanceErrors": provenance_errors,
    }


def write_component_diff_report(results: list[dict[str, Any]], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"schema": "deepcloner-component-diff/v1", "screens": results}, indent=2), encoding="utf-8")


ROOT_CAUSE_CATEGORIES = (
    "Wrong layout",
    "Wrong dimensions",
    "Wrong spacing",
    "Wrong font",
    "Wrong color",
    "Wrong asset",
    "Wrong crop",
    "Missing component",
    "Incorrect responsive behavior",
    "Incorrect state",
)


def classify_visual_root_causes(
    screen_result: dict[str, Any],
    *,
    orig_record: dict[str, Any] | None = None,
    recon_record: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Classify visual mismatches into the 10 canonical root-cause categories."""
    if screen_result.get("status") == "PASS":
        return []

    causes: list[dict[str, Any]] = []
    seen_cats: set[str] = set()
    profile = str(screen_result.get("profile") or "")
    state = str(screen_result.get("state") or "default")
    reason = str(screen_result.get("reason") or "")
    mean_diff = float(screen_result.get("meanNormalizedDiff") or 0.0)
    base_sev = "CRITICAL" if (mean_diff >= 0.25 or reason in ("dimension_mismatch", "missing_reconstructed_screenshot", "missing_original_screenshot")) else ("HIGH" if mean_diff >= 0.10 else "MEDIUM")

    def _add(cat: str, detail: str, selector: str = "viewport", sev: str | None = None) -> None:
        if cat in seen_cats:
            return
        seen_cats.add(cat)
        causes.append({
            "category": cat,
            "severity": sev or base_sev,
            "selector": selector,
            "profile": profile,
            "state": state,
            "detail": detail,
        })

    if reason == "dimension_mismatch":
        _add("Wrong dimensions", str(screen_result.get("detail") or "Screenshot dimensions differ"), sev="CRITICAL")

    orig_cs = (orig_record or {}).get("computedStyles") or {}
    recon_cs = (recon_record or {}).get("computedStyles") or {}
    for slot in ("body", "header", "main", "footer"):
        os_slot = orig_cs.get(slot)
        rs_slot = recon_cs.get(slot)
        if os_slot and not rs_slot:
            _add("Missing component", f"Landmark `{slot}` present in original evidence is absent in reconstructed capture", selector=slot, sev="CRITICAL")
            continue
        if not isinstance(os_slot, dict) or not isinstance(rs_slot, dict):
            continue
        if any(os_slot.get(p) != rs_slot.get(p) for p in ("display", "position", "flexDirection", "justifyContent", "alignItems", "gridTemplateColumns")):
            _add("Wrong layout", f"Layout property mismatch on `{slot}`", selector=slot)
        if any(os_slot.get(p) != rs_slot.get(p) for p in ("height", "minHeight")) or (os_slot.get("box") or {}).get("height") != (rs_slot.get("box") or {}).get("height") or (os_slot.get("box") or {}).get("width") != (rs_slot.get("box") or {}).get("width"):
            _add("Wrong dimensions", f"Height/width geometry delta on `{slot}`", selector=slot)
        if any(os_slot.get(p) != rs_slot.get(p) for p in ("padding", "margin", "gap")):
            _add("Wrong spacing", f"Padding/margin/gap mismatch on `{slot}`", selector=slot, sev="MEDIUM")
        if any(os_slot.get(p) != rs_slot.get(p) for p in ("fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing")):
            _add("Wrong font", f"Typography mismatch on `{slot}`", selector=slot, sev="MEDIUM")
        if any(os_slot.get(p) != rs_slot.get(p) for p in ("backgroundColor", "color", "border")):
            _add("Wrong color", f"Color/border mismatch on `{slot}`", selector=slot, sev="MEDIUM")

    orig_imgs = (orig_record or {}).get("images") or []
    recon_imgs = (recon_record or {}).get("images") or []
    if len(orig_imgs) != len(recon_imgs):
        _add("Wrong asset", f"Image count mismatch ({len(orig_imgs)} vs {len(recon_imgs)})", selector="img", sev="HIGH")
    for idx, oimg in enumerate(orig_imgs):
        if idx >= len(recon_imgs):
            break
        rimg = recon_imgs[idx]
        if (oimg.get("src") or "") != (rimg.get("src") or "") and oimg.get("naturalWidth") != rimg.get("naturalWidth"):
            _add("Wrong asset", f"Image source/size mismatch at img[{idx}]", selector=f"img[{idx}]")
        if (oimg.get("objectFit") and rimg.get("objectFit") and oimg.get("objectFit") != rimg.get("objectFit")) or (
            oimg.get("naturalWidth") == rimg.get("naturalWidth") and (oimg.get("box") or {}) != (rimg.get("box") or {})
        ):
            _add("Wrong crop", f"Image box or object-fit crop mismatch at img[{idx}]", selector=f"img[{idx}]")

    if any(k in profile.lower() for k in ("iphone", "android", "ipad", "mobile", "tablet")):
        _add("Incorrect responsive behavior", f"Visual divergence under non-desktop profile `{profile}`", selector="viewport")
    if state and state != "default":
        _add("Incorrect state", f"Visual divergence in interaction state `{state}`", selector=f"state:{state}")

    if not causes:
        _add("Wrong layout", f"Visual diff exceeded thresholds without granular DOM clue (meanDiff={mean_diff})", selector="viewport")

    return causes


def write_visual_reconstruction_reports(
    results: list[dict[str, Any]],
    out_dir: Path,
    *,
    orig_records: list[dict[str, Any]] | None = None,
    recon_records: list[dict[str, Any]] | None = None,
) -> None:
    """Write visual-regression.json, visual-diff-report.md, and visual-root-cause.md."""
    out_dir.mkdir(parents=True, exist_ok=True)
    orig_map = {(r.get("device") or r.get("profile"), r.get("interactionState") or r.get("state")): r for r in (orig_records or [])}
    recon_map = {(r.get("device") or r.get("profile"), r.get("interactionState") or r.get("state")): r for r in (recon_records or [])}

    enriched_causes: list[dict[str, Any]] = []
    for scr in results:
        key = (scr.get("profile"), scr.get("state"))
        scr_causes = classify_visual_root_causes(scr, orig_record=orig_map.get(key), recon_record=recon_map.get(key))
        enriched_causes.extend(scr_causes)

    reg_doc = {
        "schema": "deepcloner-visual-regression/v1",
        "totalScreens": len(results),
        "passedScreens": sum(1 for r in results if r.get("status") == "PASS"),
        "failedScreens": sum(1 for r in results if r.get("status") != "PASS"),
        "screens": results,
        "rootCauses": enriched_causes,
    }
    (out_dir / "visual-regression.json").write_text(json.dumps(reg_doc, indent=2) + "\n", encoding="utf-8")

    diff_lines = [
        "# Visual Reconstruction Diff Report",
        "",
        f"- **Total Screens**: {reg_doc['totalScreens']}",
        f"- **Passed**: {reg_doc['passedScreens']} | **Failed**: {reg_doc['failedScreens']}",
        "",
        "| Profile | Engine | State | Mean Diff | Pixel Mismatch | SSIM | dHash Sim | Status |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for r in results:
        diff_lines.append(
            f"| `{r.get('profile')}` | `{r.get('browserEngine')}` | `{r.get('state')}` | {r.get('meanNormalizedDiff', '-')} | {r.get('pixelMismatchRatio', '-')} | {r.get('ssim', '-')} | {r.get('perceptualSimilarity', '-')} | `{r.get('status')}` |"
        )
    (out_dir / "visual-diff-report.md").write_text("\n".join(diff_lines) + "\n", encoding="utf-8")

    rc_lines = [
        "# Visual Root-Cause Analysis",
        "",
        f"- **Total Diagnosed Issues**: {len(enriched_causes)}",
        "",
    ]
    if not enriched_causes:
        rc_lines.append("All inspected screens passed visual thresholds; zero root-cause failures.")
    else:
        rc_lines.extend(["| Severity | Category | Profile | State | Selector | Detail |", "|---|---|---|---|---|---|"])
        for c in enriched_causes:
            rc_lines.append(
                f"| `{c['severity']}` | **{c['category']}** | `{c['profile']}` | `{c['state']}` | `{c['selector']}` | {c['detail']} |"
            )
    (out_dir / "visual-root-cause.md").write_text("\n".join(rc_lines) + "\n", encoding="utf-8")
