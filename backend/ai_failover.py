"""One ordered plan for all Verge subscriptions. Only explicit activation selects a route."""
import base64
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import quote

import ai_domains
import ai_native
import ai_nas
from ai_sync import RouteSources, identity
from ai_routes import Route, EMPTY, checked_names, checked_routes, encode_routes, routes_file
from ai_versions import Versions
from catalog import digest, PanelError
from clash_control import _effective_config
from official_selection import saved_selection
from subscriptions import read_yaml

SELECTOR = 'AI-固定节点'
GROUP = '云鉴主备'
PROVIDER = '云鉴AI线路'
MARKER = b'// Yunjian AI global v3 '
CHECK_URL = 'https://www.gstatic.com/generate_204'
DEFAULT_SCRIPT = re.compile(r'\s*(?://[^\r\n]*\s*)*function\s+main\s*\(\s*config\s*(?:,\s*profileName\s*)?\)\s*\{\s*return\s+config\s*;?\s*\}\s*')
REFRESH = '订阅或方案已变更，请刷新后重试。'


class ReloadPending(PanelError):
    """The controller has not yet confirmed the reloaded plan."""


class RulesPending(ReloadPending):
    """The group is ready but its domain rules have not been confirmed."""


def replace_file(path, expected, content):
    """Avoid overwriting edits made outside the panel."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        stream.write(content)
    try:
        if (path.read_bytes() if path.exists() else None) != expected:
            raise PanelError(REFRESH)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def supported(node):
    config = node['config']
    # Only self-contained outbound connections. Never import a subscription's
    # rules, local certificate paths, proxy chains, or interface bindings.
    if node.get('unsupported') or config.get('type') not in {
        'ss', 'ssr', 'vmess', 'vless', 'trojan', 'hysteria', 'hysteria2', 'tuic', 'anytls', 'http', 'socks5'
    }:
        return False
    return not any(config.get(k) for k in ('dialer-proxy', 'interface-name', 'routing-mark',
                                            'certificate', 'private-key', 'ca', 'ca-str', 'ip-version-force'))


def provider_name(path):
    return PROVIDER + '-' + path.stem.removeprefix('yunjian-ai-')


def proxy_targets(config):
    """Only change selectors used as rule destinations, never direct/block rules."""
    targets = set()
    for rule in config.get('rules', []):
        parts = [part.strip() for part in str(rule).split(',')]
        if parts[-1] == 'no-resolve':
            parts.pop()
        if len(parts) < 2 or parts[0] == 'SUB-RULE':
            raise PanelError('当前规则包含不支持的分流方式，无法统一主备。')
        if parts[-1] not in (SELECTOR, 'DIRECT', 'REJECT', 'REJECT-DROP', 'PASS', 'COMPATIBLE'):
            targets.add(parts[-1])
    return targets


def unified_state(config, groups):
    try:
        targets = proxy_targets(config)
    except PanelError as error:
        return {'scopeError': str(error)}
    if not targets or any(groups.get(name, {}).get('type') != 'Selector' for name in targets):
        return {'scopeError': '普通代理规则未全部指向手动选择组，无法统一主备。'}
    pinned = [name for name in targets if groups[name].get('all') == [GROUP]
              and groups[name].get('now') == GROUP]
    return {'sharedLive': len(pinned) == len(targets), 'sharedPartial': 0 < len(pinned) < len(targets)}


def render(original, path, enabled=False, unified=False, native=None, *, domain_version=ai_domains.CURRENT_VERSION):
    if domain_version not in ai_domains.SCRIPT_DOMAINS:
        raise PanelError('此配置使用了未识别的分流规则版本，已保留当前配置。')
    name = provider_name(path)
    health = {'enable': True, 'url': CHECK_URL, 'interval': 60, 'timeout': 5000, 'lazy': False}
    provider = {'type': 'file', 'path': './' + path.name, 'interval': 0, 'health-check': health}
    group = {'name': GROUP, 'type': 'fallback', 'use': [name], 'url': CHECK_URL}
    # Serialize twice so data (including quotes, newlines and unicode line
    # separators) is never executable JavaScript or an object literal.
    data = json.dumps(json.dumps([provider, group], ensure_ascii=False, allow_nan=False))
    install = f'''var plan = JSON.parse({data});
  providers["{name}"] = plan[0];
  config["proxy-providers"] = providers;
  groups.push(plan[1]);'''
    if native is not None:
        data = json.dumps(json.dumps(native, ensure_ascii=False, allow_nan=False))
        install = f'''var nativePlan = JSON.parse({data});
  var keys = Object.keys(nativePlan[0]);
  if (keys.some(function(key) {{ return providers[key]; }})) return config;
  keys.forEach(function(key) {{ providers[key] = nativePlan[0][key]; }});
  config["proxy-providers"] = providers;
  groups.push(nativePlan[1]);'''
    # Run the original global script first. Keep its exact bytes for removal.
    # A single choice prevents Verge's per-profile saved selection overriding
    # the global plan on the next profile change. Only do this after opt-in.
    original_js = original.decode('utf-8-sig')
    if not original_js.strip():
        original_js = 'function main(config) { return config; }'
    selection = f'ai.proxies.push("{GROUP}");'
    if enabled or unified:
        selection = f'''ai.proxies = ["{GROUP}"];
  delete ai.use;
  delete ai["include-all-proxies"];'''
    if unified:
        # Substitute only the membership of selectors referenced by rules.
        # Validate the whole profile before pinning any ordinary selector.
        selection += f'''
  var bypass = ["{SELECTOR}", "DIRECT", "REJECT", "REJECT-DROP", "PASS", "COMPATIBLE"];
  var targets = [];
  var supported = (config.rules || []).every(function(rule) {{
    var parts = String(rule).split(",").map(function(s) {{ return s.trim(); }});
    if (parts[parts.length - 1] === "no-resolve") parts.pop();
    if (parts.length < 2 || parts[0] === "SUB-RULE") return false;
    var target = parts[parts.length - 1];
    if (bypass.indexOf(target) >= 0 || targets.indexOf(target) >= 0) return true;
    if (!groups.some(function(g) {{ return g.name === target && g.type === "select"; }})) return false;
    targets.push(target);
    return true;
  }});
  if (supported) {{
    config["proxy-groups"] = groups.map(function(g) {{
      if (targets.indexOf(g.name) < 0) return g;
      var pinned = {{name: g.name, type: "select", proxies: ["{GROUP}"]}};
      ["disable-udp", "icon", "hidden"].forEach(function(key) {{
        if (g[key] !== undefined) pinned[key] = g[key];
      }});
      return pinned;
    }});
  }}'''
    if domain_version and (enabled or unified):
        # Retain exceptions before the existing AI block and all original rules.
        additions = ['DOMAIN-SUFFIX,' + domain + ',' + SELECTOR
                     for domain in ai_domains.SCRIPT_DOMAINS[domain_version]]
        selection += f'''
  var rules = config.rules || [];
  var firstAI = rules.findIndex(function(rule) {{
    return String(rule).split(",").pop().trim() === "{SELECTOR}";
  }});
  if (firstAI >= 0) {{
    var additions = {json.dumps(additions, ensure_ascii=False)}.filter(function(rule) {{
      return rules.indexOf(rule) < 0;
    }});
    config.rules = rules.slice(0, firstAI).concat(additions, rules.slice(firstAI));
  }}'''
    script = f'''function main(config, profileName) {{
  var originalMain = (function() {{
{original_js}
    return main;
  }})();
  config = originalMain(config, profileName);
  var groups = config["proxy-groups"] || [];
  var ai = groups.find(function(g) {{ return g.name === "{SELECTOR}" && g.type === "select"; }});
  var providers = config["proxy-providers"] || {{}};
  if (!ai || !Array.isArray(ai.proxies) || !ai.proxies.length ||
      groups.some(function(g) {{ return g.name === "{GROUP}" || g["include-all"] || g["include-all-providers"]; }}) ||
      (config.proxies || []).some(function(p) {{ return p.name === "{GROUP}"; }}) ||
      providers["{name}"]) return config;
  {install}
  {selection}
  return config;
}}
'''.encode()
    header = MARKER + hashlib.sha256(original + script).hexdigest().encode()
    return header + b'\n// original ' + base64.b64encode(original) + b'\n' + script


def original_script(raw):
    if raw.startswith(MARKER):
        try:
            header, encoded, script = raw.split(b'\n', 2)
            original = base64.b64decode(encoded.removeprefix(b'// original '), validate=True)
            if header != MARKER + hashlib.sha256(original + script).hexdigest().encode():
                raise ValueError()
        except ValueError:
            raise PanelError('主备脚本已有外部修改，为避免覆盖，请在 Clash 中核对。') from None
    else:
        original = raw
    text = original.decode('utf-8-sig')
    if text.strip() and not DEFAULT_SCRIPT.fullmatch(text) and not (
            SELECTOR in text and re.search(r'(?m)^\s*function\s+main\s*\(', text)):
        raise PanelError('无法安全接入现有全局脚本，已保留原配置。')
    return original


def script_scope(raw, original, path, native):
    # Only accept exact generated scripts. A read or background refresh must
    # never upgrade the rules of an existing installation.
    if raw.startswith(MARKER):
        for domain_version in reversed(ai_domains.SCRIPT_DOMAINS):
            for unified in (True, False):
                if raw == render(original, path, True, unified, native, domain_version=domain_version):
                    return True, unified, domain_version
        if raw != render(original, path, native=native):
            raise PanelError(REFRESH)
    return False, False, 0


class AIFailover:
    def __init__(self, directory, control):
        self.directory = Path(directory)
        self.control = control
        self.subscriptions = control.subscriptions
        self.draft = self.directory / 'ai-global.json'
        self.pending = self.directory / 'ai-global.pending'
        self.sources = RouteSources(self.directory, replace_file)
        self.sync_status = {}
        self.syncing = False

    def _roots(self):
        # A client request can pass only opaque IDs, never a filesystem path.
        roots = self.subscriptions.roots
        if roots is None:
            roots = [Path(os.environ['APPDATA']) / 'io.github.clash-verge-rev.clash-verge-rev']
        return [Path(root).resolve() for root in roots]

    def _target(self):
        candidates = []
        for root in self._roots():
            profiles = read_yaml(root / 'profiles.yaml')
            uid = profiles.get('current')
            if not uid:
                continue
            key = digest([str(root), uid])[:24]
            records = profiles.get('items') or []
            current = [i for i in records if i.get('uid') == uid]
            if len(current) != 1:
                raise PanelError(REFRESH)
            candidates.append((root, key, current[0], records))
        if len(candidates) != 1:
            raise PanelError('请先同步 Clash Verge Rev 当前使用的订阅。')
        root, key, profile, records = candidates[0]
        return {'id': key, 'source_root': str(root), 'source_uid': profile['uid'],
                'name': profile.get('name') or '当前订阅'}, self._script(root, records)

    @staticmethod
    def _script(root, records):
        files = [i.get('file') for i in records if i.get('uid') == 'Script' and i.get('type') == 'script']
        if len(files) != 1 or any((r.get('option') or {}).get('script') == 'Script' for r in records):
            raise PanelError('未找到 Clash 独立的全局扩展脚本。')
        name = files[0]
        if not isinstance(name, str) or not re.fullmatch(r'[a-zA-Z0-9_-]+\.js', name):
            raise PanelError('全局脚本路径无效。')
        path = root / 'profiles' / name
        if (path.resolve() != path or not path.is_file() or
                sum(str(i.get('file')).casefold() == name.casefold() for i in records) != 1):
            raise PanelError('请检查全局脚本是否独立且可读。')
        return path

    def _draft(self, valid, removed=()):
        saved = self.draft.read_bytes() if self.draft.exists() else None
        selected = json.loads(saved) if saved else []
        if saved is None:
            # Prefer the active profile's old draft, otherwise the latest one.
            # Never merge different priorities, or overwrite the old files.
            current = next((p['id'] for p in self.subscriptions.public() if p['current']), None)
            legacy = [f for f in self.directory.glob('ai-*.json')
                      if re.fullmatch('ai-[0-9a-f]{24}.json', f.name) and not f.is_symlink()]
            legacy.sort(key=lambda f: (f.stem == 'ai-' + str(current), f.stat().st_mtime_ns), reverse=True)
            for file in legacy:
                selected = json.loads(file.read_bytes())
                if any(k in valid for k in selected):
                    break
        retained = [k for k in selected if k in valid and k not in removed]
        if retained != selected or (saved is None and retained):
            content = json.dumps(retained).encode()
            replace_file(self.draft, saved, content)
            saved = content
        return saved, retained

    @staticmethod
    def _path(root):
        path = root / 'yunjian-ai-global.yaml'
        if path.is_symlink() or path.resolve() != path:
            raise PanelError('主备线路文件路径异常。')
        return path

    def _resolve(self, published=None, *, scan=False):
        keys = set(json.loads(self.draft.read_bytes())) if self.draft.exists() else set()
        if published is None:
            published = {}
            for root in self._roots():
                path = self._path(root)
                if path.is_file():
                    try:
                        published.update((r.key, r) for r in checked_routes(path.read_bytes()))
                    except PanelError:
                        # The view reports external edits. Never replace this file.
                        continue
        return self.sources.resolve(self.subscriptions, keys | published.keys(), published, supported, scan=scan)

    def _status(self, state, message):
        self.sync_status = dict(state=state, text=message, time=time.strftime('%m/%d %H:%M'))

    def _sync_info(self, issues):
        if self.syncing:
            return dict(state='working', text='正在同步订阅')
        if issues:
            reason = next(iter(issues.values()))
            return dict(state='error' if '失败' in reason else 'pending',
                        text=f'{reason}，保留原线路，约 1 分钟后重试')
        if self.sync_status:
            return self.sync_status
        if self.pending.exists():
            return dict(state='pending', text='等待 Clash 自动加载')
        return {}

    def reconcile(self):
        """Only refresh published endpoints, never publish a different draft."""
        self.syncing = True
        try:
            with self.control.selection_lock:
                self._reconcile()
        except Exception as error:
            reason = str(error) if isinstance(error, PanelError) else '无法同步主备清单。'
            self._status('error', reason + ' 约 1 分钟后重试')
            raise
        finally:
            self.syncing = False

    def _reconcile(self):
        if self.sync_status.get('state') == 'error':
            self.sync_status = {}
        roots = self._roots()
        for root in roots:
            path = self._path(root)
            old = path.read_bytes() if path.exists() else None
            routes = checked_routes(old) if old is not None else []
            published = {r.key: r for r in routes}
            if old is None:
                catalog, _, removed = self._resolve(published, scan=True)
                self._draft(catalog, removed)
                continue
            records = read_yaml(root / 'profiles.yaml').get('items') or []
            script = self._script(root, records)
            raw = script.read_bytes()
            if not raw.startswith(MARKER):
                catalog, _, removed = self._resolve(published, scan=True)
                self._draft(catalog, removed)
                continue
            original = original_script(raw)
            native = ai_native.from_script(raw)
            enabled, unified, domain_version = script_scope(raw, original, path, native)
            catalog, issues, removed = self._resolve(published, scan=True)
            if native is not None:
                # Local and remote refresh clocks differ. A stale local list
                # alone must never evict a slot still in the running group.
                with self.subscriptions.lock:
                    sources = {k for k, s in self.subscriptions.items.items()
                               if not s.get('source_missing') and not s.get('removed_locally')}
                missing = {k for k in removed.intersection(published)
                           if self.sources.bindings.get(k, [None])[0] in sources}
                if missing:
                    target, _ = self._target()
                    controller, _, group, _ = self._runtime(target)
                    verified, _ = ai_native.runtime(native, _effective_config(root), controller, group,
                                                    checked_names(old))
                    if not verified or any(published[k].proxy['name'] in group['all'] for k in missing):
                        self._status('pending', '订阅与 Clash 记录不同，保留原顺序')
                        continue
                self._draft(catalog, removed)
                if removed.intersection(published):
                    kept = [r for r in routes if r.key not in removed]
                    updated = ai_native.trimmed(native, kept)
                    extension = render(original, path, enabled, unified, updated, domain_version=domain_version)
                    content = encode_routes(kept)
                    replace_file(path, old, content)
                    try:
                        replace_file(script, raw, extension)
                    except (PanelError, OSError):
                        replace_file(path, content, old)
                        raise
                continue
            self._draft(catalog, removed)
            kept = []
            changed = 0
            for route in routes:
                if route.key in removed:
                    continue
                node = catalog[route.key]
                if route.key not in issues and supported(node):
                    proxy = dict(node['config'], name=route.proxy['name'])
                    if proxy != route.proxy:
                        route = Route(route.key, node['fingerprint'][:10], proxy)
                        changed += 1
                kept.append(route)
            if changed or len(kept) != len(routes):
                if script.read_bytes() != raw:
                    raise PanelError(REFRESH)
                content = encode_routes(kept)
                summary = dict(updated=changed, removed=len(routes)-len(kept), version=hashlib.sha256(content).hexdigest())
                prior = self.pending.read_bytes() if self.pending.exists() else None
                marker = json.dumps(summary).encode()
                replace_file(self.pending, prior, marker)
                try:
                    replace_file(path, old, content)
                except (OSError, PanelError):
                    if prior is not None:
                        replace_file(self.pending, marker, prior)
                    elif self.pending.read_bytes() == marker:
                        self.pending.unlink()
                    raise
            if self.pending.exists():
                self._sync_published(root, path)

    def _sync_published(self, root, path):
        target, _ = self._target()
        if Path(target['source_root']) != root:
            raise PanelError(REFRESH)
        content = path.read_bytes()
        marker = self.pending.read_bytes()
        summary = json.loads(marker) if marker != b'refresh' else {}
        if summary and summary['version'] != hashlib.sha256(content).hexdigest():
            raise PanelError(REFRESH)
        controller, selector, group, _ = self._runtime(target)
        if not group and not self._owns_provider(path):
            self._status('pending', '清单已保存，等待 Clash 自动加载')
            return
        if not group or GROUP not in selector['all'] or not self._owns_provider(path):
            raise PanelError(REFRESH)
        names = checked_names(content)
        if group.get('type') != 'Fallback':
            raise PanelError('主备组类型不符，已停止更新。')
        counts = []
        if summary.get('updated'):
            counts.append(f"更新 {summary['updated']} 条")
        if summary.get('removed'):
            counts.append(f"移除 {summary['removed']} 条")
        description = '、'.join(counts) or '主备清单'
        if getattr(controller, 'uses_service_bundle', False):
            # Service mode stages a separate file. A provider PUT only reads
            # the old copy. Verify its source timestamp, not just the aliases.
            endpoint = '/providers/proxies/' + quote(provider_name(path), safe='')
            provider = controller.request('GET', endpoint)
            try:
                updated = datetime.fromisoformat(provider.get('updatedAt', '')).timestamp()
            except (ValueError, TypeError, OverflowError):
                updated = 0
            if (abs(updated - path.stat().st_mtime) > .001 or group.get('all') != names
                    or not self._loaded(controller, path, names)):
                message = description + '，已写入，等待 Clash 下次加载配置'
                if self.sync_status.get('text') != message:
                    self._status('pending', message)
                return
        else:
            self._refresh_routes(controller, path, names, retry_target=target, expected=content)
        if self._target()[0] != target or path.read_bytes() != content:
            raise PanelError(REFRESH)
        self.pending.unlink(missing_ok=True)
        self._status('success', description + '，Clash 已加载')

    @staticmethod
    def _owns_provider(path):
        config = _effective_config(path.parent)
        provider = provider_name(path)
        spec = (config.get('proxy-providers') or {}).get(provider)
        if not spec:
            return False
        uses = [g['name'] for g in config.get('proxy-groups', []) if provider in (g.get('use') or [])]
        if (uses != [GROUP] or spec.get('type') != 'file' or
                (path.parent / spec['path']).resolve() != path):
            raise PanelError('主备线路集合与其他配置冲突，已停止更新。')
        return True

    def _runtime(self, target):
        config = _effective_config(target['source_root'])
        controller = self.control.controller_factory(config)
        groups = controller.request('GET', '/proxies')['proxies']
        selector = groups.get(SELECTOR, {})
        if selector.get('type') != 'Selector' or not selector.get('all'):
            raise PanelError('此订阅没有「AI-固定节点」分组，请先在 Clash 配置 AI 分流。')
        if controller.request('GET', '/configs').get('mode') != 'rule':
            raise PanelError('请先把 Clash 调整为规则模式。')
        if not any(str(r).endswith(',' + SELECTOR) for r in config.get('rules', [])):
            raise PanelError('当前配置未将 AI 请求交给「AI-固定节点」。')
        if any(g.get('include-all') or g.get('include-all-providers')
               for g in config.get('proxy-groups', [])):
            raise PanelError('此配置会把新线路自动加入其他分组，已停止写入。')
        if PROVIDER in (config.get('proxy-providers') or {}) and GROUP not in groups:
            raise PanelError('Clash 已有同名线路集合，请先核对配置。')
        return controller, selector, groups.get(GROUP), unified_state(config, groups)

    def run(self, data):
        if not self.control.selection_lock.acquire(blocking=False):
            if self.syncing and data.get('action', 'view') == 'view':
                return {'syncBusy': True}
            raise PanelError('正在操作 Clash，请稍后再试。')
        try:
            return self._run(data)
        except (OSError, UnicodeError, ValueError, AttributeError, KeyError, TypeError):
            raise PanelError('无法核对本机订阅或主备配置，请刷新后重试。') from None
        finally:
            self.control.selection_lock.release()

    def _loaded(self, controller, path, names):
        endpoint = '/providers/proxies/' + quote(provider_name(path), safe='')
        current = controller.request('GET', endpoint)
        return (current.get('vehicleType', '').lower() == 'file' and
                [p['name'] for p in current['proxies']] == names)

    def _can_replace_staged(self, target, controller, selector, group, scope, path, content):
        # Service mode keeps a second copy. Only a confirmed migration of an
        # inactive, owned file provider can supersede that stale copy.
        if (not getattr(controller, 'uses_service_bundle', False)
                or selector['now'] == GROUP or selector['now'] not in selector['all']
                or scope.get('sharedLive') or scope.get('sharedPartial')
                or saved_selection(target, SELECTOR) not in (None, selector['now'])):
            return False
        try:
            stamp = json.loads(self.pending.read_bytes())
        except (OSError, ValueError):
            return False
        if not isinstance(stamp, dict) or stamp.get('version') != hashlib.sha256(content).hexdigest():
            return False
        if not group.get('all') or not self._loaded(controller, path, group['all']):
            return False
        ai_native.check_core(controller)
        return True

    def _refresh_routes(self, controller, path, names, *, retry_target=None, expected=None):
        # Only refresh our file provider. Never reload /configs or change a selector.
        endpoint = '/providers/proxies/' + quote(provider_name(path), safe='')
        group_endpoint = '/proxies/' + quote(GROUP, safe='')
        controller.request('PUT', endpoint)
        started = time.monotonic()
        retried = False
        while True:
            group = controller.request('GET', group_endpoint)
            if group.get('type') != 'Fallback':
                raise PanelError('Clash 主备组类型已变化。')
            group_ready = group.get('all') == names
            provider_ready = self._loaded(controller, path, names)
            if group_ready and provider_ready:
                return
            elapsed = time.monotonic() - started
            if elapsed >= 8:
                if provider_ready:
                    raise PanelError('Clash 已加载线路，但主备组的节点名称或顺序仍未同步。')
                if group_ready:
                    raise PanelError('Clash 主备组已更新，但线路集合返回的清单不一致。')
                raise PanelError('Clash 在 8 秒内未确认新清单，线路集合和主备组都未同步。')
            # A stale provider may need a second read of the replaced file. Do not
            # re-trigger health checks if the provider already has the new list.
            if retry_target and not retried and not provider_ready and elapsed >= 1:
                if (self._target()[0] != retry_target or not self._owns_provider(path)
                        or path.read_bytes() != expected):
                    raise PanelError(REFRESH)
                controller.request('PUT', endpoint)
                retried = True
            time.sleep(.25 if elapsed >= 1 else .12)

    def _apply(self, target, controller, path, old, content, draft, saved, ids, *, reload_state=None,
               script_change=None, require_domains=False):
        previous_update = None
        if reload_state and not script_change and checked_names(old) == checked_names(content) and (old != content or self.pending.exists()):
            # Names alone cannot confirm a change in connection settings.
            endpoint = '/providers/proxies/' + quote(provider_name(path), safe='')
            previous_update = controller.request('GET', endpoint).get('updatedAt')
            if not previous_update:
                raise PanelError('无法核对 Clash 线路集合的更新时间，未应用。')
        replace_file(path, old, content)
        stage = '刷新 Clash 主备组'
        changed_script = False
        pending = False
        native = None
        try:
            if script_change:
                script, raw, extension, native = script_change
                if extension != raw:
                    replace_file(script, raw, extension)
                    changed_script = True
            if reload_state:
                stage = '重新激活当前订阅'
                if self._target()[0] != target or path.read_bytes() != content:
                    raise PanelError(REFRESH)
                self.control.selection_runner.reactivate(target)
                try:
                    controller = self._verify_reload(target, path, reload_state['mode'], content,
                                                     previous_update=previous_update, native=native,
                                                     require_domains=require_domains)
                except RulesPending:
                    # The group was loaded. Do not undo it or reload it again.
                    pending = True
                except ReloadPending:
                    # HTTP providers finish independently of the official reload.
                    # Rolling back here could leave disk and the running core out of sync.
                    if native is None:
                        raise
                    pending = True
                else:
                    groups = controller.request('GET', '/proxies')['proxies']
                    if any(groups.get(name, {}).get('now') != choice
                           for name, choice in reload_state['choices'].items()):
                        raise PanelError('Clash 重新加载后选线发生变化，请在代理页核对。')
            else:
                self._refresh_routes(controller, path, checked_names(content), retry_target=target, expected=content)
                if require_domains:
                    pending = not self._domains_loaded(controller)
            stage = '核对当前订阅'
            if self._target()[0] != target or path.read_bytes() != content:
                raise PanelError(REFRESH)
            stage = '保存云鉴清单'
            if script_change and script.read_bytes() != extension:
                raise PanelError(REFRESH)
            if json.dumps(ids).encode() != saved:
                replace_file(draft, saved, json.dumps(ids).encode())
            return pending
        except (PanelError, OSError, KeyError, TypeError, ValueError, AttributeError) as error:
            # Controller errors are sanitized. Never send raw paths or proxy data to the UI.
            reason = str(error) if isinstance(error, PanelError) else f'{stage}失败。'
            try:
                if changed_script:
                    replace_file(script, extension, raw)
                if old is not None:
                    replace_file(path, content, old)
                elif path.read_bytes() == content:
                    path.unlink()
                else:
                    raise PanelError(REFRESH)
                if self._target()[0] != target:
                    raise PanelError(REFRESH)
                if not reload_state:
                    self._refresh_routes(controller, path, checked_names(old))
            except (PanelError, OSError, KeyError, TypeError, ValueError, AttributeError):
                raise PanelError(f'{reason}无法确认旧方案是否恢复，请在 Clash 核对 AI 主备。') from None
            if reload_state:
                # The helper may already have reloaded. Never issue a second
                # disruptive reload or claim a successful runtime rollback.
                raise PanelError(f'{reason}已还原本地清单，请在 Clash 重新激活当前订阅后核对。') from error
            raise PanelError(f'{reason}已恢复原主备顺序。') from error

    @staticmethod
    def _snapshot(controller, path, old, enabled, unified, native=None, domain_version=0):
        groups = controller.request('GET', '/proxies')['proxies']
        choices = {SELECTOR: groups[SELECTOR]['now']}
        try:
            targets = proxy_targets(_effective_config(path.parent))
        except PanelError:
            targets = set()
        for name in targets:
            group = groups.get(name, {})
            if group.get('type') == 'Selector':
                choices[name] = group['now']
        order = [r.key for r in checked_routes(old)] if old is not None else []
        mode = '统一主备' if unified else '仅 AI' if enabled else '已写入' if old is not None else '原始配置'
        return dict(choices=choices, order=order, mode=mode, independent=native is not None,
                    domain_version=domain_version)

    def _verify_reload(self, target, path, mode, content, *, previous_update=None, native=None,
                       require_domains=False):
        waiting_for_rules = False
        started = time.monotonic()
        deadline = started + (75 if native is not None else 12)
        while True:
            if self._target()[0] != target:
                raise PanelError(REFRESH)
            try:
                controller, selector, group, scope = self._runtime(target)
                ready = False
                if content is None:
                    if not group and GROUP not in selector['all'] and not self._owns_provider(path):
                        return controller
                elif (group and GROUP in selector['all']
                      and (selector['all'] == [GROUP]) == (mode != '已写入')
                      and bool(scope.get('sharedLive')) == (mode == '统一主备')
                      and not scope.get('sharedPartial')):
                    names = checked_names(content)
                    if native is not None:
                        loaded, status = ai_native.runtime(native, _effective_config(path.parent), controller, group, names)
                        ready = loaded and status['state'] == 'independent'
                    elif self._owns_provider(path):
                        ready = group.get('all') == names and self._loaded(controller, path, names)
                        if ready and previous_update is not None:
                            endpoint = '/providers/proxies/' + quote(provider_name(path), safe='')
                            updated = controller.request('GET', endpoint).get('updatedAt')
                            ready = bool(updated and updated != previous_update)
                if ready:
                    # On domain-only updates the old group can already match.
                    # Wait for the running rules in the same read-only polling loop.
                    if not require_domains or self._domains_loaded(controller):
                        return controller
                    waiting_for_rules = True
            except PanelError:
                pass  # The controller can briefly disappear during reactivation.
            now = time.monotonic()
            if now >= deadline:
                if waiting_for_rules:
                    raise RulesPending('等待 Clash 确认分流规则。')
                raise ReloadPending('未确认 Clash 已加载所选版本。')
            time.sleep(.25 if now - started < 3 else 1)

    def _restore(self, target, script, raw, path, old, original, version, nodes, current, history):
        history.verify(version, target, original)
        mode = version['mode']
        managed = mode != '原始配置'
        unified = mode == '统一主备'
        enabled = unified or mode == '仅 AI'
        # Up to 0.3.60 the history only distinguished the two Meta rules from none.
        domain_version = version.get('domain_version', ai_domains.META_ONLY if version.get('meta') else 0)
        updated = render(original, path, enabled, unified, domain_version=domain_version) if managed else original
        content = None
        if managed:
            order = version['order']
            if not order or len(order) > 12 or len(set(order)) != len(order) or any(k not in nodes for k in order):
                raise PanelError('版本中的线路已移除或不可用，未修改 Clash。')
            # Always use current connection details. Never revive deleted credentials.
            chosen = [nodes[k] for k in order]
            content = routes_file(chosen)
        native = None
        if managed and version.get('independent'):
            native = ai_native.plan_for(path.parent, chosen, GROUP, CHECK_URL)
            updated = render(original, path, enabled, unified, native, domain_version=domain_version)
        choices = {}
        for name, option in version['choices'].items():
            if name == SELECTOR:
                if not enabled:
                    choices[name] = option
            elif not unified and current['choices'].get(name) == GROUP and option != GROUP:
                choices[name] = option
        if any(not choice or (choice == GROUP and not managed) for choice in choices.values()):
            raise PanelError('这个版本未记录原线路，请选择写入前的版本。')
        controller, selector, group, _ = self._runtime(target)
        if self._snapshot(controller, path, old, current['mode'] in ('仅 AI', '统一主备'),
                          current['mode'] == '统一主备', ai_native.from_script(raw), current['domain_version']) != current:
            raise PanelError(REFRESH)
        if not managed and selector['all'] != [GROUP] and choices.get(SELECTOR) not in selector['all']:
            raise PanelError('原 AI 线路已不在订阅中，未修改 Clash。')
        if native:
            ai_native.check_core(controller)
        history.capture(target, original, **current, label='恢复前')
        if self._target() != (target, script) or script.read_bytes() != raw or (
                path.read_bytes() if path.exists() else None) != old:
            raise PanelError(REFRESH)
        changed_file = content is not None and content != old
        if changed_file:
            replace_file(path, old, content)
        try:
            if updated != raw:
                replace_file(script, raw, updated)
            # An installation not yet loaded by Verge can be undone on disk.
            if (updated != raw or changed_file) and (managed or group or self._owns_provider(path)):
                self.control.selection_runner.reactivate(target)
            controller = self._verify_reload(target, path, mode, content, native=native)
        except (PanelError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            # Keep the old provider until Verge confirms that it has dropped the group.
            if updated != raw and script.read_bytes() == updated:
                replace_file(script, updated, raw)
            if changed_file and path.read_bytes() == content:
                if old is None:
                    path.unlink()
                else:
                    replace_file(path, content, old)
            raise PanelError('加载未确认，已保留恢复前版本。请核对 Clash 后重试。') from error
        self.pending.unlink(missing_ok=True)
        self.sync_status = {}
        if old is not None and not managed and path.read_bytes() == old:
            path.unlink()
        groups = controller.request('GET', '/proxies')['proxies']
        for name, option in choices.items():
            group = groups.get(name, {})
            if group.get('type') != 'Selector' or option not in group.get('all', []):
                raise PanelError('配置已加载，但原线路已不存在，请在 Clash 核对选线。')
        for name, option in choices.items():
            if self._target() != (target, script) or script.read_bytes() != updated:
                raise PanelError(REFRESH)
            saved = saved_selection(target, name)
            if groups[name]['now'] == option and saved in (None, option):
                continue
            response = self.control.selection_runner(target, name, option, controller)
            now = controller.request('GET', '/proxies')['proxies'][name]['now']
            if not response.get('persisted') or now != option:
                raise PanelError('配置已加载，但未确认选线已保存，请在 Clash 核对。')
        return {'ok': True}

    @staticmethod
    def _domains(controller):
        rules = controller.request('GET', '/rules')['rules']
        mode = controller.request('GET', '/configs')['mode']
        return ai_domains.describe(rules, mode, (SELECTOR, GROUP), ai_domains.DOMAINS)

    def _domains_loaded(self, controller):
        try:
            report = self._domains(controller)
            return report['ruleMode'] and not report['pending']
        except (PanelError, OSError, KeyError, ValueError, TypeError, AttributeError):
            # A reload can temporarily interrupt /rules or return incomplete data.
            return False

    def _run(self, data):
        action = data.get('action', 'view')
        if action == 'domains':
            target, _ = self._target()
            controller = self.control.controller_factory(_effective_config(target['source_root']))
            return self._domains(controller)
        draft = self.draft
        catalog, issues, removed = self._resolve()
        saved, selected = self._draft(catalog, removed)
        nodes = {k: n for k, n in catalog.items() if supported(n)}
        lines = [dict(id=k, name=n['name'], profile_id=n['profile_id'], profile_name=n['profile_name'],
                      metricId=n.get('metricId', k), issue=issues.get(k))
                 for k, n in catalog.items() if k in nodes or k in selected]
        revision = digest([selected, sorted((k, n['fingerprint'], n['profile_name']) for k, n in nodes.items())])
        if action not in ('append', 'preview'):
            try:
                target, script = self._target()
                raw = script.read_bytes()
                path = self._path(Path(target['source_root']))
                old = path.read_bytes() if path.exists() else None
                revision = digest([revision, target['id'], hashlib.sha256(raw).hexdigest(),
                                   hashlib.sha256(old or b'').hexdigest()])
            except (PanelError, OSError) as error:
                if action == 'view':
                    return dict(target=None, lines=lines, ids=selected, revision=revision,
                                reason=str(error) if isinstance(error, PanelError) else '无法读取全局脚本。')
                if action not in ('save', 'mobile-plan'):
                    raise
        if action not in ('view', 'preview') and data.get('revision') != revision:
            raise PanelError(REFRESH)
        if action in ('nas-plan', 'mobile-plan'):
            order = data.get('ids', selected)
            if not isinstance(order, list) or any(not isinstance(k, str) for k in order):
                raise PanelError(REFRESH)
            if order != selected and (len(set(order)) != len(order) or not set(order).issubset(selected)):
                raise PanelError(REFRESH)
            chosen = [nodes[k] for k in order if k in nodes and k not in issues]
            if action == 'mobile-plan':
                if not 2 <= len(order) <= 12 or len(set(order)) != len(order):
                    raise PanelError('小火箭需要一条主线和至少一条备用线路，最多 12 条。')
                if len(chosen) != len(order):
                    raise PanelError('清单中有待核实的线路，请刷新后重试。')
                # A phone uses its own subscriptions. Never pass a proxy or URL to the publisher.
                return [dict(id=node['id'], name=node['name'], source=node['profile_name'])
                        for node in chosen]
            if len(chosen) != len(order):
                chosen = []
            return ai_nas.make_plan(Path(target['source_root']), chosen, data['check'])
        # A row in the quality table can start a one-line draft. Only the
        # explicit install/apply paths may change Clash, and both require two.
        if action in ('preview', 'append'):
            key = data.get('node_id')
            if not isinstance(key, str) or key not in nodes:
                raise PanelError('这条线路已移除或不支持 AI 主备。')
            if key in selected or any(identity(nodes[key]) == identity(catalog[k]) for k in selected):
                raise PanelError('已在 AI 主备中')
            if len(selected) >= 12:
                raise PanelError('AI 主备已满 12 条')
            if any(k not in nodes for k in selected):
                raise PanelError('请先移除 AI 主备中的失效线路。')
            endpoint = dict(nodes[key]['config'], name='')
            if any(dict(nodes[k]['config'], name='') == endpoint for k in selected):
                raise PanelError('AI 主备已有相同配置的线路。')
            role = '备用 ' + str(len(selected)) if selected else '主线'
            if action == 'append':
                self.sources.remember([nodes[key]])
                replace_file(draft, saved, json.dumps([*selected, key]).encode())
            return {'target': '全局', 'revision': revision, 'role': role}
        publishing = action == 'publish'
        if action in ('save', 'apply', 'publish'):
            ids = data.get('ids')
            # Removing lines can leave an incomplete local draft. It cannot be applied.
            if action == 'save' and isinstance(ids, list) and len(ids) < 2 and all(k in selected for k in ids):
                replace_file(draft, saved, json.dumps(ids).encode())
                return {'ok': True}
            if (not isinstance(ids, list) or not 2 <= len(ids) <= 12 or
                    any(not isinstance(k, str) or k not in nodes for k in ids) or len(set(ids)) != len(ids)):
                raise PanelError('请选择 2 至 12 条不同的有效线路。')
            endpoints = [digest(dict(nodes[k]['config'], name='')) for k in ids]
            if len(set(endpoints)) != len(ids):
                raise PanelError('选择中有连接配置完全相同的线路，请换一条备用线路。')
            if action == 'save':
                self.sources.remember(nodes[k] for k in ids)
                replace_file(draft, saved, json.dumps(ids).encode())
                return {'ok': True}
            selected = ids

        installed = raw.startswith(MARKER)
        chosen = [nodes[k] for k in selected if k in nodes]
        complete = len(chosen) == len(selected) and len(chosen) >= 2
        result = {'target': target['name'], 'targetId': target['id'], 'revision': revision,
                  'installed': installed, 'ids': selected, 'lines': lines,
                  'pending': self.pending.exists(), 'sync': self._sync_info(issues)}
        if action in ('apply', 'publish', 'install', 'activate', 'unify') and any(k in issues for k in selected):
            raise PanelError('部分线路的订阅尚未核实，已保留原方案。')
        try:
            original = original_script(raw)
            native = ai_native.from_script(raw) if installed else None
            result['independent'] = native is not None
            enabled, unified, domain_version = script_scope(raw, original, path, native)
            result.update(unified=unified, enabled=enabled,
                          needsDomainUpdate=enabled and domain_version != ai_domains.CURRENT_VERSION)
            extension = raw if installed else render(original, path)
            published = checked_routes(old) if old is not None else []
            names = [r.proxy['name'] for r in published] or ([EMPTY] if old is not None else [])
            result['publishedCount'] = 0 if names == [EMPTY] else len(names)
            controller, selector, group, scope = self._runtime(target)
            result.update(scope)
            if enabled and domain_version == ai_domains.CURRENT_VERSION and action in ('view', 'publish'):
                report = self._domains(controller)
                result['needsDomainUpdate'] = bool(report['pending']) or not report['ruleMode']
            result['requiresReactivation'] = native is not None or getattr(controller, 'uses_service_bundle', False) is True
            if not installed and group is not None:
                raise PanelError('Clash 仍有同名主备组，请核对分组或等待配置重新加载。')
            if group is not None and group.get('type') != 'Fallback':
                raise PanelError('同名分组类型不匹配，已停止操作。')
            if old is not None and raw != extension:
                raise PanelError('线路文件已有其他用途，已停止覆盖。')
            if raw == extension and old is None:
                raise PanelError('未找到线路文件，请移除配置后重新写入。')
            active = selector['now'] == GROUP
            content = routes_file(chosen) if complete else None
            matches = raw == extension and complete and old == content and not result['pending']
            if (not issues and not result['pending'] and self.sync_status.get('state') != 'error'
                    and any(r.key in nodes and dict(nodes[r.key]['config'], name=r.proxy['name']) != r.proxy
                            for r in published)):
                result['sync'] = dict(state='pending', text='检测到订阅变化，约 1 分钟内同步')
            ready = False
            desired = None
            if complete:
                try:
                    desired = ai_native.plan_for(path.parent, chosen, GROUP, CHECK_URL)
                except PanelError as error:
                    result['independentError'] = str(error)
            # Reuse the existing apply confirmation for legacy file providers.
            # A read, draft save or background sync must never migrate Clash.
            if desired is not None:
                result['requiresReactivation'] = True
            if native is not None:
                ready, status = ai_native.runtime(native, _effective_config(path.parent), controller, group, names)
                ready = ready and GROUP in selector['all']
                result['pending'] = not ready
                result['sync'] = status
                if ready:
                    result['publishedCount'] = len([n for n in group['all'] if n != 'REJECT'])
                matches = ready and native == desired and selected == [r.key for r in published]
            elif group and raw == extension and GROUP in selector['all'] and self._owns_provider(path):
                ready = group.get('all') == names and self._loaded(controller, path, names)
                if not ready:
                    if (installed and not enabled and result['pending'] and desired is not None
                            and self._can_replace_staged(target, controller, selector, group, scope, path, old)):
                        result['repairable'] = True
                        result['sync'] = dict(state='pending', text=(
                            f"Clash 仍在使用旧清单（{len(group['all'])} 条）。应用后更新为 {len(chosen)} 条。"))
                    elif result['pending']:
                        raise PanelError('Clash 运行中的主备清单与新清单不同。')
                    elif result['requiresReactivation']:
                        raise PanelError('本地清单与 Clash 不一致。请在 Clash 重新激活当前订阅，再点「刷新」。')
                    else:
                        raise PanelError('Clash 线路与本地文件不同，请核对后刷新。')
        except PanelError as error:
            if action != 'view':
                raise
            return dict(result, reason=str(error))
        if action == 'view':
            current = group.get('now') if active and group else selector['now']
            route = next((r for r in published if r.proxy['name'] == current), None) if active else None
            actual = nodes.get(route.key) if route else None
            if actual and not native and (actual['fingerprint'][:10] != route.fingerprint or result['pending']):
                actual = None
            rename_only = bool(ready and complete and not matches and
                               [r.key for r in published] == selected and
                               all(r.fingerprint == n['fingerprint'][:10] and dict(r.proxy, name=n['name']) == n['config']
                                   for r, n in zip(published, chosen)))
            migrate = ready and native is None and desired is not None
            return dict(result, active=active, matches=matches, ready=ready, loaded=ready and matches,
                        needsMigration=migrate,
                        renameOnly=rename_only,
                        current=actual['name'] if actual else ('暂无可用线路' if current == EMPTY or (active and current == 'REJECT') else current),
                        current_id=actual['id'] if actual else None,
                        source=actual['profile_name'] if actual else None)
        history = Versions(self.directory, target, replace_file)
        if action in ('history', 'snapshot', 'rename', 'set-default', 'restore'):
            current = self._snapshot(controller, path, old, enabled, unified, native, domain_version)
            listing = history.public(target, revision, current)
            if action == 'history':
                return listing
            if data.get('stamp') != listing['stamp'] or self._target() != (target, script):
                raise PanelError(REFRESH)
            if action == 'snapshot':
                history.capture(target, original, **current, label='手动保存')
            else:
                version = history.find(data.get('version'))
                if action == 'restore':
                    if data.get('confirm') is not True:
                        raise PanelError('请确认恢复版本。')
                    if version['mode'] == '统一主备' and scope.get('scopeError'):
                        raise PanelError(scope['scopeError'])
                    return self._restore(target, script, raw, path, old, original, version, nodes, current, history)
                history.edit(version, action, data.get('name'))
            return history.public(target, revision, current)
        if data.get('confirm') is not True or self._target() != (target, script) or script.read_bytes() != raw:
            raise PanelError('请核对当前订阅并确认操作。')

        if publishing:
            # A click covers installing, updating and selecting the group. Keep
            # all three under the same revision check and selection lock.
            if installed and bool(data.get('unified')) != unified:
                raise PanelError(REFRESH)
            if scope.get('sharedPartial') or (installed and bool(scope.get('sharedLive')) != unified):
                raise PanelError('主备范围尚未同步，请先核对 Clash 当前配置。')
            # The user may have reverted an unsaved draft to the live order.
            if matches and enabled and not result['needsDomainUpdate'] and not (native is None and desired is not None):
                if json.loads(saved or b'[]') != selected:
                    replace_file(draft, saved, json.dumps(selected).encode())
                if not group or group.get('now') in (None, '', 'REJECT', EMPTY):
                    raise PanelError('主备没有匹配的线路，保留原选线。')
                if active and enabled:
                    return {'ok': True, 'unchanged': True}
                action = 'activate'
            elif not installed or (not group and not native and not enabled):
                action = 'install'
            else:
                action = 'apply'

        def backup(label):
            current = self._snapshot(controller, path, old, enabled, unified, native, domain_version)
            history.capture(target, original, **current, label=label,
                            first_write=action == 'install' and not installed)
            return current

        if action in ('install', 'apply'):
            if desired is not None:
                ai_native.check_core(controller)
            elif native is not None:
                raise PanelError(result.get('independentError') or '请核对主备订阅。')

        if action == 'apply' or (publishing and action == 'install'):
            first = action == 'install'
            migrating = not first and native is None and desired is not None
            if first:
                if active or enabled or saved_selection(target, SELECTOR) == GROUP:
                    raise PanelError('请先核对当前主备选线。')
                if data.get('unified') and scope.get('scopeError'):
                    raise PanelError(scope['scopeError'])
            elif not installed or not group or GROUP not in selector['all'] or (
                    not ready and not native and not result.get('repairable')):
                raise PanelError('Clash 尚未加载可单独更新的主备组。')
            if not complete:
                raise PanelError(REFRESH)
            update_domains = publishing and result['needsDomainUpdate']
            reactivate = result['requiresReactivation'] or update_domains or (publishing and not (enabled and active))
            if reactivate:
                if data.get('reactivate') is not True:
                    raise PanelError('Clash 服务模式需要重新激活当前订阅，请刷新后确认。')
                # A previously selected group can be live before the next
                # subscription reload narrows the selector to one option.
                awaiting_pin = enabled and (active or publishing) and not unified
                if (scope.get('sharedPartial') or bool(scope.get('sharedLive')) != unified
                        or ((selector['all'] == [GROUP]) != enabled and not awaiting_pin)):
                    raise PanelError('主备范围尚未同步，请先在 Clash 重新激活当前订阅后刷新。')
                if not enabled and saved_selection(target, SELECTOR) not in (None, selector['now']):
                    raise PanelError('Clash 保存的 AI 选线与当前不一致，请先核对。')
            label = '启用 Clash 自动更新前' if migrating else '调整顺序前'
            current = backup('写入前' if first else label)
            change = None
            if publishing and not (enabled and active):
                share = data.get('unified') is True
                choices = dict(current['choices'])
                for name in choices:
                    if share or name == SELECTOR:
                        choices[name] = GROUP
                current = dict(current, choices=choices, mode='统一主备' if share else '仅 AI')
                change = (script, raw, render(original, path, True, share, desired), desired)
            elif desired is not None or update_domains:
                revision_to_write = ai_domains.CURRENT_VERSION if publishing else domain_version
                updated = render(original, path, enabled, unified, desired, domain_version=revision_to_write)
                change = (script, raw, updated, desired)
            pending = self._apply(target, controller, path, old, content, draft, saved, selected,
                                  reload_state=current if reactivate else None, script_change=change,
                                  require_domains=publishing)
            self.pending.unlink(missing_ok=True)
            if pending:
                self._status('pending', '清单已写入，等待 Clash 确认')
                return {'pending': True}
            self._status('success', '主备清单已生效')
        elif action in ('unify', 'separate'):
            if not installed or raw != extension:
                raise PanelError('请先写入并核对主备配置。')
            if action == 'unify':
                if scope.get('scopeError'):
                    raise PanelError(scope['scopeError'])
                if not matches or not complete or unified:
                    raise PanelError('请先保存并应用完整的主备清单。')
            elif not unified:
                raise PanelError('当前没有启用统一主备。')
            backup('变更范围前')
            replace_file(script, raw, render(original, path, True, action == 'unify', native,
                                             domain_version=domain_version))
        elif action == 'disable':
            if not installed or not enabled:
                raise PanelError('全局主备未启用。')
            backup('解除固定前')
            replace_file(script, raw, render(original, path, native=native))
        elif action in ('install', 'remove'):
            if active or enabled or saved_selection(target, SELECTOR) == GROUP:
                raise PanelError('主备正在使用，请先在 Clash 的 AI 分组手动选择一条线路。')
            if action == 'remove':
                if not installed:
                    raise PanelError('当前订阅没有云鉴主备配置。')
                backup('移除配置前')
                replace_file(script, raw, original)
                self.pending.unlink(missing_ok=True)
                self.sync_status = {}
                if old is not None and path.read_bytes() == old:
                    path.unlink()
            else:
                if not complete or ready or native:
                    raise PanelError('请先保存有效的主备方案，已加载的方案请直接应用。')
                if data.get('unified') is True:
                    if scope.get('scopeError'):
                        raise PanelError(scope['scopeError'])
                install_unified = data.get('unified') is True
                extension = render(original, path, install_unified, install_unified, desired)
                backup('写入前')
                replace_file(path, old, content)
                try:
                    replace_file(script, raw, extension)
                except (OSError, PanelError):
                    if old is not None:
                        replace_file(path, content, old)
                    elif path.read_bytes() == content:
                        path.unlink()
                    raise
        elif action == 'activate':
            if not ready or not matches or unified or (active and enabled):
                raise PanelError('请核对 Clash 加载状态后再保存并应用。')
            backup('启用主备前')
            locked = render(original, path, True, native=native)
            if not enabled:
                replace_file(script, raw, locked)
            try:
                if not active:
                    response = self.control.selection_runner(target, SELECTOR, GROUP, controller)
                    if not response.get('persisted') or self._runtime(target)[1]['now'] != GROUP:
                        raise PanelError('未确认 Clash 已启用并保存主备，请在代理页核对。')
            except Exception:
                if not enabled:
                    replace_file(script, locked, raw)
                raise
        else:
            raise PanelError('未知主备操作。')
        return {'ok': True}
