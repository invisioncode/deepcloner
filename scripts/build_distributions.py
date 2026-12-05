#!/usr/bin/env python3
"""Build all DeepCloner distribution archives into dist/ using adapters/registry.json."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / 'adapters' / 'registry.json'

SKILL_FILES = ('SKILL.md', 'CHANGELOG.md', 'README.md')
SKILL_FOLDERS = ('references', 'scripts', 'extension', 'docs', 'ci-templates')

EXCLUDED_DIRS = {
    '.git', '.venv', 'venv', 'node_modules', '__pycache__', '.pytest_cache',
    'dist', 'playwright-report', 'test-results', '.deepcloner', 'profiles',
    'captures', 'evidence',
}
EXCLUDED_FILES = {'.DS_Store', 'Thumbs.db', '.env', 'reviewed-capture.json'}
EXCLUDED_SUFFIXES = ('.pyc', '.pyo', '.pem', '.key', '.har')


def load_registry(registry_path: Path = REGISTRY_PATH) -> dict:
    """Load the canonical platform adapter registry."""
    return json.loads(registry_path.read_text(encoding='utf-8'))


def _is_excluded(rel: Path) -> bool:
    parts = rel.parts
    if any(part in EXCLUDED_DIRS for part in parts):
        return True
    name = rel.name
    if name in EXCLUDED_FILES or name.startswith('.env.'):
        if name != '.env.example':
            return True
    if name.endswith(EXCLUDED_SUFFIXES):
        return True
    if name.startswith(('storage-state', 'storage_state')) and name.endswith('.json'):
        return True
    return False


def _write_dir_to_zip(zf: zipfile.ZipFile, src_dir: Path, arc_prefix: PurePosixPath) -> None:
    if not src_dir.is_dir():
        return
    for item in sorted(src_dir.rglob('*')):
        if not item.is_file():
            continue
        rel = item.relative_to(src_dir)
        if _is_excluded(rel):
            continue
        zf.write(item, (arc_prefix / PurePosixPath(*rel.parts)).as_posix())


def _write_skill_payload(zf: zipfile.ZipFile, root: Path, skill_prefix: PurePosixPath) -> None:
    for fname in SKILL_FILES:
        src = root / fname
        if src.is_file():
            zf.write(src, (skill_prefix / fname).as_posix())
    for dname in SKILL_FOLDERS:
        _write_dir_to_zip(zf, root / dname, skill_prefix / dname)
    # Bundle canonical adapter registry, shared cross-agent protocol, and design profile registry inside skill payload
    for fname in ('registry.json', 'shared-protocol.md'):
        src = root / 'adapters' / fname
        if src.is_file():
            zf.write(src, (skill_prefix / 'adapters' / fname).as_posix())
    _write_dir_to_zip(zf, root / 'adapters' / 'design-profiles', skill_prefix / 'adapters' / 'design-profiles')


def _plugin_manifest(platform: str, meta: dict, version: str) -> dict:
    if platform == 'codex':
        return {
            'name': 'deepcloner',
            'version': version,
            'description': 'Evidence-first authorized website inspection, DOM/CSS capture, Blueprint generation, and i18n scaffolding.',
            'author': {
                'name': 'InvisionCode',
                'url': 'https://github.com/invisioncode/deepcloner',
            },
            'homepage': 'https://github.com/invisioncode/deepcloner',
            'repository': 'https://github.com/invisioncode/deepcloner',
            'keywords': ['deepcloner', 'web-cloning', 'playwright', 'blueprint', 'i18n'],
            'skills': './skills/',
            'interface': {
                'displayName': 'DeepCloner',
                'shortDescription': 'Evidence-first website cloning',
                'longDescription': (
                    'DeepCloner is an evidence-first reusable AI Skill for authorized website inspection, '
                    'DOM and CSS telemetry capture, architecture Blueprint extraction, multi-device visual comparison, '
                    'localization scaffolding, and automated visual repair guidance. Intended only for authorized '
                    'surfaces; never bypasses authentication, CAPTCHA, WAF, or access controls and does not guarantee '
                    'universal parity across arbitrary third-party sites.'
                ),
                'developerName': 'InvisionCode',
                'category': 'Developer Tools',
                'capabilities': [
                    'Authorized DOM, CSS, font, and interaction-state capture',
                    'Architecture Blueprint and observed route diagram generation',
                    'Multi-device responsive and adaptive layout verification',
                    'Localization scaffolding and component-level visual repair',
                ],
                'websiteURL': 'https://github.com/invisioncode/deepcloner',
                'composerIcon': './assets/deepcloner.svg',
                'logo': './assets/deepcloner.svg',
            },
        }

    base = {
        'name': 'deepcloner',
        'version': version,
        'description': 'Evidence-first authorized website reconstruction, Blueprint extraction, and i18n scaffolding.',
        'skills': './skills/',
        'classification': meta['classification'],
        'live_discovery': meta.get('live_discovery', 'NOT_TESTED'),
    }
    if platform == 'claude':
        base['commands'] = './commands/'
    elif platform == 'gemini':
        base['contextFileName'] = 'skills/deepcloner/SKILL.md'
        base['commands'] = './commands/'
    return base


def build_agent_archive(
    platform: str,
    meta: dict,
    version: str,
    out_dir: Path,
    root: Path = ROOT,
) -> Path:
    """Build a single AI agent distribution ZIP according to adapters/registry.json."""
    out_dir.mkdir(parents=True, exist_ok=True)
    archive = out_dir / meta['archive_name']
    skill_prefix = PurePosixPath(meta['archive_skill_dir'])
    classification = meta['classification']

    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as zf:
        _write_skill_payload(zf, root, skill_prefix)

        if classification in ('native_plugin', 'extension'):
            manifest_data = _plugin_manifest(platform, meta, version)
            zf.writestr(
                meta['manifest_path'],
                json.dumps(manifest_data, ensure_ascii=False, indent=2) + '\n',
            )
            if platform == 'codex':
                zf.write(root / 'adapters' / 'codex-branding.svg', 'assets/deepcloner.svg')
            cmd_file = meta.get('command_file')
            cmd_src = meta.get('command_source')
            if cmd_file and cmd_src and (root / cmd_src).is_file():
                zf.write(root / cmd_src, cmd_file)

        adapter_doc = meta.get('adapter_doc')
        if adapter_doc and (root / adapter_doc).is_file():
            zf.write(root / adapter_doc, PurePosixPath(adapter_doc).as_posix())

    return archive


def build_source_archive(out_dir: Path, root: Path = ROOT) -> Path:
    """Build clean deepcloner-source.zip excluding build artifacts and sensitive files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    archive = out_dir / 'deepcloner-source.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(root.rglob('*')):
            if not item.is_file():
                continue
            rel = item.relative_to(root)
            if _is_excluded(rel):
                continue
            zf.write(item, PurePosixPath(*rel.parts).as_posix())
    return archive


