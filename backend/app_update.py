"""Signed Windows updates from the official GitHub Releases channel."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import urljoin, urlsplit

import requests
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from catalog import PanelError

VERSION = '0.9.10'
REPOSITORY = 'https://github.com/oooing/node-quality'
RELEASES = REPOSITORY + '/releases'
MANIFEST = 'Yunjian-update.json'
PUBLIC_KEY = '27474dcb48e1bdbc1c59cb8c30028f2581a37ae4efe8d04d56fe64cb584d1f4b'
MAX_INSTALLER = 256 * 1024 * 1024
HOSTS = {'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'}
VERSION_PATTERN = r'(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}'
CHECK_INTERVAL = 24 * 60 * 60


def filename(version):
    return f'Yunjian_{version}_x64-setup.exe'


def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(VERSION_PATTERN, value):
        raise PanelError('GitHub 发布版本号无效。')
    return tuple(map(int, value.split('.')))


def signed_bytes(info):
    body = json.dumps(info, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return b'oooing/node-quality:windows-x64:v1\n' + body.encode('utf8')


def verify_manifest(raw, version):
    version_tuple(version)
    try:
        info = json.loads(raw)
        if not isinstance(info, dict) or set(info) != {'version', 'notes', 'size', 'sha256', 'signature'}:
            raise ValueError()
        signature = base64.b64decode(info.pop('signature'), validate=True)
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY))
        key.verify(signature, signed_bytes(info))
        if (info['version'] != version or type(info['size']) is not int
                or not 0 < info['size'] <= MAX_INSTALLER
                or not re.fullmatch('[0-9a-f]{64}', info['sha256'])
                or not isinstance(info['notes'], str) or len(info['notes']) > 8000):
            raise ValueError()
        return info
    except (ValueError, TypeError, RecursionError, InvalidSignature) as exc:
        raise PanelError('更新清单或发布签名无效，已阻止安装。') from exc


def session():
    client = requests.Session()
    # Use the user's normal network path without forwarding credentials from .netrc.
    client.trust_env = False
    client.proxies.update(requests.utils.get_environ_proxies(REPOSITORY))
    client.headers.update({'User-Agent': 'Yunjian/' + VERSION, 'Accept-Encoding': 'identity'})
    return client


def get(client, url):
    for _ in range(6):
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.netloc not in HOSTS:
            raise PanelError('更新地址不属于 GitHub，已停止下载。')
        response = client.get(url, stream=True, timeout=(8, 20), allow_redirects=False)
        if response.status_code == 200:
            return response
        with response:
            if response.is_redirect:
                url = urljoin(url, response.headers['Location'])
            elif response.status_code == 404:
                raise PanelError('此版本缺少更新文件，请查看 GitHub 发布页。')
            else:
                response.raise_for_status()
                raise PanelError('GitHub 返回了不完整的更新文件。')
    raise PanelError('GitHub 下载地址跳转过多，请稍后重试。')


def latest(client):
    # /releases/latest chooses a published stable tag and works without API quota.
    with get(client, RELEASES + '/latest') as response:
        url = response.url.rstrip('/')
        if url == RELEASES:
            return None
        prefix = RELEASES + '/tag/v'
        if not url.startswith(prefix):
            raise PanelError('无法识别 GitHub 的正式发布版本。')
        version = url[len(prefix):]
        if version_tuple(version) <= version_tuple(VERSION):
            return {'version': version}
    with get(client, f'{RELEASES}/download/v{version}/{MANIFEST}') as response:
        raw = bytearray()
        for block in response.iter_content(8192):
            raw.extend(block)
            if len(raw) > 65536:
                raise PanelError('更新清单过大，已停止下载。')
    return verify_manifest(raw, version)


def matches(path, info):
    if not path.is_file() or path.stat().st_size != info['size']:
        return False
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest() == info['sha256']


def download(client, info, destination, progress):
    if matches(destination, info):
        return
    version = info['version']
    url = f'{RELEASES}/download/v{version}/{filename(version)}'
    partial = destination.with_suffix('.part')
    digest = hashlib.sha256()
    count = 0
    deadline = time.monotonic() + 600
    try:
        with get(client, url) as response, partial.open('wb') as stream:
            for block in response.iter_content(128 * 1024):
                count += len(block)
                if count > info['size'] or time.monotonic() > deadline:
                    raise PanelError('更新包大小异常或下载超时，请重试。')
                stream.write(block)
                digest.update(block)
                progress(count)
        if count != info['size'] or digest.hexdigest() != info['sha256']:
            raise PanelError('更新包校验失败，已停止安装。请重新下载。')
        partial.replace(destination)
    finally:
        partial.unlink(missing_ok=True)


class AppUpdate:
    """One background worker. Only the desktop can launch a verified installer."""

    def __init__(self, directory, send):
        self.directory = Path(directory) / 'updates'
        self.package = self.directory / 'setup.exe'
        self.opt_out = self.directory / 'manual'
        self.attempted = self.directory / 'attempted'
        self.send = send
        self.lock = threading.RLock()
        self.info = None
        self.status = {'automatic': not self.opt_out.exists(), 'phase': 'idle'}
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.attempted.is_file():
            previous = self.attempted.read_text(encoding='utf8', errors='replace').strip()
            if previous == VERSION:
                self.status['phase'] = 'installed'
                self.package.unlink(missing_ok=True)
                self.attempted.unlink()
            elif re.fullmatch(VERSION_PATTERN, previous) and version_tuple(previous) > version_tuple(VERSION):
                self.status.update(phase='error', error='上次安装未完成，当前版本仍可使用。请重新检查。')
            else:
                self.attempted.unlink()

    def snapshot(self):
        with self.lock:
            return self.status.copy()

    def schedule(self, stop):
        while not stop.wait(8):
            with self.lock:
                if self.status['automatic'] and self.status['phase'] not in ('ready', 'installing', 'error'):
                    self.start(automatic=True)
            if stop.wait(CHECK_INTERVAL - 8):
                return
            with self.lock:
                if self.status['phase'] == 'error' and not self.attempted.exists():
                    self.status['phase'] = 'idle'

    def handle(self, data):
        action = data.get('action')
        with self.lock:
            if self.status['phase'] in ('checking', 'downloading', 'installing'):
                raise PanelError('更新任务正在进行。')
            if action == 'automatic' and type(data.get('enabled')) is bool:
                if data['enabled']:
                    self.opt_out.unlink(missing_ok=True)
                else:
                    self.opt_out.touch()
                    if self.status['phase'] == 'ready':
                        self.send('cancel')
                        self.status.update(phase='available', downloaded=0)
                self.status['automatic'] = data['enabled']
                if data['enabled'] and self.status['phase'] != 'ready':
                    self.start(automatic=True)
            elif action == 'check' and self.status['phase'] != 'ready':
                self.start()
            elif action == 'download' and self.status['phase'] == 'available':
                self.start(download_only=True)
            elif action == 'install' and self.status['phase'] == 'ready':
                if not self.info or not matches(self.package, self.info):
                    self.send('cancel')
                    self.status.update(phase='available', error='更新包已变化，请重新下载。')
                else:
                    self.send('restart')
                    self.status.update(phase='installing')
            else:
                raise PanelError('更新状态已变化，请稍后再试。')
            return self.snapshot()

    def start(self, *, automatic=False, download_only=False):
        if self.status['phase'] in ('checking', 'downloading', 'ready', 'installing'):
            return
        if download_only:
            self.status.update(phase='downloading', downloaded=0, error='')
        else:
            self.info = None
            self.status = {'phase': 'checking', 'automatic': self.status['automatic']}
        threading.Thread(target=self.run, args=(automatic, download_only),
                         name='app-update', daemon=True).start()

    def update(self, **fields):
        with self.lock:
            self.status.update(fields)

    def run(self, automatic, download_only):
        try:
            with session() as client:
                if not download_only:
                    # Delay retries on transient network failures during login.
                    for delay in ((0, 10, 30, 60) if automatic else (0,)):
                        if delay:
                            time.sleep(delay)
                        try:
                            self.info = latest(client)
                            break
                        except requests.RequestException:
                            if not automatic or delay == 60:
                                raise
                    self.update(checked=int(time.time()))
                    if not self.info:
                        self.update(phase='unpublished')
                        return
                    self.update(version=self.info['version'])
                    if version_tuple(self.info['version']) <= version_tuple(VERSION):
                        self.update(phase='current')
                        return
                    self.update(notes=self.info['notes'], size=self.info['size'])
                    if not automatic:
                        self.update(phase='available')
                        return
                self.update(phase='downloading', downloaded=0)
                download(client, self.info, self.package, lambda n: self.update(downloaded=n))
                self.send(f"ready {self.info['version']} {self.info['sha256']}")
                self.update(phase='ready', downloaded=self.info['size'])
        except PanelError as error:
            self.fail(str(error))
        except requests.RequestException:
            self.fail('暂时无法连接 GitHub，请检查网络后重试。')
        except OSError:
            self.fail('无法保存更新，请检查磁盘空间和目录权限。')
        except Exception:
            self.fail('更新未完成，请稍后重试。')

    def fail(self, message):
        with self.lock:
            phase = 'available' if self.status['phase'] == 'downloading' else 'error'
            self.status.update(phase=phase, error=message)
