"""No connection, installer execution or production signing key is needed."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import app_update as app
from catalog import PanelError


class Updates(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.commands = []
        self.worker = app.AppUpdate(self.directory, self.commands.append)
        self.key = Ed25519PrivateKey.generate()
        self.enterContext(patch.object(app, 'PUBLIC_KEY', self.key.public_key().public_bytes_raw().hex()))
        self.enterContext(patch.object(app, 'VERSION', '0.9.0'))
        self.payload = b'not an executable'
        self.info = {'version': '0.10.0', 'size': len(self.payload), 'notes': '更新',
                     'sha256': hashlib.sha256(self.payload).hexdigest()}

    def manifest(self):
        signature = self.key.sign(app.signed_bytes(self.info))
        return json.dumps(dict(self.info, signature=base64.b64encode(signature).decode())).encode()

    def response(self, url, body=b''):
        response = requests.Response()
        response.status_code = 200
        response.url = url
        response._content = body
        response._content_consumed = True
        return response

    def test_version_and_missing_release(self):
        client = MagicMock()
        for target in ['0.8.99', '0.9.0']:
            client.get.return_value = self.response(app.RELEASES + '/tag/v' + target)
            self.assertEqual(app.latest(client), {'version': target})
        client.get.return_value = self.response(app.RELEASES)
        self.assertIsNone(app.latest(client))
        for path in ('/tag/v0.10.1-rc.1', '/tag/v1.2', '/tag/v1.2.3/other'):
            client.get.return_value = self.response(app.RELEASES + path)
            with self.assertRaises(PanelError):
                app.latest(client)

    def test_prevents_invalid_download_redirects(self):
        client = MagicMock()
        for location in ('http://github.com/x', 'https://github.com.invalid/x',
                         'https://github.com@other.invalid/z', 'https://127.0.0.1/'):
            client.get.return_value = self.response(app.RELEASES)
            client.get.return_value.status_code = 302
            client.get.return_value.headers['Location'] = location
            with self.assertRaises(PanelError):
                app.latest(client)

    def test_invalid_signature_manifest_tag_size_and_changes(self):
        raw = self.manifest()
        self.assertEqual(app.verify_manifest(raw, '0.10.0'), self.info)
        for bad in (raw.replace(b'0.10.0', b'0.11.0'), raw.replace(b'sha256', b'file'),
                    raw.replace(b'17', b'18', 1), b'[]', b'{'):
            with self.assertRaises(PanelError):
                app.verify_manifest(bad, '0.10.0')
        with self.assertRaises(PanelError):
            app.verify_manifest(raw, '0.11.0')
        self.info['size'] = app.MAX_INSTALLER + 1
        with self.assertRaises(PanelError):
            app.verify_manifest(self.manifest(), '0.10.0')

    def test_download_only_accepts_verified_bytes(self):
        client = MagicMock()
        for content in (self.payload[:-1], self.payload + b'!', b'x' * len(self.payload)):
            client.get.return_value = self.response(app.RELEASES, content)
            with self.assertRaises(PanelError):
                app.download(client, self.info, self.worker.package, lambda n: None)
            self.assertFalse(self.worker.package.exists())
            self.assertFalse(self.worker.package.with_suffix('.part').exists())

    def test_background_update_is_staged_until_exit_or_restart(self):
        with patch.object(app, 'session') as session:
            client = session.return_value.__enter__.return_value
            client.get.side_effect = [self.response(app.RELEASES + '/tag/v0.10.0'),
                                      self.response(app.RELEASES, self.manifest()),
                                      self.response(app.RELEASES, self.payload)]
            self.worker.run(automatic=True, download_only=False)
        self.assertEqual(self.worker.snapshot()['phase'], 'ready')
        self.assertEqual(self.commands, ['ready 0.10.0 ' + self.info['sha256']])
        self.worker.handle({'action': 'install'})
        self.assertEqual(self.commands[-1], 'restart')
        with self.assertRaises(PanelError):
            self.worker.handle({'action': 'install'})

    def test_manual_check_then_file_changed_on_disk(self):
        with patch.object(app, 'latest', return_value=self.info), patch.object(app, 'session'):
            self.worker.run(False, False)
            self.assertEqual(self.worker.snapshot()['phase'], 'available')
            self.assertFalse(self.commands)
            self.worker.package.write_bytes(self.payload)
            self.worker.run(False, True)
            self.worker.package.write_bytes(b'changed after download')
            self.worker.handle({'action': 'install'})
            self.assertEqual(self.commands[-1], 'cancel')
            self.assertEqual(self.worker.snapshot()['phase'], 'available')
            self.assertNotIn('restart', self.commands)

    def test_automatic_opt_out_persists_and_cancels_staging(self):
        self.worker.update(phase='ready')
        self.worker.handle({'action': 'automatic', 'enabled': False})
        self.assertEqual(self.commands, ['cancel'])
        next_launch = app.AppUpdate(self.directory, self.commands.append)
        self.assertFalse(next_launch.snapshot()['automatic'])
        stop = MagicMock()
        stop.wait.side_effect = [False, True]
        with patch.object(next_launch, 'start') as start:
            next_launch.schedule(stop)
            start.assert_not_called()

    def test_offline_is_not_reported_as_up_to_date(self):
        with patch.object(app, 'latest', side_effect=requests.Timeout()), patch.object(app, 'session'):
            self.worker.run(False, False)
        self.assertEqual(self.worker.snapshot()['phase'], 'error')
        self.assertFalse(self.commands)

    def test_install_result_uses_running_version(self):
        self.worker.attempted.write_text('0.10.0', encoding='utf8')
        self.assertEqual(app.AppUpdate(self.directory, self.commands.append).snapshot()['phase'], 'error')
        with patch.object(app, 'VERSION', '0.10.0'):
            self.assertEqual(app.AppUpdate(self.directory, self.commands.append).snapshot()['phase'], 'installed')
        self.assertFalse(self.worker.attempted.exists())
