#!/usr/bin/env python3
"""DeepCloner Universal Installer — project/user Agent Skills, stdlib only.

Only copies a packaged SKILL.md and supporting data. No app credentials or network access.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid

def _canonical_version(default: str = '1.6.1') -> str:
    """Resolve canonical package version from adapters/registry.json when present."""
    reg_path = Path(__file__).resolve().parent / 'adapters' / 'registry.json'
    if reg_path.is_file():
        try:
            ver = json.loads(reg_path.read_text(encoding='utf-8')).get('version')
            if isinstance(ver, str) and ver.strip():
                return ver.strip()
        except Exception:
            pass
    return default


VERSION = _canonical_version()
SKILL_VERSION = VERSION
MARKER = '.deepcloner-install.json'
# Shared paths intentionally duplicate for codex and amp: plan deduplicates targets.
TARGETS = {
    'codex': '.agents/skills/deepcloner',
    'claude': '.claude/skills/deepcloner',
    'gemini': '.gemini/skills/deepcloner',
    'cursor': '.cursor/skills/deepcloner',
    'copilot': '.github/skills/deepcloner',
    'grok': '.grok/skills/deepcloner',
    'opencode': '.opencode/skills/deepcloner',
    'cline': '.cline/skills/deepcloner',
    'windsurf': '.windsurf/skills/deepcloner',
    'amp': '.agents/skills/deepcloner',
    'qoder': '.qoder/skills/deepcloner',
    'antigravity': '.agent/skills/deepcloner',
}
# Optional extras: require no app-specific plugin marketplace flow.
COMMANDS = {'gemini': ('.gemini/commands/deepcloner.toml', 'adapters/gemini-command.toml')}
SOURCE_FOLDERS = ('references', 'scripts', 'extension', 'docs', 'ci-templates')
SOURCE_FILES = ('SKILL.md', 'CHANGELOG.md', 'README.md')
REQUIRED_PAYLOAD_DIRS = ('references', 'scripts')


def load_platform_registry(source: Path | None = None) -> dict:
    """Load adapters/registry.json when available; return empty dict otherwise."""
    base = source or Path(__file__).resolve().parent
    reg = base / 'adapters' / 'registry.json'
    if reg.is_file():
        try:
            return json.loads(reg.read_text(encoding='utf-8')).get('platforms', {})
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def home_for(name: str) -> Path:
    # Project and user locations use the same documented relative skill roots for
    # supported agents. Some tools may use different custom/global directories.
    if name == 'copilot':
        return Path('~').expanduser() / '.copilot/skills/deepcloner'
    if name == 'antigravity':
        return Path('~').expanduser() / '.gemini/antigravity/skills/deepcloner'
    return Path('~').expanduser() / TARGETS[name]


def target_for(name: str, project: Path, scope: str) -> Path:
    return (project / TARGETS[name]) if scope == 'project' else home_for(name)


def detect_agents(project: Path, scope: str = 'project') -> list[str]:
    """Conservative detection from project/user config folders and PATH. No remote scan."""
    markers = {
        'codex': ('.agents', 'AGENTS.md'), 'claude': ('.claude', 'CLAUDE.md'),
        'gemini': ('.gemini', 'GEMINI.md'), 'cursor': ('.cursor', '.cursorrules'),
        'copilot': ('.github',), 'grok': ('.grok',),
        'opencode': ('.opencode', 'opencode.json'), 'cline': ('.cline', '.clinerules'),
        'windsurf': ('.windsurf', '.windsurfrules'), 'amp': ('.amp',),
        'qoder': ('.qoder',),
        'antigravity': ('.agent', '.gemini/antigravity'),
    }
    found = []
    for name, probes in markers.items():
        if scope == 'user':
            user_root = home_for(name).parent.parent
            if user_root.exists() and user_root != Path('~').expanduser():
                found.append(name)
                continue
        if any((project / p).exists() for p in probes):
            found.append(name)
    # A dedicated executable is a strong hint for CLI agents; do not infer
    # ambiguous IDE installations solely from local executables.
    bins = {'codex': 'codex', 'claude': 'claude', 'gemini': 'gemini', 'opencode': 'opencode', 'amp': 'amp', 'qoder': 'qoder'}
    for name, executable in bins.items():
        if name not in found and shutil.which(executable):
            found.append(name)
    return found


def payload(source: Path, to: Path) -> None:
    to.mkdir(parents=True, exist_ok=True)
    for fname in SOURCE_FILES:
        if (source / fname).is_file():
            shutil.copy2(source / fname, to / fname)
    for dirname in SOURCE_FOLDERS:
        if (source / dirname).is_dir():
            shutil.copytree(source / dirname, to / dirname,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store'))
    for fname in ('registry.json', 'shared-protocol.md'):
        src_adp = source / 'adapters' / fname
        if src_adp.is_file():
            (to / 'adapters').mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_adp, to / 'adapters' / fname)
    profiles_dir = source / 'adapters' / 'design-profiles'
    if profiles_dir.is_dir():
        shutil.copytree(profiles_dir, to / 'adapters' / 'design-profiles',
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store'))
    (to / MARKER).write_text(json.dumps({
        'tool': 'deepcloner-universal-installer',
        'installer_version': VERSION,
        'skill_version': SKILL_VERSION,
    }, indent=2) + '\n', encoding='utf-8')


def check_sources(source: Path) -> None:
    if not (source / 'SKILL.md').is_file():
        raise RuntimeError(f'Missing SKILL.md in source {source}')
    if 'name: deepcloner' not in (source / 'SKILL.md').read_text(encoding='utf-8')[:500].splitlines():
        raise RuntimeError('Unexpected SKILL.md manifest; refusing to install')


def resolve_selection(args, project: Path) -> list[str]:
    if args.platform == 'detect':
        picked = detect_agents(project, args.scope)
    elif args.platform == 'all':
        picked = list(TARGETS)
    else:
        picked = [x.strip().lower() for x in args.platform.split(',') if x.strip()]
    invalid = [x for x in picked if x not in TARGETS]
    if invalid:
        raise ValueError('Unsupported platforms: ' + ', '.join(invalid))
    # Keep first per physical installation path (Codex and Amp share one).
    dedup = {}
    for agent in picked:
        d = target_for(agent, project, args.scope)
        dedup.setdefault(d, []).append(agent)
    return picked


def build_plan(agents: list[str], project: Path, scope: str):
    by_dest = {}
    for name in agents:
        dest = target_for(name, project, scope)
        by_dest.setdefault(dest, []).append(name)
    return by_dest


def safe_dest(dest: Path) -> None:
    if dest.is_symlink():
        raise RuntimeError(f'Refusing symlink target: {dest}')
    if dest.exists() and not dest.is_dir():
        raise RuntimeError(f'Refusing non-directory: {dest}')
    if dest.exists():
        skill = dest / 'SKILL.md'
        if skill.is_symlink() or not skill.is_file() or 'name: deepcloner' not in skill.read_text(encoding='utf-8')[:500].splitlines():
            raise RuntimeError(f'Refusing directory without a DeepCloner SKILL.md: {dest}')
    # Parent directory must not be an attacker-controlled symlink.
    for parent in dest.parents:
        if parent.is_symlink():
            raise RuntimeError(f'Refusing symlink parent: {parent}')


def check_integrity(dest: Path) -> tuple[bool, list[str], dict | None]:
    """Verify an installed DeepCloner skill directory without touching files."""
    issues = []
    if dest.is_symlink():
        return False, ['destination is a symlink'], None
    if any(p.is_symlink() for p in dest.parents):
        return False, ['parent directory is a symlink'], None
    if not dest.is_dir():
        return False, ['not installed'], None

    skill = dest / 'SKILL.md'
    if skill.is_symlink() or not skill.is_file():
        issues.append('missing SKILL.md')
    else:
        header = skill.read_text(encoding='utf-8')[:500].splitlines()
        if 'name: deepcloner' not in header:
            issues.append('invalid SKILL.md frontmatter')

    for req_dir in REQUIRED_PAYLOAD_DIRS:
        if not (dest / req_dir).is_dir():
            issues.append(f'missing {req_dir}/')

    meta = None
    marker = dest / MARKER
    if not marker.is_file():
        issues.append('missing install marker (legacy/unmanaged)')
    else:
        try:
            meta = json.loads(marker.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            issues.append('corrupt install marker')

    return len(issues) == 0, issues, meta


def install_plan(plan, source: Path, force: bool, dry_run: bool):
    # Preflight EVERYTHING before touching the first location.
    check_sources(source)
    for dest in plan:
        safe_dest(dest)
        if dest.exists() and not force:
            raise FileExistsError(f'Already exists: {dest}; use --force to upgrade')
    for dest, agents in plan.items():
        print(f'{"PLAN" if dry_run else "INSTALL"} {"/".join(agents)} → {dest}')
    if dry_run:
        return
    # Stage payloads on same filesystem then swap. Backups are rolled back
    # if any destination fails. Never delete a user's preexisting directory.
    swaps = []
    stages = []
    try:
        for dest in plan:
            dest.parent.mkdir(parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix='.deepcloner-stage-', dir=str(dest.parent)))
            stages.append(stage)
            payload(source, stage)
        for dest, stage in zip(plan, stages):
            backup = None
            if dest.exists():
                backup = dest.parent / ('.deepcloner-backup-' + uuid.uuid4().hex)
                dest.rename(backup)
            swaps.append((dest, backup))
            stage.rename(dest)
    except Exception:
        for dest, backup in reversed(swaps):
            if dest.is_dir():
                shutil.rmtree(dest)
            if backup and backup.exists():
                backup.rename(dest)
        raise
    else:
        # Retain prior versions on disk. Never roll back committed installs
        # because deleting a backup failed. Users can remove backups manually.
        for _, backup in swaps:
            if backup is not None:
                print(f'BACKUP retained: {backup}')
    finally:
        for stage in stages:
            if stage.exists():
                shutil.rmtree(stage, ignore_errors=True)


def uninstall_plan(plan, dry_run: bool) -> int:
    """Safely uninstall DeepCloner skill directories from planned destinations."""
    removed = 0
    for dest in plan:
        safe_dest(dest)
    for dest, agents in plan.items():
        if not dest.exists():
            print(f'SKIP {"/".join(agents)}: {dest} — not installed')
            continue
        print(f'{"PLAN UNINSTALL" if dry_run else "UNINSTALL"} {"/".join(agents)} → {dest}')
        if not dry_run:
            shutil.rmtree(dest)
            removed += 1
    return removed


def find_latest_backup(dest: Path) -> Path | None:
    """Return the most recent retained .deepcloner-backup-* directory for dest."""
    if not dest.parent.is_dir():
        return None
    backups = [
        p for p in dest.parent.glob('.deepcloner-backup-*')
        if p.is_dir() and not p.is_symlink()
    ]
    if not backups:
        return None
    backups.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return backups[0]


def rollback_plan(plan, dry_run: bool) -> int:
    """Restore the most recent retained backup for each planned destination."""
    restored = 0
    for dest, agents in plan.items():
        backup = find_latest_backup(dest)
        if backup is None:
            raise RuntimeError(f'No retained backup found for {"/".join(agents)} at {dest.parent}')
        safe_dest(backup)
        if dest.exists():
            safe_dest(dest)
    for dest, agents in plan.items():
        backup = find_latest_backup(dest)
        print(f'{"PLAN ROLLBACK" if dry_run else "ROLLBACK"} {"/".join(agents)}: {backup.name} → {dest}')
        if not dry_run:
            discarded = None
            if dest.exists():
                discarded = dest.parent / ('.deepcloner-rolled-back-' + uuid.uuid4().hex)
                dest.rename(discarded)
            try:
                backup.rename(dest)
            except Exception:
                if discarded and discarded.exists() and not dest.exists():
                    discarded.rename(dest)
                raise
            if discarded and discarded.exists():
                shutil.rmtree(discarded, ignore_errors=True)
            restored += 1
    return restored


def check_runtime_dependencies() -> dict[str, bool]:
    """Check optional/required runtime dependencies for installed DeepCloner scripts."""
    deps: dict[str, bool] = {}
    for mod_name, label in (('PIL', 'python-pillow'), ('playwright', 'python-playwright')):
        deps[label] = importlib.util.find_spec(mod_name) is not None
    node_bin = shutil.which('node')
    deps['node'] = node_bin is not None
    node_pw = False
    if node_bin:
        try:
            proc = subprocess.run(
                [node_bin, '-e', "import('playwright').then(()=>process.exit(0)).catch(()=>process.exit(1))"],
                capture_output=True,
                timeout=5,
                check=False,
            )
            node_pw = proc.returncode == 0
        except Exception:
            node_pw = False
    deps['node-playwright'] = node_pw
    return deps


def doctor(plan) -> int:
    registry = load_platform_registry()
    failures = 0
    for dest, agents in plan.items():
        ok, issues, meta = check_integrity(dest)
        cls_tags = [registry[a]['classification'] for a in agents if a in registry]
        cls_str = f' [{", ".join(dict.fromkeys(cls_tags))}]' if cls_tags else ''
        if ok:
            ver = meta.get('skill_version', 'unknown') if meta else 'unknown'
            detail = f'installed (managed, v{ver})'
            status = 'OK'
        elif not dest.exists():
            detail = 'not installed'
            status = 'MISSING'
            failures += 1
        elif issues == ['missing install marker (legacy/unmanaged)']:
            detail = 'installed (legacy/unmanaged)'
            status = 'OK'
        else:
            detail = f'integrity error ({"; ".join(issues)})'
            status = 'CORRUPT'
            failures += 1
        print(f'[{status}] {"/".join(agents)}{cls_str}: {dest} — {detail}')
    deps = check_runtime_dependencies()
    hints = {
        'python-pillow': 'pip install Pillow',
        'python-playwright': 'pip install playwright && python -m playwright install chromium webkit',
        'node': 'Install Node.js 22+',
        'node-playwright': 'npm install playwright (or python-playwright fallback)',
    }
    for dep, avail in deps.items():
        tag = 'DEP OK' if avail else 'DEP WARN'
        extra = '' if avail else f' — missing ({hints[dep]})'
        print(f'[{tag}] {dep}{extra}')
    print('Note: doctor checks files and local runtime deps only, not live agent discovery or execution (live discovery: NOT_TESTED).')
    return 1 if failures else 0


def show_version(project: Path, scope: str) -> int:
    """Print installer version and any detected/installed platform versions."""
    print(f'deepcloner-universal-installer {VERSION} (skill {SKILL_VERSION})')
    plan = build_plan(list(TARGETS), project, scope)
    for dest, agents in plan.items():
        if dest.is_dir():
            ok, _issues, meta = check_integrity(dest)
            ver = meta.get('skill_version', 'unmanaged') if meta else 'unmanaged'
            state = 'ok' if ok else 'incomplete'
            print(f'  {"/".join(agents)} ({scope}): v{ver} [{state}] at {dest}')
    return 0


def export_packages(platforms: list[str], out_dir: Path, source: Path) -> list[Path]:
    """Export native platform-specific ZIP packages using scripts/build_distributions.py."""
    builder_path = source / 'scripts' / 'build_distributions.py'
    if not builder_path.is_file():
        raise RuntimeError(f'Missing distribution builder: {builder_path}')
    spec = importlib.util.spec_from_file_location('build_distributions', builder_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    registry = mod.load_registry(source / 'adapters' / 'registry.json')
    version = registry['version']
    exported = []
    for name in platforms:
        meta = registry['platforms'][name]
        archive = mod.build_agent_archive(name, meta, version, out_dir, source)
        print(f'EXPORT {name} [{meta["classification"]}] → {archive}')
        exported.append(archive)
    return exported


def prompt_interactive_selection(project: Path, scope: str) -> list[str]:
    """Interactively prompt the user to select platforms."""
    registry = load_platform_registry()
    detected = set(detect_agents(project, scope))
    names = list(TARGETS)
    print('Available DeepCloner target platforms:')
    for idx, name in enumerate(names, 1):
        meta = registry.get(name, {})
        cls = meta.get('classification', 'agent_skill')
        tag = ' [detected]' if name in detected else ''
        print(f'  {idx:2d}. {name:10s} ({cls}){tag} → {target_for(name, project, scope)}')
    raw = input('Select platforms (comma-separated numbers/names, "detected", or "all"): ').strip()
    if not raw or raw.lower() == 'detected':
        return [n for n in names if n in detected]
    if raw.lower() == 'all':
        return names
    chosen = []
    for token in raw.split(','):
        tok = token.strip().lower()
        if not tok:
            continue
        if tok.isdigit():
            i = int(tok)
            if not (1 <= i <= len(names)):
                raise ValueError(f'Selection out of range: {tok}')
            chosen.append(names[i - 1])
        elif tok in TARGETS:
            chosen.append(tok)
        else:
            raise ValueError(f'Unsupported platform: {tok}')
    return list(dict.fromkeys(chosen))


def main(argv=None):
    parser = argparse.ArgumentParser(description='DeepCloner universal installer / doctor (offline; stdlib only)')
    parser.add_argument(
        'action',
        nargs='?',
        choices=['install', 'doctor', 'detect', 'uninstall', 'rollback', 'version', 'export'],
        default='install',
    )
    parser.add_argument('--platform', default='detect', help='detect | all | codex,claude,gemini,cursor,copilot,grok,opencode,cline,windsurf,amp,qoder,antigravity')
    parser.add_argument('--scope', choices=['project', 'user'], default='project')
    parser.add_argument('--project', default='.', help='Project root (default current directory)')
    parser.add_argument('--out', default='dist', help='Output directory for export action')
    parser.add_argument('--force', action='store_true', help='Backup and replace existing DeepCloner skill directories')
    parser.add_argument('--dry-run', action='store_true', help='Print actions without writes')
    parser.add_argument('--interactive', action='store_true', help='Interactively select target platforms')
    parser.add_argument('--version', action='store_true', help='Print installer and skill version and exit')
    args = parser.parse_args(argv)
    project = Path(args.project).expanduser().resolve()
    source = Path(__file__).resolve().parent
    try:
        if args.version or args.action == 'version':
            return show_version(project, args.scope)
        if args.action == 'detect':
            found = detect_agents(project, args.scope)
            print('Detected (heuristic): ' + (', '.join(found) if found else 'none'))
            print('If missing, choose --platform explicitly; browser/IDE detection is not guaranteed.')
            return 0
        if args.interactive:
            selected = prompt_interactive_selection(project, args.scope)
        else:
            selected = resolve_selection(args, project)
        if not selected:
            print('No supported agents detected. Install explicitly with --platform codex or --platform all.')
            return 2
        if args.action == 'export':
            export_packages(selected, Path(args.out).expanduser().resolve(), source)
            return 0
        plan = build_plan(selected, project, args.scope)
        if args.action == 'doctor':
            return doctor(plan)
        if args.action == 'uninstall':
            uninstall_plan(plan, args.dry_run)
            return 0
        if args.action == 'rollback':
            rollback_plan(plan, args.dry_run)
            return 0
        install_plan(plan, source, args.force, args.dry_run)
        if not args.dry_run:
            print('Installed. Restart agent/session and verify skill discovery in its UI.')
            print('Codex often uses $deepcloner; invocation differs by host.')
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print('ERROR: ' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
