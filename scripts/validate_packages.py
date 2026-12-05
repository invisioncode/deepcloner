#!/usr/bin/env python3
"""Validate all DeepCloner distribution ZIPs, manifests, security, and SHA256SUMS.txt."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import io
import math
import stat
from xml.parsers import expat
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / 'adapters' / 'registry.json'

FORBIDDEN_NAMES = {'.DS_Store', 'Thumbs.db', '.env', 'reviewed-capture.json'}
FORBIDDEN_PARTS = {'__pycache__', '.git', '.venv', 'venv', 'node_modules', '.pytest_cache'}
FORBIDDEN_SUFFIXES = ('.pyc', '.pyo', '.pem', '.key', '.har')

DISALLOWED_CONTENT_RULES = (
    ('aws_access_key', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('private_key_block', re.compile(r'-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----')),
    ('github_pat', re.compile(r'\b(?:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{20,})\b')),
    ('openai_key', re.compile(r'\bsk-(?:proj-)?[A-Za-z0-9]{20,}\b')),
    ('slack_token', re.compile(r'\bxox[baprs]-[0-9A-Za-z-]{10,}\b')),
)


def _detect_disallowed_rule(content: str) -> str | None:
    if DISALLOWED_CONTENT_RULES[0][1].search(content):
        return 'aws_access_key'
    if DISALLOWED_CONTENT_RULES[1][1].search(content):
        return 'private_key_block'
    if DISALLOWED_CONTENT_RULES[2][1].search(content):
        return 'github_pat'
    if DISALLOWED_CONTENT_RULES[3][1].search(content):
        return 'openai_key'
    if DISALLOWED_CONTENT_RULES[4][1].search(content):
        return 'slack_token'
    return None

TEXT_EXTENSIONS = {
    '.md', '.json', '.toml', '.yml', '.yaml', '.py', '.js', '.mjs',
    '.html', '.css', '.txt', '.sh', '.mmd',
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def generate_checksums(dist_dir: Path) -> Path:
    """Generate SHA256SUMS.txt for all .zip archives in dist_dir."""
    zips = sorted(p for p in dist_dir.glob('*.zip') if p.is_file())
    lines = [f'{sha256_file(p)}  {p.name}' for p in zips]
    sums_path = dist_dir / 'SHA256SUMS.txt'
    sums_path.write_text('\n'.join(lines) + ('\n' if lines else ''), encoding='utf-8')
    return sums_path


def verify_checksums(dist_dir: Path) -> list[str]:
    """Verify SHA256SUMS.txt matches all .zip files in dist_dir."""
    errors = []
    sums_path = dist_dir / 'SHA256SUMS.txt'
    if not sums_path.is_file():
        return [f'Missing {sums_path}']
    recorded = {}
    for line in sums_path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 2:
            errors.append(f'Malformed SHA256SUMS line: {line}')
            continue
        digest, name = parts
        recorded[name] = digest

    actual_zips = {p.name: p for p in dist_dir.glob('*.zip') if p.is_file()}
    for name in sorted(actual_zips):
        if name not in recorded:
            errors.append(f'Archive missing from SHA256SUMS.txt: {name}')
        elif sha256_file(actual_zips[name]) != recorded[name]:
            errors.append(f'Checksum mismatch for {name}')
    for name in sorted(recorded):
        if name not in actual_zips:
            errors.append(f'Checksum listed for missing archive: {name}')
    return errors


SUPPORTED_CODEX_CATEGORIES = {
    'Developer Tools',
    'Productivity',
    'Coding',
    'Design',
    'Writing',
    'Research',
    'Business',
    'Utilities',
    'Data',
    'Engineering & IT',
    'Creativity',
}

CODEX_ALLOWED_ROOT_KEYS = {
    'name',
    'version',
    'description',
    'author',
    'homepage',
    'repository',
    'license',
    'keywords',
    'skills',
    'interface',
    'mcpServers',
    'extensions',
}


CODEX_BRANDING_FIELDS = ('composerIcon', 'logo', 'composerIconDark', 'logoDark')
CODEX_IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.svg'}
CODEX_IMAGE_LIMIT = 5 * 1024 * 1024


def _branding_path(value: Any) -> str | None:
    if not isinstance(value, str) or not value.startswith('./') or value != value.strip():
        return None
    rel = value[2:]
    if (
        not rel or '\\' in rel or ':' in rel
        or any(ord(c) < 32 or ord(c) == 127 for c in rel)
        or any(part in ('', '.', '..') for part in rel.split('/'))
    ):
        return None
    return rel


def _svg_dimensions(data: bytes) -> tuple[float, float]:
    """Read bounded UTF-8 SVG; prohibit DTDs and entities."""
    data.decode('utf-8', errors='strict')
    parser = expat.ParserCreate(encoding='UTF-8', namespace_separator=' ')
    root = []

    def reject_declaration(*args):
        raise ValueError('SVG DTD/entity declarations are forbidden')

    def record_root(name, attrs):
        if not root:
            root.append((name, attrs))

    parser.StartDoctypeDeclHandler = reject_declaration
    parser.EntityDeclHandler = reject_declaration
    parser.ExternalEntityRefHandler = reject_declaration
    parser.StartElementHandler = record_root
    parser.Parse(data, True)
    if not root or root[0][0] not in ('svg', 'http://www.w3.org/2000/svg svg'):
        raise ValueError('SVG root must be svg')
    attrs = root[0][1]
    if 'viewBox' in attrs:
        vals = [float(x) for x in re.split(r'[\s,]+', attrs['viewBox'].strip())]
        if len(vals) != 4 or not all(math.isfinite(x) for x in vals):
            raise ValueError('SVG viewBox must have four finite numeric values')
        return vals[2], vals[3]
    return float(attrs['width']), float(attrs['height'])


def _validate_branding_image(data: bytes, ext: str) -> None:
    if len(data) > CODEX_IMAGE_LIMIT:
        raise ValueError('image exceeds 5 MiB')
    if ext == '.svg':
        width, height = _svg_dimensions(data)
    else:
        try:
            from PIL import Image
        except ImportError as exc:
            raise ValueError('Pillow is required to validate raster branding images') from exc
        expected = {'.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG', '.webp': 'WEBP'}[ext]
        with Image.open(io.BytesIO(data)) as im:
            if im.format != expected:
                raise ValueError('image extension does not match decoded format')
            width, height = im.size
            if width > 4096 or height > 4096:
                raise ValueError('raster dimensions exceed 4096 pixels')
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            im.load()
    if not all(math.isfinite(x) and x >= 48 for x in (width, height)) or width != height:
        raise ValueError('image must be square and at least 48x48')


def validate_codex_branding_assets(pm: Any, zf: zipfile.ZipFile, context: str) -> list[str]:
    """Validate actual regular image files in the ZIP, not just their names."""
    iface = pm.get('interface') if isinstance(pm, dict) else None
    if not isinstance(iface, dict):
        return []  # Reported by manifest validator.
    errors = []
    for field in CODEX_BRANDING_FIELDS:
        path = _branding_path(iface.get(field))
        if path is None or PurePosixPath(path).suffix.lower() not in CODEX_IMAGE_EXTENSIONS:
            continue  # Reported by manifest validator.
        try:
            info = zf.getinfo(path)
            if info.is_dir() or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG):
                raise ValueError('branding asset must be a regular file')
            if info.file_size > CODEX_IMAGE_LIMIT:
                raise ValueError('image exceeds 5 MiB')
            with zf.open(info) as stream:
                data = stream.read(CODEX_IMAGE_LIMIT + 1)
            _validate_branding_image(data, PurePosixPath(path).suffix.lower())
        except Exception as exc:
            errors.append(f'{context}: interface.{field}: invalid branding image: {exc}')
    return errors


def validate_codex_plugin_manifest(pm: Any, expected_version: str, archive_names: set[str] | None = None, context: str = '.codex-plugin/plugin.json') -> list[str]:
    """Validate OpenAI Codex .codex-plugin/plugin.json against submission schema & limits."""
    errors: list[str] = []
    if not isinstance(pm, dict):
        return [f'{context}: manifest must be a JSON object']

    extra_keys = sorted(set(pm.keys()) - CODEX_ALLOWED_ROOT_KEYS)
    if extra_keys:
        errors.append(f'{context}: unrecognized root properties: {", ".join(extra_keys)}')

    if not isinstance(pm.get('name'), str) or not re.match(r'^[a-z0-9][a-z0-9-]*$', pm['name']):
        errors.append(f'{context}: invalid or missing root name')
    if pm.get('version') != expected_version:
        errors.append(f'{context}: manifest version {pm.get("version")} != {expected_version}')
    if not isinstance(pm.get('description'), str) or not pm['description'].strip():
        errors.append(f'{context}: missing root description')

    author = pm.get('author')
    if not isinstance(author, dict) or not isinstance(author.get('name'), str) or not author['name'].strip():
        errors.append(f'{context}: author must be an object with non-empty author.name')

    skills_path = pm.get('skills')
    if (
        not isinstance(skills_path, str)
        or not skills_path.startswith('./')
        or '..' in PurePosixPath(skills_path).parts
        or '\\' in skills_path
    ):
        errors.append(f'{context}: skills must be a valid relative path starting with "./" (got {skills_path!r})')
    elif archive_names is not None:
        norm = skills_path[2:].strip('/')
        prefix = f'{norm}/' if norm else ''
        if not any(n.startswith(prefix) and n.endswith('/SKILL.md') for n in archive_names):
            errors.append(f'{context}: skills path {skills_path!r} does not contain any */SKILL.md in archive')

    iface = pm.get('interface')
    if not isinstance(iface, dict):
        errors.append(f'{context}: interface object is required')
        return errors

    def _check_str(field: str, max_len: int, *, single_line: bool = True) -> None:
        val = iface.get(field)
        if not isinstance(val, str) or not val.strip():
            errors.append(f'{context}: interface.{field} is required and must be a non-empty string')
            return
        if single_line and ('\n' in val or '\r' in val):
            errors.append(f'{context}: interface.{field} must be single-line')
        if len(val) > max_len:
            errors.append(f'{context}: interface.{field} exceeds {max_len} chars (got {len(val)})')

    _check_str('displayName', 30, single_line=True)
    _check_str('shortDescription', 30, single_line=True)
    _check_str('longDescription', 4000, single_line=False)
    _check_str('developerName', 80, single_line=True)

    cat = iface.get('category')
    if not isinstance(cat, str) or cat not in SUPPORTED_CODEX_CATEGORIES:
        errors.append(f'{context}: interface.category {cat!r} is not a supported category')

    caps = iface.get('capabilities')
    if not isinstance(caps, list) or not caps:
        errors.append(f'{context}: interface.capabilities must be a non-empty array of strings')
    else:
        if len(caps) > 20:
            errors.append(f'{context}: interface.capabilities exceeds max 20 items (got {len(caps)})')
        for idx, cap in enumerate(caps):
            if not isinstance(cap, str) or not cap.strip():
                errors.append(f'{context}: interface.capabilities[{idx}] must be a non-empty string')
            elif '\n' in cap or '\r' in cap:
                errors.append(f'{context}: interface.capabilities[{idx}] must be single-line')
            elif len(cap) > 120:
                errors.append(f'{context}: interface.capabilities[{idx}] exceeds 120 chars')

    for field in CODEX_BRANDING_FIELDS:
        required = field in ('composerIcon', 'logo')
        if not required and field not in iface:
            continue
        path = _branding_path(iface.get(field))
        if path is None:
            errors.append(f'{context}: interface.{field} requires a safe ./-prefixed image path')
        elif PurePosixPath(path).suffix.lower() not in CODEX_IMAGE_EXTENSIONS:
            errors.append(f'{context}: interface.{field} has an unsupported image format')
        elif archive_names is not None and path not in archive_names:
            errors.append(f'{context}: interface.{field} references a missing image file: {path}')

    wurl = iface.get('websiteURL')
    if not isinstance(wurl, str) or not wurl.startswith('https://'):
        errors.append(f'{context}: interface.websiteURL must be a valid https:// URL')

    return errors


def _validate_archive_paths_and_secrets(zf: zipfile.ZipFile, archive_name: str) -> list[str]:
    errors = []
    bad_entry = zf.testzip()
    if bad_entry is not None:
        errors.append(f'{archive_name}: corrupt ZIP entry {bad_entry}')
        return errors

    for info in zf.infolist():
        name = info.filename
        if '\\' in name or name.startswith('/') or re.match(r'^[A-Za-z]:', name):
            errors.append(f'{archive_name}: unsafe archive path {name}')
            continue
        parts = PurePosixPath(name).parts
        if '..' in parts:
            errors.append(f'{archive_name}: path traversal in {name}')
        if any(part in FORBIDDEN_PARTS for part in parts):
            errors.append(f'{archive_name}: forbidden directory in {name}')
        base = parts[-1] if parts else ''
        if base in FORBIDDEN_NAMES or base.endswith(FORBIDDEN_SUFFIXES):
            errors.append(f'{archive_name}: forbidden file {name}')

        if not info.is_dir() and PurePosixPath(name).suffix.lower() in TEXT_EXTENSIONS:
            try:
                content = zf.read(name).decode('utf-8', errors='replace')
            except Exception as exc:
                errors.append(f'{archive_name}: unreadable entry {name}: {exc}')
                continue
            matched_rule = _detect_disallowed_rule(content)
            if matched_rule is not None:
                errors.append(f'{archive_name}: disallowed pattern ({matched_rule}) in {name}')
    return errors


def _validate_skill_frontmatter(text: str, context: str) -> list[str]:
    lines = text.splitlines()
    if len(lines) < 3 or lines[0].strip() != '---':
        return [f'{context}: SKILL.md missing YAML frontmatter opening ---']
    try:
        end_idx = lines[1:].index('---') + 1
    except ValueError:
        return [f'{context}: SKILL.md missing YAML frontmatter closing ---']
    fm = '\n'.join(lines[1:end_idx])
    errors = []
    if 'name: deepcloner' not in fm:
        errors.append(f'{context}: SKILL.md frontmatter missing "name: deepcloner"')
    if 'description:' not in fm:
        errors.append(f'{context}: SKILL.md frontmatter missing "description:"')
    return errors


def _validate_version_consistency(root: Path, expected_version: str) -> list[str]:
    errors = []
    try:
        with (root / 'pyproject.toml').open('rb') as project_file:
            project_version = tomllib.load(project_file).get('project', {}).get('version')
        if project_version != expected_version:
            errors.append(f'pyproject.toml project.version ({project_version}) != {expected_version}')
    except (OSError, ValueError, AttributeError) as exc:
        errors.append(f'Failed to inspect pyproject.toml project.version: {exc}')

    inst_path = root / 'universal_installer.py'
    inst = inst_path.read_text(encoding='utf-8')
    try:
        spec = importlib.util.spec_from_file_location('deepcloner_installer_check', inst_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        inst_ver = getattr(mod, 'VERSION', None)
        skill_ver = getattr(mod, 'SKILL_VERSION', None)
        fallback_ver = mod._canonical_version() if hasattr(mod, '_canonical_version') else inst_ver
        if inst_ver != expected_version:
            errors.append(f'universal_installer.py VERSION ({inst_ver}) != {expected_version}')
        if skill_ver != expected_version:
            errors.append(f'universal_installer.py SKILL_VERSION ({skill_ver}) != {expected_version}')
        if fallback_ver != expected_version or f"'{expected_version}'" not in inst:
            errors.append(f'universal_installer.py default canonical version does not match {expected_version}')
    except Exception as exc:
        errors.append(f'Failed to inspect universal_installer.py versions: {exc}')

    ext_manifest = json.loads((root / 'extension' / 'manifest.json').read_text(encoding='utf-8'))
    if ext_manifest.get('version') != expected_version:
        errors.append(f'extension/manifest.json version {ext_manifest.get("version")} != {expected_version}')
    changelog = (root / 'CHANGELOG.md').read_text(encoding='utf-8')
    if f'## [{expected_version}]' not in changelog:
        errors.append(f'CHANGELOG.md missing section for [{expected_version}]')
    compat_path = root / 'COMPATIBILITY_MATRIX.md'
    if compat_path.is_file():
        compat = compat_path.read_text(encoding='utf-8')
        if f'v{expected_version}' not in compat:
            errors.append(f'COMPATIBILITY_MATRIX.md missing reference to v{expected_version}')
    return errors


def validate_all(
    dist_dir: Path,
    root: Path = ROOT,
    verify_sums: bool = False,
) -> dict:
    """Validate all archives in dist_dir and return a structured report."""
    dist_dir = Path(dist_dir).expanduser().resolve()
    registry = json.loads((root / 'adapters' / 'registry.json').read_text(encoding='utf-8'))
    expected_version = registry['version']
    errors: list[str] = []
    warnings: list[str] = []
    checked_archives: list[str] = []

    errors.extend(_validate_version_consistency(root, expected_version))

    expected_archives = {
        'deepcloner-source.zip',
        'deepcloner-universal-installer.zip',
        *(m['archive_name'] for m in registry['platforms'].values()),
        'deepcloner-chrome.zip',
        'deepcloner-brave.zip',
        'deepcloner-edge.zip',
        'deepcloner-firefox.zip',
    }

    for arch_name in sorted(expected_archives):
        arch_path = dist_dir / arch_name
        if not arch_path.is_file():
            errors.append(f'Missing expected archive: {arch_name}')
            continue
        checked_archives.append(arch_name)
        with zipfile.ZipFile(arch_path, 'r') as zf:
            errors.extend(_validate_archive_paths_and_secrets(zf, arch_name))
            names = set(zf.namelist())

            if arch_name == 'deepcloner-source.zip':
                for req in ('SKILL.md', 'universal_installer.py', 'install.py', 'adapters/registry.json'):
                    if req not in names:
                        errors.append(f'{arch_name}: missing {req}')
                if 'SKILL.md' in names:
                    errors.extend(_validate_skill_frontmatter(zf.read('SKILL.md').decode('utf-8'), arch_name))
            elif arch_name == 'deepcloner-universal-installer.zip':
                for req in ('universal_installer.py', 'install.py', 'SKILL.md', 'adapters/registry.json'):
                    if req not in names:
                        errors.append(f'{arch_name}: missing {req}')
                if 'SKILL.md' in names:
                    errors.extend(_validate_skill_frontmatter(zf.read('SKILL.md').decode('utf-8'), arch_name))
            elif arch_name.startswith('deepcloner-') and arch_name.replace('deepcloner-', '').replace('.zip', '') in ('chrome', 'brave', 'edge', 'firefox'):
                browser = arch_name.replace('deepcloner-', '').replace('.zip', '')
                for req in ('manifest.json', 'popup.html', 'popup.css', 'popup.js'):
                    if req not in names:
                        errors.append(f'{arch_name}: missing root {req}')
                if 'manifest.json' in names:
                    m = json.loads(zf.read('manifest.json').decode('utf-8'))
                    if m.get('manifest_version') != 3:
                        errors.append(f'{arch_name}: manifest_version != 3')
                    if m.get('version') != expected_version:
                        errors.append(f'{arch_name}: version {m.get("version")} != {expected_version}')
                    if 'host_permissions' in m:
                        errors.append(f'{arch_name}: forbidden host_permissions')
                    if browser == 'firefox' and 'browser_specific_settings' not in m:
                        errors.append(f'{arch_name}: missing browser_specific_settings')
                    if browser != 'firefox' and 'browser_specific_settings' in m:
                        errors.append(f'{arch_name}: unexpected browser_specific_settings')
            else:
                # Agent platform archive
                plat_entry = next(
                    (p, m) for p, m in registry['platforms'].items() if m['archive_name'] == arch_name
                )
                plat_name, meta = plat_entry
                skill_md = f"{meta['archive_skill_dir']}/SKILL.md"
                if skill_md not in names:
                    errors.append(f'{arch_name}: missing {skill_md}')
                else:
                    errors.extend(_validate_skill_frontmatter(zf.read(skill_md).decode('utf-8'), arch_name))
                for req_dir in ('scripts/', 'references/'):
                    prefix = f"{meta['archive_skill_dir']}/{req_dir}"
                    if not any(n.startswith(prefix) for n in names):
                        errors.append(f'{arch_name}: missing {prefix}')
                required_skill_entries = (
                    'adapters/registry.json',
                    'adapters/shared-protocol.md',
                    'adapters/design-profiles/registry.json',
                    'scripts/evidence_engine.py',
                    'scripts/discovery_engine.py',
                    'scripts/interaction_engine.py',
                    'scripts/auth_session_engine.py',
                    'scripts/network_intel.py',
                    'scripts/design_intel.py',
                    'scripts/a11y_perf_intel.py',
                    'scripts/architecture_intel.py',
                    'scripts/autonomous_qa.py',
                    'scripts/agent_runtime.py',
                    'scripts/output_contract.py',
                    'references/evidence-confidence.md',
                    'references/discovery-interaction-auth.md',
                    'references/design-intelligence.md',
                    'references/architecture-autonomous-qa.md',
                    'references/output-contract.md',
                )
                for req_entry in required_skill_entries:
                    full_req = f"{meta['archive_skill_dir']}/{req_entry}"
                    if full_req not in names:
                        errors.append(f'{arch_name}: missing required intelligence payload {full_req}')
                if meta['manifest_path'] not in names:
                    errors.append(f'{arch_name}: missing manifest {meta["manifest_path"]}')
                elif plat_name == 'codex':
                    pm = json.loads(zf.read(meta['manifest_path']).decode('utf-8'))
                    errors.extend(validate_codex_plugin_manifest(pm, expected_version, names, f'{arch_name}:{meta["manifest_path"]}'))
                    errors.extend(validate_codex_branding_assets(pm, zf, f'{arch_name}:{meta["manifest_path"]}'))
                elif meta['classification'] in ('native_plugin', 'extension'):
                    pm = json.loads(zf.read(meta['manifest_path']).decode('utf-8'))
                    if pm.get('version') != expected_version:
                        errors.append(f'{arch_name}: manifest version {pm.get("version")} != {expected_version}')
                    if pm.get('classification') != meta['classification']:
                        errors.append(f'{arch_name}: manifest classification mismatch')
                if meta.get('command_file') and meta['command_file'] not in names:
                    errors.append(f'{arch_name}: missing command file {meta["command_file"]}')

    if verify_sums:
        errors.extend(verify_checksums(dist_dir))

    discovery_status = {}
    for plat, meta in registry['platforms'].items():
        exe = meta.get('executable')
        installed = bool(exe and shutil.which(exe))
        discovery_status[plat] = {
            'classification': meta['classification'],
            'executable_found': installed,
            'live_discovery': 'NOT_TESTED',
        }
        if not installed:
            warnings.append(f'{plat}: runtime not installed locally; live discovery is NOT_TESTED')

    return {
        'ok': len(errors) == 0,
        'version': expected_version,
        'checked_archives': checked_archives,
        'errors': errors,
        'warnings': warnings,
        'discovery_status': discovery_status,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Validate DeepCloner distribution packages and checksums.')
    parser.add_argument('--dir', default=str(ROOT / 'dist'), help='Distribution directory (default: dist/)')
    parser.add_argument('--generate-checksums', action='store_true', help='Generate SHA256SUMS.txt in --dir')
    parser.add_argument('--verify-checksums', action='store_true', help='Verify SHA256SUMS.txt in --dir')
    parser.add_argument('--json', action='store_true', help='Output JSON report')
    args = parser.parse_args(argv)

    dist_dir = Path(args.dir).expanduser().resolve()
    if args.generate_checksums:
        sums = generate_checksums(dist_dir)
        if not args.json:
            print(f'Generated {sums}')

    report = validate_all(dist_dir, ROOT, verify_sums=args.verify_checksums)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Validated {len(report['checked_archives'])} archives for v{report['version']}: {'PASS' if report['ok'] else 'FAIL'}")
        for err in report['errors']:
            print(f'  ERROR: {err}', file=sys.stderr)
        print('Live agent discovery status: NOT_TESTED (offline package validation only).')
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
