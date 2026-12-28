"""Local, per-Verge version history. Never archive subscription credentials or whole profiles."""
import base64
from datetime import datetime
import hashlib
import json
from uuid import uuid4

from catalog import PanelError, digest


class Versions:
    def __init__(self, directory, target, replace):
        self.path = directory / ('clash-versions-' + digest(target['source_root'])[:24] + '.json')
        self.replace = replace
        if self.path.is_symlink():
            raise PanelError('版本文件路径异常。')
        self.raw = self.path.read_bytes() if self.path.exists() else None
        self.data = json.loads(self.raw) if self.raw is not None else {
            'versions': [], 'scripts': {}, 'default': None, 'firstWrite': False
        }
        self.entries = self.data['versions']

    def write(self):
        content = json.dumps(self.data, ensure_ascii=False).encode()
        self.replace(self.path, self.raw, content)
        self.raw = content

    def capture(self, target, original, mode, order, choices, label, first_write=False, independent=False,
                domain_version=0):
        key = hashlib.sha256(original).hexdigest()
        self.data['scripts'][key] = base64.b64encode(original).decode('ascii')
        entry = dict(id=uuid4().hex, time=datetime.now().astimezone().isoformat(timespec='seconds'),
                     name=label, profile=target['id'], source=target['name'], script=key,
                     mode=mode, independent=independent, domain_version=domain_version,
                     order=order, choices=choices, beforeWrite=first_write)
        self.entries.insert(0, entry)
        if not self.data['default'] and mode == '原始配置':
            self.data['default'] = entry['id']
        if first_write and not self.data['firstWrite']:
            self.data['firstWrite'] = True
            if not self.data.get('customDefault'):
                self.data['default'] = entry['id']
        self.write()

    def public(self, target, revision, current):
        versions = []
        for row in self.entries:
            versions.append({k: row[k] for k in ('id','name','time','mode','source')} | {
                'sameProfile': row['profile'] == target['id'], 'beforeWrite': row['beforeWrite'],
                'independent': row.get('independent', False), 'count': len(row['order']), 'ai': row['choices'].get('AI-固定节点')
            })
        return {'versions': versions, 'default': self.data['default'],
                'stamp': digest([revision, self.data, current])}

    def find(self, key):
        for row in self.entries:
            if row['id'] == key:
                return row
        raise PanelError('未找到这个版本，请刷新后重试。')

    def edit(self, row, action, name):
        if action == 'set-default':
            self.data['default'] = row['id']
            self.data['customDefault'] = True
        else:
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40 or not name.isprintable():
                raise PanelError('版本名称请填写 1 至 40 个字符。')
            row['name'] = name.strip()
        self.write()

    def verify(self, row, target, original):
        if row['profile'] != target['id']:
            raise PanelError('请先在 Clash 切回保存版本时的订阅。')
        stored = base64.b64decode(self.data['scripts'][row['script']], validate=True)
        if stored != original or hashlib.sha256(stored).hexdigest() != row['script']:
            raise PanelError('原始脚本已变化，为保留后续修改，未覆盖 Clash。')
