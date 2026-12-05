"""Tests for v1.6.0 distribution pipeline, registry, and package validation."""
import importlib.util
import json
import shutil
from pathlib import Path
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


builder = _load('build_distributions', 'scripts/build_distributions.py')
validator = _load('validate_packages', 'scripts/validate_packages.py')


class DistributionPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name).resolve()

    def test_registry_has_12_platforms_and_valid_classifications(self):
        reg = builder.load_registry(ROOT / 'adapters' / 'registry.json')
        expected = {
            'codex', 'claude', 'gemini', 'opencode', 'cursor',
            'copilot', 'cline', 'windsurf', 'qoder', 'amp', 'grok',
            'antigravity',
        }
        self.assertEqual(set(reg['platforms'].keys()), expected)
        allowed = {'native_plugin', 'extension', 'agent_skill', 'experimental_adapter'}
        for plat, meta in reg['platforms'].items():
            self.assertIn(meta['classification'], allowed, plat)
            self.assertEqual(meta['live_discovery'], 'NOT_TESTED', plat)
        ag = reg['platforms']['antigravity']
        self.assertEqual(ag['classification'], 'agent_skill')
        self.assertEqual(ag['skill_dir'], '.agent/skills/deepcloner')
        self.assertEqual(ag['user_skill_dir'], '.gemini/antigravity/skills/deepcloner')

    def test_build_and_validate_all_distributions(self):
        manifest = builder.build_all(self.out, ROOT)
        self.assertEqual(len(manifest['artifacts']), 18)
        sums = validator.generate_checksums(self.out)
        self.assertTrue(sums.is_file())

        report = validator.validate_all(self.out, ROOT, verify_sums=True)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(len(report['checked_archives']), 18)
        for plat, status in report['discovery_status'].items():
            self.assertEqual(status['live_discovery'], 'NOT_TESTED', plat)

        sbom_path = self.out / 'sbom.cdx.json'
        self.assertTrue(sbom_path.is_file())
        sbom = json.loads(sbom_path.read_text(encoding='utf-8'))
        self.assertEqual(sbom['bomFormat'], 'CycloneDX')
        self.assertEqual(sbom['specVersion'], '1.5')
        self.assertEqual(sbom['metadata']['component']['version'], manifest['version'])
        hashed_components = [c for c in sbom['components'] if 'hashes' in c]
        self.assertEqual(len(hashed_components), 18)
        for comp in hashed_components:
            self.assertEqual(comp['hashes'][0]['alg'], 'SHA-256')
            self.assertEqual(len(comp['hashes'][0]['content']), 64)

        rel_manifest_path = self.out / 'RELEASE_MANIFEST.json'
        self.assertTrue(rel_manifest_path.is_file())
        rel_manifest = json.loads(rel_manifest_path.read_text(encoding='utf-8'))
        self.assertEqual(rel_manifest['version'], manifest['version'])
        self.assertEqual(rel_manifest['sbom_path'], 'sbom.cdx.json')
        self.assertEqual(rel_manifest['checksums_path'], 'SHA256SUMS.txt')
        self.assertEqual(len(rel_manifest['archives']), 18)
        self.assertEqual(sum(rel_manifest['classifications'].values()), 18)

        with zipfile.ZipFile(self.out / 'deepcloner-codex-plugin.zip', 'r') as zf:
            names = set(zf.namelist())
            pm = json.loads(zf.read('.codex-plugin/plugin.json').decode('utf-8'))
            self.assertEqual(pm['author']['name'], 'InvisionCode')
            self.assertEqual(pm['skills'], './skills/')
            self.assertNotIn('classification', pm)
            self.assertNotIn('live_discovery', pm)
            iface = pm['interface']
            self.assertEqual(iface['displayName'], 'DeepCloner')
            self.assertLessEqual(len(iface['shortDescription']), 30)
            self.assertEqual(iface['developerName'], 'InvisionCode')
            self.assertEqual(iface['category'], 'Developer Tools')
            self.assertTrue(len(iface['capabilities']) > 0)
            self.assertEqual(iface['websiteURL'], 'https://github.com/invisioncode/deepcloner')
            self.assertIn('skills/deepcloner/SKILL.md', names)
            for field in ('composerIcon', 'logo'):
                self.assertIn(iface[field][2:], names)
            self.assertEqual(validator.validate_codex_branding_assets(pm, zf, 'test ZIP'), [])
            self.assertEqual(validator.validate_codex_plugin_manifest(pm, manifest['version'], names), [])

        with zipfile.ZipFile(self.out / 'deepcloner-grok-adapter.zip', 'r') as zf:
            self.assertIn('.grok/skills/deepcloner/SKILL.md', zf.namelist())
            self.assertIn('adapters/grok.md', zf.namelist())

        with zipfile.ZipFile(self.out / 'deepcloner-antigravity-skill.zip', 'r') as zf:
            self.assertIn('.agent/skills/deepcloner/SKILL.md', zf.namelist())

    def test_validate_detects_checksum_tampering(self):
        builder.build_all(self.out, ROOT)
        validator.generate_checksums(self.out)
        target = self.out / 'deepcloner-opencode-skill.zip'
        with zipfile.ZipFile(target, 'a') as zf:
            zf.writestr('tamper.txt', 'modified')
        report = validator.validate_all(self.out, ROOT, verify_sums=True)
        self.assertFalse(report['ok'])
        self.assertTrue(any('Checksum mismatch' in e for e in report['errors']))

    def test_validate_detects_unsafe_path_and_secret(self):
        bad_zip = self.out / 'bad.zip'
        with zipfile.ZipFile(bad_zip, 'w') as zf:
            zf.writestr('../evil.txt', 'oops')
            zf.writestr('leaked.txt', 'aws_key=' + 'AKIA' + 'IOSFODNN7EXAMPLE')
        with zipfile.ZipFile(bad_zip, 'r') as zf:
            errs = validator._validate_archive_paths_and_secrets(zf, 'bad.zip')
        self.assertTrue(any('path traversal' in e for e in errs))
        self.assertTrue(any('aws_access_key' in e for e in errs))

    def test_project_version_consistency(self):
        expected = builder.load_registry(ROOT / 'adapters' / 'registry.json')['version']
        fake_root = self.out / 'project_version_repo'
        (fake_root / 'extension').mkdir(parents=True)
        (fake_root / 'adapters').mkdir()
        for name in ('universal_installer.py', 'extension/manifest.json',
                     'adapters/registry.json', 'CHANGELOG.md', 'COMPATIBILITY_MATRIX.md'):
            shutil.copyfile(ROOT / name, fake_root / name)

        project = fake_root / 'pyproject.toml'
        shutil.copyfile(ROOT / 'pyproject.toml', project)
        self.assertEqual(validator._validate_version_consistency(fake_root, expected), [])

        for label, content in (
            ('mismatch', '[project]\nversion = "1.5.4"\n'),
            ('missing version', '[project]\nname = "deepcloner"\n'),
            ('invalid TOML', '[project\n'),
            ('missing file', None),
        ):
            with self.subTest(label=label):
                if content is None:
                    project.unlink()
                else:
                    project.write_text(content, encoding='utf-8')
                errors = validator._validate_version_consistency(fake_root, expected)
                self.assertEqual(len(errors), 1, errors)
                self.assertIn('pyproject.toml', errors[0])

    def test_version_consistency_rejects_mismatched_metadata(self):
        expected = builder.load_registry(ROOT / 'adapters' / 'registry.json')['version']
        self.assertEqual(expected, '1.6.1')
        self.assertEqual(validator._validate_version_consistency(ROOT, expected), [])
        fake_root = self.out / 'fake_repo'
        fake_root.mkdir(parents=True)
        (fake_root / 'extension').mkdir()
        (fake_root / 'pyproject.toml').write_text('[project]\nversion = "1.6.1"\n', encoding='utf-8')
        (fake_root / 'universal_installer.py').write_text("VERSION = '1.6.1'\nSKILL_VERSION = '1.6.0'\n", encoding='utf-8')
        (fake_root / 'extension' / 'manifest.json').write_text(json.dumps({'version': '1.6.0'}), encoding='utf-8')
        (fake_root / 'CHANGELOG.md').write_text('## [1.6.0]\n', encoding='utf-8')
        (fake_root / 'COMPATIBILITY_MATRIX.md').write_text('# DeepCloner v1.6.0 Compatibility Matrix\n', encoding='utf-8')

        errs = validator._validate_version_consistency(fake_root, expected)
        joined = '\n'.join(errs)
        self.assertIn('SKILL_VERSION', joined)
        self.assertIn('extension/manifest.json', joined)
        self.assertIn('CHANGELOG.md', joined)
        self.assertIn('COMPATIBILITY_MATRIX.md', joined)

    def test_codex_manifest_validation_rejects_invalid_interface_author_category_lengths_and_paths(self):
        valid = builder._plugin_manifest('codex', {'classification': 'native_plugin'}, '1.6.1')
        names = {'skills/deepcloner/SKILL.md', 'assets/deepcloner.svg'}
        self.assertEqual(validator.validate_codex_plugin_manifest(valid, '1.6.1', names), [])

        # Missing interface object
        no_iface = {k: v for k, v in valid.items() if k != 'interface'}
        self.assertTrue(any('interface object is required' in e for e in validator.validate_codex_plugin_manifest(no_iface, '1.6.1', names)))

        # Unrecognized root field, wrong author type, bad skills path
        bad_root = {**valid, 'classification': 'native_plugin', 'author': 'InvisionCode', 'skills': '../skills'}
        errs_root = '\n'.join(validator.validate_codex_plugin_manifest(bad_root, '1.6.1', names))
        self.assertIn('unrecognized root properties', errs_root)
        self.assertIn('author must be an object', errs_root)
        self.assertIn('skills must be a valid relative path', errs_root)

        # Unsupported category, oversized displayName/shortDescription, empty capability
        bad_iface = json.loads(json.dumps(valid))
        bad_iface['interface']['displayName'] = 'X' * 31
        bad_iface['interface']['shortDescription'] = 'Y' * 31
        bad_iface['interface']['category'] = 'Unsupported Category'
        bad_iface['interface']['capabilities'] = ['']
        errs_iface = '\n'.join(validator.validate_codex_plugin_manifest(bad_iface, '1.6.1', names))
        self.assertIn('displayName exceeds 30 chars', errs_iface)
        self.assertIn('shortDescription exceeds 30 chars', errs_iface)
        self.assertIn('not a supported category', errs_iface)
        self.assertIn('capabilities[0] must be a non-empty string', errs_iface)

    def test_codex_branding_paths_and_actual_image_content(self):
        valid = builder._plugin_manifest('codex', {'classification': 'native_plugin'}, '1.6.1')
        names = {'skills/deepcloner/SKILL.md', 'assets/deepcloner.svg'}
        for field in ('composerIcon', 'logo'):
            for value in (None, '', '../logo.svg', './assets/../logo.svg', './C:/logo.svg',
                          './assets/missing.svg', './assets/logo.gif', './assets/logo.svg '):
                with self.subTest(field=field, value=value):
                    bad = json.loads(json.dumps(valid))
                    if value is None:
                        del bad['interface'][field]
                    else:
                        bad['interface'][field] = value
                    self.assertTrue(any(field in e for e in
                                        validator.validate_codex_plugin_manifest(bad, '1.6.1', names)))

        def check_image(payload, filename='assets/deepcloner.svg'):
            pm = json.loads(json.dumps(valid))
            for field in ('composerIcon', 'logo'):
                pm['interface'][field] = './' + filename
            path = self.out / 'branding-test.zip'
            with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(filename, payload)
            with zipfile.ZipFile(path) as zf:
                return validator.validate_codex_branding_assets(pm, zf, 'test ZIP')

        good = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64"/></svg>'
        self.assertEqual(check_image(good), [])
        for payload in (
            b'not an image',
            b'<svg viewBox="0 0 64 32"/>',
            b'<svg width="24" height="24"/>',
            b'<svg viewBox="0 0 inf inf"/>',
            b'<svg width="64px" height="64px"/>',
            b'<!DOCTYPE svg [<!ENTITY x "bad">]><svg viewBox="0 0 64 64">&x;</svg>',
            b' ' * (5 * 1024 * 1024 + 1),
        ):
            self.assertTrue(check_image(payload))
        self.assertTrue(check_image(good, 'assets/deepcloner.png'))

    def test_installer_upgrade_to_latest_preserves_backup(self):
        import subprocess
        import sys
        proj = self.out / 'upgrade_proj'
        old_skill = proj / '.agents' / 'skills' / 'deepcloner'
        old_skill.mkdir(parents=True)
        (old_skill / 'SKILL.md').write_text('---\nname: deepcloner\n---\nold\n', encoding='utf-8')
        (old_skill / '.deepcloner-install.json').write_text(
            json.dumps({'tool': 'deepcloner-universal-installer', 'installer_version': '1.6.0', 'skill_version': '1.6.0'}),
            encoding='utf-8',
        )
        proc = subprocess.run(
            [sys.executable, str(ROOT / 'universal_installer.py'), 'install', '--platform', 'codex', '--scope', 'project', '--project', str(proj), '--force'],
            capture_output=True, text=True, check=True,
        )
        self.assertIn('BACKUP retained', proc.stdout)
        marker = json.loads((old_skill / '.deepcloner-install.json').read_text(encoding='utf-8'))
        self.assertEqual(marker['installer_version'], '1.6.1')
        self.assertEqual(marker['skill_version'], '1.6.1')
        doc = subprocess.run(
            [sys.executable, str(ROOT / 'universal_installer.py'), 'doctor', '--platform', 'codex', '--scope', 'project', '--project', str(proj)],
            capture_output=True, text=True, check=True,
        )
        self.assertIn('v1.6.1', doc.stdout)


if __name__ == '__main__':
    unittest.main()
