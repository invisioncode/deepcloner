#!/usr/bin/env python3
"""DeepCloner v1.6.0 Device Profile Manager.

Manages independent browser/device profiles across desktop, phone, and tablet
targets, and merges manually reviewed physical-device evidence while clearly
distinguishing emulated vs physical capture sources in all outputs.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LOCALE_RE = re.compile(r'^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{2,8}){0,3}$')
VALID_CAPTURE_SOURCES = {'emulated', 'physical'}
VALID_THEMES = {'light', 'dark'}

BUILTIN_PROFILES: dict[str, dict[str, Any]] = {
    'desktop-chromium': {
        'profileId': 'desktop-chromium',
        'deviceClass': 'desktop',
        'browserEngine': 'chromium',
        'viewport': {'width': 1440, 'height': 900},
        'screen': {'width': 1440, 'height': 900},
        'devicePixelRatio': 1.0,
        'hasTouch': False,
        'maxTouchPoints': 0,
        'orientation': 'landscape',
        'userAgent': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/131.0.0.0 Safari/537.36'
        ),
    },
    'desktop-firefox': {
        'profileId': 'desktop-firefox',
        'deviceClass': 'desktop',
        'browserEngine': 'firefox',
        'viewport': {'width': 1440, 'height': 900},
        'screen': {'width': 1440, 'height': 900},
        'devicePixelRatio': 1.0,
        'hasTouch': False,
        'maxTouchPoints': 0,
        'orientation': 'landscape',
        'userAgent': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) '
            'Gecko/20100101 Firefox/133.0'
        ),
    },
    'desktop-webkit': {
        'profileId': 'desktop-webkit',
        'deviceClass': 'desktop',
        'browserEngine': 'webkit',
        'viewport': {'width': 1440, 'height': 900},
        'screen': {'width': 1440, 'height': 900},
        'devicePixelRatio': 2.0,
        'hasTouch': False,
        'maxTouchPoints': 0,
        'orientation': 'landscape',
        'userAgent': (
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7) '
            'AppleWebKit/605.1.15 (KHTML, like Gecko) '
            'Version/18.0 Safari/605.1.15'
        ),
    },
    'iphone': {
        'profileId': 'iphone',
        'deviceClass': 'mobile',
        'browserEngine': 'webkit',
        'viewport': {'width': 390, 'height': 844},
        'screen': {'width': 390, 'height': 844},
        'devicePixelRatio': 3.0,
        'hasTouch': True,
        'maxTouchPoints': 5,
        'orientation': 'portrait',
        'userAgent': (
            'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) '
            'AppleWebKit/605.1.15 (KHTML, like Gecko) '
            'Version/18.0 Mobile/15E148 Safari/604.1'
        ),
    },
    'android-phone': {
        'profileId': 'android-phone',
        'deviceClass': 'mobile',
        'browserEngine': 'chromium',
        'viewport': {'width': 412, 'height': 915},
        'screen': {'width': 412, 'height': 915},
        'devicePixelRatio': 2.625,
        'hasTouch': True,
        'maxTouchPoints': 5,
        'orientation': 'portrait',
        'userAgent': (
            'Mozilla/5.0 (Linux; Android 14; Pixel 8) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/131.0.0.0 Mobile Safari/537.36'
        ),
    },
    'ipad-portrait': {
        'profileId': 'ipad-portrait',
        'deviceClass': 'tablet',
        'browserEngine': 'webkit',
        'viewport': {'width': 820, 'height': 1180},
        'screen': {'width': 820, 'height': 1180},
        'devicePixelRatio': 2.0,
        'hasTouch': True,
        'maxTouchPoints': 5,
        'orientation': 'portrait',
        'userAgent': (
            'Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) '
            'AppleWebKit/605.1.15 (KHTML, like Gecko) '
            'Version/18.0 Mobile/15E148 Safari/604.1'
        ),
    },
    'ipad-landscape': {
        'profileId': 'ipad-landscape',
        'deviceClass': 'tablet',
        'browserEngine': 'webkit',
        'viewport': {'width': 1180, 'height': 820},
        'screen': {'width': 1180, 'height': 820},
        'devicePixelRatio': 2.0,
        'hasTouch': True,
        'maxTouchPoints': 5,
        'orientation': 'landscape',
        'userAgent': (
            'Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) '
            'AppleWebKit/605.1.15 (KHTML, like Gecko) '
            'Version/18.0 Mobile/15E148 Safari/604.1'
        ),
    },
    'android-tablet': {
        'profileId': 'android-tablet',
        'deviceClass': 'tablet',
        'browserEngine': 'chromium',
        'viewport': {'width': 1280, 'height': 800},
        'screen': {'width': 1280, 'height': 800},
        'devicePixelRatio': 2.0,
        'hasTouch': True,
        'maxTouchPoints': 10,
        'orientation': 'landscape',
        'userAgent': (
            'Mozilla/5.0 (Linux; Android 14; Pixel Tablet) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/131.0.0.0 Safari/537.36'
        ),
    },
}

DEFAULT_PROFILE_ORDER = list(BUILTIN_PROFILES.keys())

EXTENDED_PROFILES: dict[str, dict[str, Any]] = {
    'laptop': {
        'profileId': 'laptop',
        'deviceClass': 'laptop',
        'browserEngine': 'chromium',
        'viewport': {'width': 1280, 'height': 800},
        'screen': {'width': 1280, 'height': 800},
        'devicePixelRatio': 1.0,
        'hasTouch': False,
        'maxTouchPoints': 0,
        'orientation': 'landscape',
        'userAgent': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/131.0.0.0 Safari/537.36'
        ),
    },
}

ALL_PROFILES: dict[str, dict[str, Any]] = {**BUILTIN_PROFILES, **EXTENDED_PROFILES}


def validate_locale(locale: str) -> str:
    """Validate and return a BCP-47-like locale string."""
    if not isinstance(locale, str) or not LOCALE_RE.fullmatch(locale.strip()):
        raise ValueError(f'Invalid locale: {locale!r}')
    return locale.strip()


def validate_theme(theme: str) -> str:
    """Validate theme is 'light' or 'dark'."""
    if theme not in VALID_THEMES:
        raise ValueError(f'Invalid theme {theme!r}; expected one of {sorted(VALID_THEMES)}')
    return theme


def validate_capture_source(capture_source: str) -> str:
    """Validate captureSource is 'emulated' or 'physical'."""
    if capture_source not in VALID_CAPTURE_SOURCES:
        raise ValueError(
            f'Invalid captureSource {capture_source!r}; expected one of {sorted(VALID_CAPTURE_SOURCES)}'
        )
    return capture_source


def get_profile(
    profile_id: str,
    *,
    locale: str = 'en',
    theme: str = 'light',
    capture_source: str = 'emulated',
) -> dict[str, Any]:
    """Return a full copy of a built-in or extended device profile with runtime context."""
    if profile_id not in ALL_PROFILES:
        raise ValueError(
            f'Unknown device profile {profile_id!r}; available: {", ".join(ALL_PROFILES.keys())}'
        )
    profile = copy.deepcopy(ALL_PROFILES[profile_id])
    profile['locale'] = validate_locale(locale)
    profile['theme'] = validate_theme(theme)
    profile['captureSource'] = validate_capture_source(capture_source)
    return profile


def list_profiles(
    profile_ids: list[str] | None = None,
    *,
    locale: str = 'en',
    theme: str = 'light',
    capture_source: str = 'emulated',
) -> list[dict[str, Any]]:
    """Build a list of independent device profiles."""
    ids = profile_ids if profile_ids is not None else DEFAULT_PROFILE_ORDER
    return [
        get_profile(pid, locale=locale, theme=theme, capture_source=capture_source)
        for pid in ids
    ]


def normalize_physical_evidence_record(record: dict[str, Any]) -> dict[str, Any]:
    """Normalize and validate a manually reviewed physical-device evidence record."""
    if not isinstance(record, dict):
        raise ValueError('Physical evidence record must be a JSON object')
    profile_id = record.get('profileId') or record.get('device')
    if not profile_id or not isinstance(profile_id, str):
        raise ValueError('Physical evidence record requires profileId or device')

    base = copy.deepcopy(BUILTIN_PROFILES[profile_id]) if profile_id in BUILTIN_PROFILES else {
        'profileId': profile_id,
        'deviceClass': record.get('deviceClass', 'unknown'),
        'browserEngine': record.get('browserEngine', 'unknown'),
        'viewport': {'width': 0, 'height': 0},
        'screen': {'width': 0, 'height': 0},
        'devicePixelRatio': 1.0,
        'hasTouch': bool(record.get('hasTouch', False)),
        'maxTouchPoints': int(record.get('maxTouchPoints', 0)),
        'orientation': record.get('orientation', 'portrait'),
        'userAgent': str(record.get('userAgent', '')),
    }

    if isinstance(record.get('viewport'), dict):
        vp = record['viewport']
        base['viewport'] = {'width': int(vp['width']), 'height': int(vp['height'])}
    if isinstance(record.get('screen'), dict):
        sc = record['screen']
        base['screen'] = {'width': int(sc['width']), 'height': int(sc['height'])}
    for key in ('deviceClass', 'browserEngine', 'orientation', 'userAgent'):
        if key in record and record[key]:
            base[key] = str(record[key])
    if 'devicePixelRatio' in record:
        base['devicePixelRatio'] = float(record['devicePixelRatio'])
    if 'hasTouch' in record:
        base['hasTouch'] = bool(record['hasTouch'])
    if 'maxTouchPoints' in record:
        base['maxTouchPoints'] = int(record['maxTouchPoints'])

    base['locale'] = validate_locale(record.get('locale', 'en'))
    base['theme'] = validate_theme(record.get('theme', 'light'))
    # Physical evidence must explicitly be marked physical.
    raw_source = record.get('captureSource', 'physical')
    if raw_source != 'physical':
        raise ValueError(f'Physical evidence record must have captureSource="physical", got {raw_source!r}')
    base['captureSource'] = 'physical'
    base['reviewed'] = bool(record.get('reviewed', True))
    if 'deviceModel' in record:
        base['deviceModel'] = str(record['deviceModel'])
    if 'osVersion' in record:
        base['osVersion'] = str(record['osVersion'])
    if 'evidenceId' in record:
        base['evidenceId'] = str(record['evidenceId'])
    return base


def build_profile_manifest(
    profile_ids: list[str] | None = None,
    *,
    locale: str = 'en',
    theme: str = 'light',
    physical_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Create a device-profiles manifest merging emulated profiles and physical evidence.

    Emulated and physical records are never conflated: each entry carries
    ``captureSource`` ('emulated' | 'physical'), and summary counts track both.
    """
    emulated = list_profiles(profile_ids, locale=locale, theme=theme, capture_source='emulated')
    physical = [normalize_physical_evidence_record(r) for r in (physical_records or [])]

    all_records = emulated + physical
    emulated_ids = sorted({p['profileId'] for p in emulated})
    physical_ids = sorted({p['profileId'] for p in physical})

    return {
        'schema': 'deepcloner-device-profiles/v1',
        'generatedAt': datetime.now(timezone.utc).isoformat(),
        'resizeDesktopIsNotMobile': True,
        'summary': {
            'totalProfiles': len(all_records),
            'emulatedCount': len(emulated),
            'physicalCount': len(physical),
            'emulatedProfileIds': emulated_ids,
            'physicalProfileIds': physical_ids,
            'hasPhysicalEvidence': len(physical) > 0,
        },
        'emulatedProfiles': emulated,
        'physicalProfiles': physical,
        'profiles': all_records,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--profiles', default=','.join(DEFAULT_PROFILE_ORDER), help='Comma-separated profile IDs')
    ap.add_argument('--locale', default='en')
    ap.add_argument('--theme', default='light', choices=sorted(VALID_THEMES))
    ap.add_argument('--physical-evidence', help='Optional JSON file with manually reviewed physical-device records')
    ap.add_argument('--out', required=True, help='Output JSON file path')
    args = ap.parse_args(argv)

    try:
        selected = [p.strip() for p in args.profiles.split(',') if p.strip()]
        physical_records: list[dict[str, Any]] = []
        if args.physical_evidence:
            raw = json.loads(Path(args.physical_evidence).read_text(encoding='utf-8'))
            if isinstance(raw, dict):
                physical_records = raw.get('physicalProfiles') or raw.get('records') or [raw]
            elif isinstance(raw, list):
                physical_records = raw
            else:
                raise ValueError('Physical evidence JSON must be an object or array')

        manifest = build_profile_manifest(
            selected,
            locale=args.locale,
            theme=args.theme,
            physical_records=physical_records,
        )
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({
            'status': 'OK',
            'out': str(out_path),
            'emulatedCount': manifest['summary']['emulatedCount'],
            'physicalCount': manifest['summary']['physicalCount'],
        }))
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({'status': 'ERROR', 'error': str(exc)}), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