def build_universal_installer_archive(out_dir: Path, root: Path = ROOT) -> Path:
    """Build self-contained deepcloner-universal-installer.zip."""
    out_dir.mkdir(parents=True, exist_ok=True)
    archive = out_dir / 'deepcloner-universal-installer.zip'
    top_files = ('universal_installer.py', 'install.py', *SKILL_FILES)
    top_dirs = ('adapters', *SKILL_FOLDERS)
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as zf:
        for fname in top_files:
            src = root / fname
            if src.is_file():
                zf.write(src, fname)
        for dname in top_dirs:
            _write_dir_to_zip(zf, root / dname, PurePosixPath(dname))
    return archive


def _load_browser_builder(root: Path = ROOT):
    spec = importlib.util.spec_from_file_location('browser_build', root / 'browser-extension' / 'build.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def _build_cyclonedx_sbom(
    registry: dict,
    artifacts: list[dict],
    out_dir: Path,
    timestamp: str,
) -> dict:
    """Build a CycloneDX 1.5 JSON SBOM covering core components, extensions, and archives."""
    version = registry['version']
    package_name = registry['package_name']
    serial_uuid = uuid.uuid5(
        uuid.NAMESPACE_URL,
        f'https://github.com/invisioncode/deepcloner/releases/tag/v{version}',
    )

    components = [
        {
            'type': 'application',
            'bom-ref': f'{package_name}-core@{version}',
            'name': f'{package_name}-core',
            'version': version,
            'description': 'DeepCloner Python/Node core scripts, references, and universal installer.',
        },
    ]

    for item in artifacts:
        archive_path = out_dir / item['archive']
        digest = _sha256_file(archive_path)
        comp_type = 'file' if item['classification'] in ('source', 'installer') else 'application'
        props = [
            {'name': 'deepcloner:classification', 'value': item['classification']},
            {'name': 'deepcloner:archive', 'value': item['archive']},
            {'name': 'deepcloner:live_discovery', 'value': item.get('live_discovery', 'NOT_TESTED')},
        ]
        if item.get('manifest_path'):
            props.append({'name': 'deepcloner:manifest_path', 'value': item['manifest_path']})
        components.append({
            'type': comp_type,
            'bom-ref': item['archive'],
            'name': item['name'],
            'version': version,
            'hashes': [{'alg': 'SHA-256', 'content': digest}],
            'properties': props,
        })

    return {
        'bomFormat': 'CycloneDX',
        'specVersion': '1.5',
        'serialNumber': f'urn:uuid:{serial_uuid}',
        'version': 1,
        'metadata': {
            'timestamp': timestamp,
            'tools': [
                {
                    'vendor': 'DeepCloner',
                    'name': 'build_distributions.py',
                    'version': version,
                }
            ],
            'component': {
                'type': 'application',
                'bom-ref': f'{package_name}@{version}',
                'name': package_name,
                'version': version,
                'description': 'Evidence-first authorized website reconstruction, Blueprint extraction, and i18n scaffolding.',
            },
        },
        'components': components,
    }


