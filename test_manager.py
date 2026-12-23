import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import manager


class ManagerTests(unittest.TestCase):
    def test_bridge_replacement_and_unknown_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bridge = root / 'scripts' / 'repatch-after-update.ps1'
            bridge.parent.mkdir()
            bridge.write_bytes(b'other version')
            self.assertFalse(manager.install_update_fix(root))
            self.assertEqual(bridge.read_bytes(), b'other version')
            with patch('manager.ORIGINAL_BRIDGE', manager.sha256(bridge)):
                self.assertTrue(manager.install_update_fix(root))
            self.assertEqual(bridge.read_bytes(), manager.UPDATE_BRIDGE.read_bytes())
            self.assertTrue(manager.install_update_fix(root))

    def test_custom_install_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'custom drive' / 'Antigravity IDE'
            launcher = root / 'bin' / 'antigravity-ide.cmd'
            launcher.parent.mkdir(parents=True)
            launcher.touch()
            with patch.dict('os.environ', {'LOCALAPPDATA': str(Path(tmp) / 'another user')}), \
                    patch('manager.shutil.which', return_value=str(launcher)):
                self.assertEqual(manager.detect_install('ide'), root)
            self.assertTrue(manager.valid_install(root, 'ide'))
            self.assertFalse(manager.valid_install(root, 'desktop'))

    def test_locale_preserves_jsonc(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'argv.json'
            original = '{\n // "locale": "ja"\n "other": {"locale": "en"},\n "locale": "en",\n}\n'
            path.write_text(original, encoding='utf-8')
            manager.set_ide_locale(path, 'ko')
            self.assertEqual(path.read_text(encoding='utf-8'), original.replace(' "locale": "en",', ' "locale": "ko",'))
            self.assertEqual(path.with_name('argv.json.agy-ko.bak').read_text(encoding='utf-8'), original)
            path.write_text('{ // 보존\n}', encoding='utf-8')
            manager.set_ide_locale(path, 'ko')
            self.assertIn('"locale": "ko"', path.read_text(encoding='utf-8'))

    def test_asset_selection_and_digest(self):
        name = 'antigravity-ide-language-pack-ko-1.0.4.vsix'
        payload = b'language-pack-fixture'
        asset = {'name': name, 'digest': 'sha256:' + hashlib.sha256(payload).hexdigest(),
                 'browser_download_url': f'https://github.com/{manager.IDE_REPO}/releases/download/v1/{name}'}
        self.assertEqual(manager.select_asset({'assets': [asset]}, manager.IDE_REPO), asset)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / name
            path.write_bytes(payload)
            manager.verify_asset(path, asset)
            path.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                manager.verify_asset(path, asset)
        with self.assertRaises(ValueError):
            manager.select_asset({'assets': [dict(asset, digest=None)]}, manager.IDE_REPO)

    def test_zip_path_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / 'test.zip'
            with zipfile.ZipFile(archive, 'w') as file:
                file.writestr('../outside.txt', 'bad')
            with self.assertRaises(ValueError):
                manager.unpack_zip(archive, root / 'install')
            self.assertFalse((root / 'outside.txt').exists())

    def test_single_app_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ide = root / 'IDE'
            desktop = root / 'desktop'
            (ide / 'bin').mkdir(parents=True)
            (ide / 'bin' / 'antigravity-ide.cmd').touch()
            with patch('manager.ide_command', side_effect=[manager.EXTENSION + '@1.0.4', '1.107.0']):
                result = manager.snapshot(ide, desktop)
                self.assertTrue(result['ide_pack'])
                self.assertIsNone(result['desktop_version'])
            (desktop / 'resources').mkdir(parents=True)
            (desktop / 'Antigravity.exe').touch()
            (desktop / 'resources' / 'app.asar').touch()
            with patch('manager.desktop_info', return_value=('2.42.0', '1.4.6', 'ko')), \
                    patch('manager.desktop_task', return_value=True):
                result = manager.snapshot(root / 'missing', desktop)
                self.assertIsNone(result['ide_version'])
                self.assertEqual(result['desktop_locale'], 'ko')
            with self.assertRaises(FileNotFoundError):
                manager.snapshot(root, root)

    def test_simulated_update_report(self):
        before = dict(ide_version='1', ide_pack='ko@1', desktop_version='1',
                      desktop_pack='1', desktop_locale='ko', desktop_asar_sha256='old', desktop_recovery_task=True)
        after = dict(before, ide_version='2', desktop_version='2', desktop_asar_sha256='new')
        self.assertTrue(all(manager.compare_snapshots(before, after).values()))
        after['ide_pack'] = None
        after['desktop_recovery_task'] = False
        result = manager.compare_snapshots(before, after)
        self.assertFalse(result['IDE 언어팩 확인'])
        self.assertFalse(result['자동 복구 작업 등록 확인'])


if __name__ == '__main__':
    unittest.main()
