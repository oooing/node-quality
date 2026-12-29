"""Prepare a signed Windows release locally. Never publish or package the signing key."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

import win32api
import win32crypt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
KEY = Path(os.environ['LOCALAPPDATA']) / 'YunjianReleaseSigning' / 'updates.ed25519.dpapi'


def private_key():
    if not KEY.is_file():
        raise SystemExit('No release key for this Windows user. Signing was skipped.')
    _, secret = win32crypt.CryptUnprotectData(KEY.read_bytes(), None, None, None, 1)
    return Ed25519PrivateKey.from_private_bytes(secret)


def init_key():
    KEY.parent.mkdir(parents=True, exist_ok=True)
    if not KEY.exists():
        raw = Ed25519PrivateKey.generate().private_bytes_raw()
        protected = win32crypt.CryptProtectData(raw, 'Yunjian release signing', None, None, None, 1)
        with KEY.open('xb') as f:
            f.write(protected)
    print('Public key:', private_key().public_key().public_bytes_raw().hex())


def prepare():
    sys.path.insert(0, str(ROOT / 'backend'))
    import app_update
    version = json.loads((ROOT / 'src-tauri/tauri.conf.json').read_text(encoding='utf8'))['version']
    key = private_key()
    if key.public_key().public_bytes_raw().hex() != app_update.PUBLIC_KEY:
        raise SystemExit('This key does not match the public key in the client.')
    setup = ROOT / 'product' / f'云鉴_{version}_x64-setup.exe'
    version_info = win32api.GetFileVersionInfo(str(setup), '\\')
    hi, lo = version_info['ProductVersionMS'], version_info['ProductVersionLS']
    if f'{hi >> 16}.{hi & 65535}.{lo >> 16}' != version or version != app_update.VERSION:
        raise SystemExit('Installer and source versions differ.')
    output = ROOT / 'product' / 'releases' / f'v{version}'
    output.mkdir(parents=True, exist_ok=True)
    installer = output / app_update.filename(version)
    shutil.copyfile(setup, installer)
    with installer.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    changes = (ROOT / 'CHANGELOG.md').read_text(encoding='utf8')
    notes = changes.split(f'## {version}\n', 1)[1].split('\n## ', 1)[0].strip()
    info = {'version': version, 'size': installer.stat().st_size, 'sha256': digest, 'notes': notes}
    signature = key.sign(app_update.signed_bytes(info))
    info['signature'] = base64.b64encode(signature).decode('ascii')
    manifest = output / app_update.MANIFEST
    manifest.write_text(json.dumps(info, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    app_update.verify_manifest(manifest.read_bytes(), version)
    (output / 'SHA256SUMS.txt').write_text(f'{digest}  {installer.name}\n', encoding='ascii')
    print('Verified release assets:', output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--init-key', action='store_true', help='Create once per project, or show the current public key.')
    if parser.parse_args().init_key:
        init_key()
    else:
        prepare()
