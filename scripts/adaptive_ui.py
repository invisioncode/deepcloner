#!/usr/bin/env python3
"""DeepCloner v1.6.0 Adaptive UI Detection & Device Variant Evidence.

Evaluates independent per-device snapshots (never assuming desktop resizing
reproduces mobile), classifies layout/serving strategy, and emits the 7
canonical multi-device JSON artifacts with full evidence traceability.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

try:
    from scripts.device_profiles import (
        BUILTIN_PROFILES,
        build_profile_manifest,
        validate_capture_source,
        validate_locale,
        validate_theme,
    )
except ImportError:
    from device_profiles import (  # type: ignore[no-redef]
        BUILTIN_PROFILES,
        build_profile_manifest,
        validate_capture_source,
        validate_locale,
        validate_theme,
    )

STRATEGIES = {
    'RESPONSIVE_WEB_DESIGN',
    'ADAPTIVE_DESIGN',
    'DYNAMIC_SERVING',
    'MOBILE_URLS',
    'DEVICE_SPECIFIC_SPA',
    'HYBRID',
    'UNKNOWN',
}

MOBILE_HOST_PREFIXES = ('m.', 'mobile.', 'touch.')
MOBILE_PATH_PREFIXES = ('/m/', '/mobile/')


def _infer_device_class(device: str, explicit: str | None = None) -> str:
    if explicit:
        return explicit
    if device in BUILTIN_PROFILES:
        return BUILTIN_PROFILES[device]['deviceClass']
    low = device.lower()
    if any(k in low for k in ('iphone', 'android-phone', 'mobile', 'phone')):
        return 'mobile'
    if any(k in low for k in ('ipad', 'tablet')):
        return 'tablet'
    return 'desktop'


def normalize_snapshot(raw: dict[str, Any], index: int = 0) -> dict[str, Any]:
    """Validate and normalize a per-device snapshot with full context links."""
    if not isinstance(raw, dict):
        raise ValueError(f'Snapshot {index} must be a JSON object')

    device = str(raw.get('device') or raw.get('profileId') or '').strip()
    if not device:
        raise ValueError(f'Snapshot {index} missing device/profileId')

    browser = str(
        raw.get('browser')
        or raw.get('browserEngine')
        or BUILTIN_PROFILES.get(device, {}).get('browserEngine', '')
    ).strip()
    if not browser:
        raise ValueError(f'Snapshot {index} ({device}) missing browser')

    locale = validate_locale(str(raw.get('locale') or 'en'))
    theme = validate_theme(str(raw.get('theme') or 'light'))
    route = str(raw.get('route') or '/').strip() or '/'
    interaction_state = str(raw.get('interactionState') or 'default').strip() or 'default'
    capture_source = validate_capture_source(str(raw.get('captureSource') or 'emulated'))
    device_class = _infer_device_class(device, raw.get('deviceClass'))

    viewport = raw.get('viewport') or BUILTIN_PROFILES.get(device, {}).get('viewport') or {'width': 0, 'height': 0}
    vp_w = int(viewport.get('width', 0))
    vp_h = int(viewport.get('height', 0))

    url = str(raw.get('url') or '').strip()
    parsed = urlparse(url) if url else None
    host = str(raw.get('host') or (parsed.netloc if parsed else '')).lower()
    path = str(parsed.path if parsed and parsed.path else route)

    nav_items = [str(x) for x in (raw.get('navigationItems') or [])]
    components = [str(x) for x in (raw.get('componentHierarchy') or [])]
    features = [str(x) for x in (raw.get('availableFeatures') or [])]
    breakpoints = sorted({int(b) for b in (raw.get('cssBreakpoints') or []) if isinstance(b, (int, float))})

    return {
        'evidenceId': str(raw.get('evidenceId') or f'ev-{index + 1:04d}'),
        'device': device,
        'deviceClass': device_class,
        'browser': browser,
        'locale': locale,
        'theme': theme,
        'route': route,
        'interactionState': interaction_state,
        'captureSource': capture_source,
        'viewport': {'width': vp_w, 'height': vp_h},
        'orientation': str(raw.get('orientation') or BUILTIN_PROFILES.get(device, {}).get('orientation') or ('portrait' if vp_h > vp_w else 'landscape')),
        'url': url,
        'host': host,
        'path': path,
        'domCount': int(raw.get('domCount', 0)),
        'landmarkCount': int(raw.get('landmarkCount', 0)),
        'navigationItems': nav_items,
        'componentHierarchy': components,
        'availableFeatures': features,
        'cssBreakpoints': breakpoints,
        'varyUserAgent': bool(raw.get('varyUserAgent', False)),
        'serverHtmlDiffers': bool(raw.get('serverHtmlDiffers', False)),
        'clientDeviceSwitch': bool(raw.get('clientDeviceSwitch', False)),
        'horizontalOverflow': bool(raw.get('horizontalOverflow', False)),
        'touchTargets': list(raw.get('touchTargets') or raw.get('interactiveTouchTargets') or []),
        'stickyElements': list(raw.get('stickyElements') or []),
        'sidebarBehavior': str(raw.get('sidebarBehavior') or ''),
        'layoutIssues': list(raw.get('layoutIssues') or []),
    }


def _context_link(snap: dict[str, Any]) -> dict[str, Any]:
    return {
        'evidenceId': snap['evidenceId'],
        'device': snap['device'],
        'browser': snap['browser'],
        'locale': snap['locale'],
        'theme': snap['theme'],
        'route': snap['route'],
        'interactionState': snap['interactionState'],
        'captureSource': snap['captureSource'],
    }


def _has_mobile_url_pattern(snapshots: list[dict[str, Any]]) -> bool:
    mobile_snaps = [s for s in snapshots if s['deviceClass'] in {'mobile', 'tablet'}]
    desktop_snaps = [s for s in snapshots if s['deviceClass'] == 'desktop']
    if not mobile_snaps or not desktop_snaps:
        return False

    desktop_hosts = {s['host'] for s in desktop_snaps if s['host']}
    mobile_hosts = {s['host'] for s in mobile_snaps if s['host']}
    if desktop_hosts and mobile_hosts and desktop_hosts != mobile_hosts:
        if any(h.startswith(MOBILE_HOST_PREFIXES) for h in mobile_hosts):
            return True

    desktop_paths = {s['path'] for s in desktop_snaps}
    mobile_paths = {s['path'] for s in mobile_snaps}
    if desktop_paths != mobile_paths:
        if any(p.startswith(MOBILE_PATH_PREFIXES) or p in {'/m', '/mobile'} for p in mobile_paths):
            return True
    return False


def _structural_difference(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> bool:
    """Return True if two device-class groups have meaningfully different trees/features."""
    comp_a = {tuple(s['componentHierarchy']) for s in a if s['componentHierarchy']}
    comp_b = {tuple(s['componentHierarchy']) for s in b if s['componentHierarchy']}
    nav_a = {tuple(s['navigationItems']) for s in a if s['navigationItems']}
    nav_b = {tuple(s['navigationItems']) for s in b if s['navigationItems']}
    feat_a = {tuple(sorted(s['availableFeatures'])) for s in a if s['availableFeatures']}
    feat_b = {tuple(sorted(s['availableFeatures'])) for s in b if s['availableFeatures']}

    if comp_a and comp_b and comp_a.isdisjoint(comp_b):
        return True
    if nav_a and nav_b and nav_a.isdisjoint(nav_b):
        return True
    if feat_a and feat_b and feat_a.isdisjoint(feat_b):
        return True
    return False


def detect_layout_strategy(snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    """Classify UI adaptation strategy from independent per-device snapshots."""
    device_classes = sorted({s['deviceClass'] for s in snapshots})
    if len(snapshots) < 2 or len(device_classes) < 2:
        return {
            'primaryStrategy': 'UNKNOWN',
            'detectedSignals': [],
            'confidence': 'insufficient_evidence',
            'reason': 'Requires independent snapshots from at least two distinct device classes (e.g., desktop and mobile).',
            'resizeDesktopIsNotMobile': True,
            'evidenceLinks': [_context_link(s) for s in snapshots],
        }

    has_structural_data = any(
        s['domCount'] > 0 or s['componentHierarchy'] or s['navigationItems'] or s['availableFeatures']
        for s in snapshots
    )
    if not has_structural_data:
        return {
            'primaryStrategy': 'UNKNOWN',
            'detectedSignals': [],
            'confidence': 'insufficient_evidence',
            'reason': 'Snapshots lack DOM/component/navigation/feature observations.',
            'resizeDesktopIsNotMobile': True,
            'evidenceLinks': [_context_link(s) for s in snapshots],
        }

    signals: list[str] = []
    desktop_snaps = [s for s in snapshots if s['deviceClass'] == 'desktop']
    non_desktop_snaps = [s for s in snapshots if s['deviceClass'] != 'desktop']

    if _has_mobile_url_pattern(snapshots):
        signals.append('MOBILE_URLS')

    if any(s['varyUserAgent'] or s['serverHtmlDiffers'] for s in snapshots):
        signals.append('DYNAMIC_SERVING')

    if any(s['clientDeviceSwitch'] for s in snapshots):
        signals.append('DEVICE_SPECIFIC_SPA')

    struct_diff = bool(desktop_snaps and non_desktop_snaps and _structural_difference(desktop_snaps, non_desktop_snaps))
    has_breakpoints = any(bool(s['cssBreakpoints']) for s in snapshots)

    # Adaptive design: distinct component/nav/feature hierarchy per device tier
    # at the same URL without server UA branching or SPA device switch.
    if struct_diff and 'MOBILE_URLS' not in signals and 'DYNAMIC_SERVING' not in signals and 'DEVICE_SPECIFIC_SPA' not in signals:
        signals.append('ADAPTIVE_DESIGN')
    elif struct_diff and has_breakpoints and 'MOBILE_URLS' not in signals and 'DYNAMIC_SERVING' not in signals:
        signals.append('ADAPTIVE_DESIGN')

    # Responsive web design: CSS breakpoints present with shared/fluid structure,
    # or combined with another strategy in a hybrid setup.
    if has_breakpoints and (not struct_diff or len(signals) >= 1):
        signals.append('RESPONSIVE_WEB_DESIGN')
    elif not signals and not struct_diff and desktop_snaps and non_desktop_snaps:
        # Same URL, same components/features, different viewport dimensions
        signals.append('RESPONSIVE_WEB_DESIGN')

    # Deduplicate preserving order
    ordered_signals = list(dict.fromkeys(signals))

    if not ordered_signals:
        primary = 'UNKNOWN'
        confidence = 'low'
        reason = 'Observed snapshots did not match a definitive layout or serving pattern.'
    elif len(ordered_signals) > 1:
        primary = 'HYBRID'
        confidence = 'observed'
        reason = f'Multiple adaptation signals observed: {", ".join(ordered_signals)}.'
    else:
        primary = ordered_signals[0]
        confidence = 'observed'
        reason = f'Independent per-device evidence aligns with {primary}.'

    assert primary in STRATEGIES
    return {
        'primaryStrategy': primary,
        'detectedSignals': ordered_signals,
        'confidence': confidence,
        'reason': reason,
        'resizeDesktopIsNotMobile': True,
        'deviceClassesObserved': device_classes,
        'evidenceLinks': [_context_link(s) for s in snapshots],
    }


def build_device_feature_matrix(snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    all_features = sorted({f for s in snapshots for f in s['availableFeatures']})
    rows = []
    for s in snapshots:
        feature_map = {feat: (feat in s['availableFeatures']) for feat in all_features}
        rows.append({
            **_context_link(s),
            'deviceClass': s['deviceClass'],
            'viewport': s['viewport'],
            'domCount': s['domCount'],
            'landmarkCount': s['landmarkCount'],
            'navigationItems': s['navigationItems'],
            'componentHierarchy': s['componentHierarchy'],
            'features': feature_map,
        })
    return {
        'schema': 'deepcloner-device-feature-matrix/v1',
        'generatedAt': datetime.now(timezone.utc).isoformat(),
        'featuresCatalog': all_features,
        'matrix': rows,
    }


def build_route_variants(snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    by_route: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in snapshots:
        by_route[s['route']].append(s)

    variants = []
    for route, group in sorted(by_route.items()):
        urls = sorted({g['url'] for g in group if g['url']})
        variants.append({
            'route': route,
            'observedUrls': urls,
            'hasUrlDivergence': len(urls) > 1,
            'deviceCount': len({g['device'] for g in group}),
            'observations': [
                {
                    **_context_link(g),
                    'deviceClass': g['deviceClass'],
                    'url': g['url'],
                    'path': g['path'],
                    'domCount': g['domCount'],
                    'landmarkCount': g['landmarkCount'],
                }
                for g in group
            ],
        })
    return {
        'schema': 'deepcloner-route-variants/v1',
        'generatedAt': datetime.now(timezone.utc).isoformat(),
        'routeCount': len(variants),
        'variants': variants,
    }


def build_responsive_breakpoints(snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    all_bps = sorted({bp for s in snapshots for bp in s['cssBreakpoints']})
    return {
        'schema': 'deepcloner-responsive-breakpoints/v1',
        'generatedAt': datetime.now(timezone.utc).isoformat(),
        'observedBreakpointsPx': all_bps,
        'observations': [
            {
                **_context_link(s),
                'viewport': s['viewport'],
                'cssBreakpoints': s['cssBreakpoints'],
            }
            for s in snapshots
        ],
    }


def build_interaction_states(snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    states = sorted({s['interactionState'] for s in snapshots})
    return {
        'schema': 'deepcloner-interaction-states/v1',
        'generatedAt': datetime.now(timezone.utc).isoformat(),
        'statesObserved': states,
        'records': [
            {
                **_context_link(s),
                'viewport': s['viewport'],
                'navigationItems': s['navigationItems'],
                'availableFeatures': s['availableFeatures'],
            }
            for s in snapshots
        ],
    }


def build_cross_device_quality(snapshots: list[dict[str, Any]], strategy: dict[str, Any]) -> dict[str, Any]:
    emulated_count = sum(1 for s in snapshots if s['captureSource'] == 'emulated')
    physical_count = sum(1 for s in snapshots if s['captureSource'] == 'physical')
    issues = []
    for s in snapshots:
        for issue in s['layoutIssues']:
            issues.append({
                **_context_link(s),
                'issue': issue,
            })

    return {
        'schema': 'deepcloner-cross-device-quality/v1',
        'generatedAt': datetime.now(timezone.utc).isoformat(),
        'primaryStrategy': strategy['primaryStrategy'],
        'emulatedSnapshotCount': emulated_count,
        'physicalSnapshotCount': physical_count,
        'issueCount': len(issues),
        'issues': issues,
        'records': [
            {
                **_context_link(s),
                'deviceClass': s['deviceClass'],
                'viewport': s['viewport'],
                'layoutIssueCount': len(s['layoutIssues']),
            }
            for s in snapshots
        ],
    }


def generate_multi_device_artifacts(
    raw_snapshots: list[dict[str, Any]],
    out_dir: Path,
    *,
    physical_records: list[dict[str, Any]] | None = None,
) -> dict[str, Path]:
    """Analyze snapshots and write all 7 required JSON artifacts to ``out_dir``."""
    snapshots = [normalize_snapshot(s, idx) for idx, s in enumerate(raw_snapshots)]
    out_dir.mkdir(parents=True, exist_ok=True)

    # Collect unique profile IDs observed in snapshots (or default profiles if empty)
    observed_builtin_ids = [
        s['device'] for s in snapshots if s['device'] in BUILTIN_PROFILES
    ]
    profile_ids = list(dict.fromkeys(observed_builtin_ids)) or None

    # Physical records can come from explicit arg or physical snapshots
    inferred_physical = [
        {
            'profileId': s['device'],
            'deviceClass': s['deviceClass'],
            'browserEngine': s['browser'],
            'viewport': s['viewport'],
            'locale': s['locale'],
            'theme': s['theme'],
            'captureSource': 'physical',
            'evidenceId': s['evidenceId'],
        }
        for s in snapshots
        if s['captureSource'] == 'physical'
    ]
    merged_physical = list(physical_records or []) + inferred_physical

    profiles_manifest = build_profile_manifest(
        profile_ids,
        locale=snapshots[0]['locale'] if snapshots else 'en',
        theme=snapshots[0]['theme'] if snapshots else 'light',
        physical_records=merged_physical,
    )
    strategy = detect_layout_strategy(snapshots)
    layout_strategy_doc = {
        'schema': 'deepcloner-layout-strategy/v1',
        'generatedAt': datetime.now(timezone.utc).isoformat(),
        **strategy,
    }

    artifacts: dict[str, dict[str, Any]] = {
        'device-profiles.json': profiles_manifest,
        'device-feature-matrix.json': build_device_feature_matrix(snapshots),
        'route-variants.json': build_route_variants(snapshots),
        'layout-strategy.json': layout_strategy_doc,
        'responsive-breakpoints.json': build_responsive_breakpoints(snapshots),
        'interaction-states.json': build_interaction_states(snapshots),
        'cross-device-quality.json': build_cross_device_quality(snapshots, strategy),
    }

    written: dict[str, Path] = {}
    for filename, payload in artifacts.items():
        path = out_dir / filename
        path.write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')
        written[filename] = path
    return written


def write_responsive_artifacts(raw_snapshots: list[dict[str, Any]], out_dir: Path) -> dict[str, Path]:
    """Generate Phase 8 responsive outputs (`device-matrix.json`, `responsive-spec.md`, `responsive-report.md`)."""
    snapshots = [normalize_snapshot(s, idx) for idx, s in enumerate(raw_snapshots)]
    strategy = detect_layout_strategy(snapshots)
    deep = build_responsive_intelligence(snapshots, strategy)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        'device-matrix.json': out_dir / 'device-matrix.json',
        'responsive-spec.md': out_dir / 'responsive-spec.md',
        'responsive-report.md': out_dir / 'responsive-report.md',
    }
    paths['device-matrix.json'].write_text(json.dumps(deep['deviceMatrix'], indent=2) + '\n', encoding='utf-8')
    paths['responsive-spec.md'].write_text(deep['responsiveSpecMd'], encoding='utf-8')
    paths['responsive-report.md'].write_text(deep['responsiveReportMd'], encoding='utf-8')
    return paths


def build_responsive_intelligence(snapshots: list[dict[str, Any]], strategy: dict[str, Any]) -> dict[str, Any]:
    """Audit overflow, touch targets, sticky elements, orientation & device matrix (Phase 8)."""
    matrix_rows: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    for s in snapshots:
        small_targets = [
            t for t in (s.get('touchTargets') or [])
            if isinstance(t, dict) and t.get('visible', True) and (int(t.get('width', 99)) < 24 or int(t.get('height', 99)) < 24)
        ]
        if s.get('horizontalOverflow'):
            findings.append({
                'evidenceId': s['evidenceId'],
                'device': s['device'],
                'severity': 'HIGH',
                'category': 'horizontal_overflow',
                'detail': f"scrollWidth exceeds viewport width {s['viewport']['width']}px",
            })
        if s['deviceClass'] in ('mobile', 'tablet') and small_targets:
            findings.append({
                'evidenceId': s['evidenceId'],
                'device': s['device'],
                'severity': 'MEDIUM',
                'category': 'touch_target_too_small',
                'detail': f"{len(small_targets)} interactive touch target(s) below 24x24px minimum",
            })
        for issue in s.get('layoutIssues') or []:
            findings.append({
                'evidenceId': s['evidenceId'],
                'device': s['device'],
                'severity': 'MEDIUM',
                'category': 'reported_layout_issue',
                'detail': str(issue),
            })

        matrix_rows.append({
            'evidenceId': s['evidenceId'],
            'device': s['device'],
            'deviceClass': s['deviceClass'],
            'browserEngine': s['browser'],
            'viewport': s['viewport'],
            'orientation': s.get('orientation', 'unknown'),
            'captureSource': s['captureSource'],
            'horizontalOverflow': bool(s.get('horizontalOverflow', False)),
            'smallTouchTargetCount': len(small_targets),
            'stickyElementCount': len(s.get('stickyElements') or []),
            'sidebarBehavior': s.get('sidebarBehavior') or 'not_specified',
            'navigationItemCount': len(s.get('navigationItems') or []),
            'featureCount': len(s.get('availableFeatures') or []),
        })

    device_matrix = {
        'schema': 'deepcloner-device-matrix/v1',
        'generatedAt': datetime.now(timezone.utc).isoformat(),
        'primaryStrategy': strategy['primaryStrategy'],
        'resizeDesktopIsNotMobile': True,
        'devices': matrix_rows,
        'findings': findings,
    }

    spec_lines = [
        '# Responsive & Adaptive Specification',
        "",
        f"- **Detected Layout Strategy**: `{strategy['primaryStrategy']}` (`{strategy['confidence']}`)",
        f"- **Reason**: {strategy['reason']}",
        '- **Non-Assumption Guarantee**: Mobile/tablet specs are derived solely from independent mobile/tablet snapshots.',
        "",
        '| Device | Class | Browser | Viewport | Orientation | Sticky Count | Nav Items | Source |',
        '|---|---|---|---|---|---:|---:|---|',
    ]
    for row in matrix_rows:
        vp = row['viewport']
        spec_lines.append(
            f"| `{row['device']}` | `{row['deviceClass']}` | `{row['browserEngine']}` | `{vp['width']}x{vp['height']}` | `{row['orientation']}` | {row['stickyElementCount']} | {row['navigationItemCount']} | `{row['captureSource']}` |"
        )

    rep_lines = [
        '# Multi-Device Responsive Quality Report',
        "",
        f"- **Total Audited Snapshots**: {len(matrix_rows)}",
        f"- **Total Responsive Findings**: {len(findings)}",
        "",
    ]
    if findings:
        rep_lines.append('## Detected Responsive Findings')
        for f in findings:
            rep_lines.append(f"- [`{f['severity']}`] `{f['device']}` (`{f['category']}`, `{f['evidenceId']}`): {f['detail']}")
    else:
        rep_lines.append('No horizontal overflow, undersized touch target, or layout defects detected in supplied snapshots.')

    return {
        'deviceMatrix': device_matrix,
        'responsiveSpecMd': '\n'.join(spec_lines) + '\n',
        'responsiveReportMd': '\n'.join(rep_lines) + '\n',
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('snapshots', help='JSON file containing per-device snapshot array or {snapshots: [...]}')
    ap.add_argument('--out', required=True, help='Output directory for the 7 JSON artifacts')
    args = ap.parse_args(argv)

    try:
        raw = json.loads(Path(args.snapshots).read_text(encoding='utf-8'))
        if isinstance(raw, dict):
            snaps = raw.get('snapshots') or raw.get('records')
            if snaps is None:
                raise ValueError('Input JSON object must contain "snapshots" or "records"')
        elif isinstance(raw, list):
            snaps = raw
        else:
            raise ValueError('Snapshots input must be a JSON array or object')

        written = generate_multi_device_artifacts(snaps, Path(args.out))
        strategy_doc = json.loads(written['layout-strategy.json'].read_text(encoding='utf-8'))
        print(json.dumps({
            'status': 'OK',
            'primaryStrategy': strategy_doc['primaryStrategy'],
            'artifacts': sorted(written.keys()),
        }))
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({'status': 'ERROR', 'error': str(exc)}), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