def _build_release_manifest(
    registry: dict,
    artifacts: list[dict],
    out_dir: Path,
    timestamp: str,
) -> dict:
    """Build RELEASE_MANIFEST.json summarizing version, archives, classifications, SBOM, and checksums."""
    classification_counts: dict[str, int] = {}
    archive_entries = []
    for item in artifacts:
        cls = item['classification']
        classification_counts[cls] = classification_counts.get(cls, 0) + 1
        archive_path = out_dir / item['archive']
        entry = {
            'name': item['name'],
            'archive': item['archive'],
            'classification': cls,
            'sha256': _sha256_file(archive_path),
            'size_bytes': archive_path.stat().st_size,
            'live_discovery': item.get('live_discovery', 'NOT_TESTED'),
        }
        if item.get('display_name'):
            entry['display_name'] = item['display_name']
        if item.get('manifest_path'):
            entry['manifest_path'] = item['manifest_path']
        archive_entries.append(entry)

    return {
        'schema_version': 1,
        'package': registry['package_name'],
        'version': registry['version'],
        'generated_at': timestamp,
        'sbom_path': 'sbom.cdx.json',
        'checksums_path': 'SHA256SUMS.txt',
        'classifications': classification_counts,
        'archives': archive_entries,
    }


def build_all(out_dir: Path, root: Path = ROOT) -> dict:
    """Build source, universal installer, 12 agent archives, and 4 browser extension archives."""
    out_dir = Path(out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    registry = load_registry(root / 'adapters' / 'registry.json')
    version = registry['version']

    artifacts = []

    src_zip = build_source_archive(out_dir, root)
    artifacts.append({
        'name': 'source',
        'archive': src_zip.name,
        'classification': 'source',
        'live_discovery': 'NOT_APPLICABLE',
    })

    inst_zip = build_universal_installer_archive(out_dir, root)
    artifacts.append({
        'name': 'universal-installer',
        'archive': inst_zip.name,
        'classification': 'installer',
        'live_discovery': 'NOT_APPLICABLE',
    })

    for platform, meta in registry['platforms'].items():
        agent_zip = build_agent_archive(platform, meta, version, out_dir, root)
        artifacts.append({
            'name': platform,
            'display_name': meta['display_name'],
            'archive': agent_zip.name,
            'classification': meta['classification'],
            'manifest_path': meta['manifest_path'],
            'live_discovery': meta.get('live_discovery', 'NOT_TESTED'),
        })

    browser_build = _load_browser_builder(root)
    ext_dir = out_dir / 'extensions'
    for browser_name, _unpacked, archive_path in browser_build(ext_dir):
        flat_dest = out_dir / archive_path.name
        shutil.copy2(archive_path, flat_dest)
        artifacts.append({
            'name': f'browser-{browser_name}',
            'archive': flat_dest.name,
            'classification': 'browser_extension',
            'manifest_path': 'manifest.json',
            'live_discovery': 'NOT_TESTED',
        })

    timestamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    manifest = {
        'package': registry['package_name'],
        'version': version,
        'artifacts': artifacts,
    }
    (out_dir / 'distribution-manifest.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )

    sbom = _build_cyclonedx_sbom(registry, artifacts, out_dir, timestamp)
    (out_dir / 'sbom.cdx.json').write_text(
        json.dumps(sbom, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )

    release_manifest = _build_release_manifest(registry, artifacts, out_dir, timestamp)
    (out_dir / 'RELEASE_MANIFEST.json').write_text(
        json.dumps(release_manifest, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )

    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Build DeepCloner universal distribution packages.')
    parser.add_argument('--out', default=str(ROOT / 'dist'), help='Output directory (default: dist/)')
    args = parser.parse_args(argv)
    manifest = build_all(Path(args.out))
    print(f"Built {len(manifest['artifacts'])} distribution archives for v{manifest['version']} in {Path(args.out).resolve()}")
    for item in manifest['artifacts']:
        print(f"  - {item['archive']} [{item['classification']}]")
    return 0


if __name__ == '__main__':
    sys.exit(main())
