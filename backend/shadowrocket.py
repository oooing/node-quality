"""Publish a name-only overlay or opt in to an independent mobile subscription."""
import json
import os
import re
import threading
import time
import unicodedata

import ai_domains
import ai_nas
from ai_failover import replace_file
from catalog import PanelError, digest
import shadowrocket_nas

GROUP = '云鉴主备'
FILE = 'Yunjian.conf'
LOCK = threading.Lock()
RESERVED = {'direct', 'proxy', 'reject', 'reject-drop', 'reject-tinygif', 'reject-dict',
            'reject-array', 'reject-200', 'reject-404', 'none', 'default', GROUP}


def checked_name(value, position):
    if (not isinstance(value, str) or not value.strip() or len(value) > 160 or
            value != value.strip() or not value.isprintable() or
            any(c in value for c in (',', '=', '#', ';', '\\', '"', '://', '//')) or
            value.casefold() in RESERVED):
        raise PanelError(f'第 {position} 条名称为空、含特殊字符或与策略名冲突，请填写小火箭里的节点名称。')
    return value


def device_names(rows, aliases):
    if not isinstance(aliases, dict) or not set(aliases).issubset({r['id'] for r in rows}):
        raise PanelError('线路清单已变化，请重新打开小火箭设置。')
    names = []
    positions = {}
    for index, row in enumerate(rows, 1):
        name = checked_name(aliases.get(row['id'], row['name']), index)
        key = unicodedata.normalize('NFC', name).casefold()
        if key in positions:
            raise PanelError(f'第 {positions[key]} 条与第 {index} 条同名。请在小火箭中区分名称，并在这里填写对应名称。')
        positions[key] = index
        names.append(name)
    return names


def make_config(rows, base, aliases):
    return render_config(device_names(rows, aliases), base)


def render_config(names, base):
    if (not isinstance(base, str) or not re.fullmatch(r'[\w\u4e00-\u9fff][\w .()-]{0,95}\.conf', base, re.I)
            or '..' in base or base.casefold() == FILE.casefold()):
        raise PanelError('请填写小火箭已有的配置文件名，例如 default.conf。不能使用路径或云鉴配置自身。')

    # Only AI rules belong to this file. In particular, no FINAL,DIRECT catch-all.
    probe = ai_nas.CHECKS['ChatGPT'][0]
    lines = [
        '# Yunjian Shadowrocket v1',
        '[General]', f'include = {base}', '',
        '[Proxy Group]',
        f"{GROUP} = fallback,{','.join(names)},url={probe},interval=60,timeout=5",
        '', '[Rule]',
        *(f'DOMAIN-SUFFIX,{domain},{GROUP}' for domain in ai_nas.DOMAINS), '',
    ]
    return '\n'.join(lines)


def bundle_plan(feature, ids, revision):
    plan = feature.run(dict(action='nas-plan', ids=ids, revision=revision, check='ChatGPT'))
    if plan.get('issue'):
        raise PanelError(plan['issue'])
    sources = []
    for spec in plan['overlay']['proxy-providers'].values():
        match = re.fullmatch(r'\./providers/(yj-nas-[0-9a-f]{20}\.yaml)', spec['path'])
        if not match or not re.fullmatch('[a-f0-9]{64}', spec['url']):
            raise PanelError('无法核对 NAS 的订阅标识，请重新同步 NAS 主备。')
        sources.append(dict(file=match[1], hash=spec['url'], suffix=spec['override']['additional-suffix']))
    order = [checked_name(row['label'], i) for i, row in enumerate(plan['rows'], 1)]
    if len({unicodedata.normalize('NFC', name).casefold() for name in order}) != len(order):
        raise PanelError('合并后的节点仍有重名，请检查订阅和节点名称。')
    return dict(sources=sources, order=order, domains=ai_nas.DOMAINS)


def read_settings(directory):
    path = directory / 'shadowrocket.json'
    if path.is_file():
        return json.loads(path.read_bytes())
    saved = directory / 'nas-target.json'
    target = {}
    if saved.is_file():
        try:
            target = ai_nas.connection(json.loads(saved.read_bytes()))
        except (OSError, ValueError, PanelError):
            # A local export does not depend on NAS configuration.
            pass
    return dict(target=target, origin='', base='default.conf', aliases={})


def export_file(directory, content):
    folder = directory / 'shadowrocket'
    folder.mkdir(exist_ok=True)
    path = folder / FILE
    if folder.resolve() != directory.resolve() / folder.name or path.is_symlink():
        raise PanelError('小火箭导出路径异常，已停止写入。')
    old = path.read_bytes() if path.exists() else None
    if old is not None and not old.startswith(b'# Yunjian Shadowrocket v1\n'):
        raise PanelError('导出目录已有其他同名文件，请先移走该文件。')
    replace_file(path, old, content.encode())
    return str(path)


def _handle(feature, data):
    directory = feature.directory
    action = data.get('action')
    if action == 'domains':
        return dict(domains=ai_domains.DOMAINS, companies=ai_domains.COMPANIES)
    if action == 'folder':
        folder = directory / 'shadowrocket'
        if folder.resolve() != directory.resolve() / folder.name or not (folder / FILE).is_file():
            raise PanelError('请先导出小火箭配置。')
        os.startfile(str(folder.resolve()))
        return dict(ok=True)
    settings = read_settings(directory)
    if action == 'settings':
        return settings
    if action in ('link', 'lan-link', 'revoke'):
        if not settings.get('published'):
            if action == 'lan-link':
                return dict(available=False)
            raise PanelError('尚未发布小火箭配置。')
        if action == 'revoke' and data.get('confirm') is not True:
            raise PanelError('请确认停用下载链接。')
        target = ai_nas.connection(settings['target'])
        prior = settings['published']
        bundle = prior.get('mode') == 'bundle'
        result = shadowrocket_nas.remote(target, 'revoke' if action == 'revoke' else 'link', expected=prior['id'],
                                         prior_version=prior['version'], bundle=bundle)
        if action == 'lan-link':
            if result['version'] != prior['version']:
                raise PanelError('NAS 上的配置与本机发布记录不同，请在「AI 主备」中核对小火箭设置。')
            # Use the existing publication, independent of the current AI draft
            # and any external reverse proxy. Never write or republish on open.
            address = shadowrocket_nas.url(target, '', result['key'], bundle=bundle)
            shadowrocket_nas.check_lan_link(address, bundle=bundle)
            return dict(available=True, url=address, mode='bundle' if bundle else 'overlay',
                        sources=len(prior.get('sources', [])), lines=len(prior['ids']))
        if action == 'link':
            return dict(url=shadowrocket_nas.url(target, settings['origin'], result['key'], bundle=bundle),
                        current=result['version'] == settings['published']['version'])
        settings.pop('published')
        save_settings(directory, settings)
        return dict(revoked=True)
    if action not in ('preview', 'export', 'publish'):
        raise PanelError('不支持的小火箭操作。')
    ids = data.get('ids')
    revision = data.get('revision')
    mode = data.get('mode', 'overlay')
    if mode not in ('overlay', 'bundle'):
        raise PanelError('请选择小火箭的导入方式。')
    bundle = mode == 'bundle'
    if not isinstance(ids, list) or not 2 <= len(ids) <= 12:
        raise PanelError('小火箭需要一条主线和至少一条备用线路，最多 12 条。')
    aliases = data.get('aliases', {})
    base = data.get('base', 'default.conf')
    if bundle:
        if action != 'publish':
            raise PanelError('合并订阅只在 NAS 上生成，不能预览或导出节点密码。')
        config = bundle_plan(feature, ids, revision)
        names = config['order']
        aliases = settings.get('aliases', {})
        base = settings.get('base', 'default.conf')
    else:
        rows = feature.run(dict(action='mobile-plan', revision=revision, ids=ids))
        names = device_names(rows, aliases)
        config = render_config(names, base)
    version = digest(config)[:16]
    if action == 'preview':
        return dict(config=config, version=version)
    if action == 'export':
        return dict(path=export_file(directory, config), version=version)
    if data.get('confirm') is not True:
        raise PanelError('请从小火箭的发布入口操作。')
    target = ai_nas.connection(data)
    origin = shadowrocket_nas.checked_origin(data.get('origin', ''))
    previous = settings.get('published')
    if previous and previous.get('mode', 'overlay') != mode:
        raise PanelError('切换导入方式前请先停用旧链接，避免改变现有链接的授权范围。')
    if previous and (settings['target'] != target or settings['origin'] != origin):
        raise PanelError('更换 NAS 或下载地址前，请先停用旧链接。')
    if bundle:
        scope = digest(sorted(config['sources'], key=lambda source:source['file']))
        if data.get('includeNodes') is not True and (not previous or previous.get('scope') != scope):
            raise PanelError('合并订阅的来源有变化。请核对下方订阅，再发布包含节点的配置。')
    result = shadowrocket_nas.remote(target, action, config=config, version=version, bundle=bundle,
                                    expected=previous['id'] if previous else None,
                                    prior_version=previous['version'] if previous else None)
    url = shadowrocket_nas.url(target, origin, result['key'], bundle=bundle)
    # Keep the names from this write, even if the user later renames or reorders the draft.
    published = dict(id=result['id'], version=version, mode=mode, time=time.strftime('%m/%d %H:%M'),
                     ids=ids, names=names, verified=False)
    if bundle:
        summary = result['bundle']
        sources = [dict(name=s['suffix'][1:-1], count=n)
                   for s, n in zip(config['sources'], summary['counts'])]
        published.update(scope=scope, sources=sources, count=sum(summary['counts']),
                         skipped=summary['skipped'], absent=summary['absent'])
    state = dict(target=target, origin=origin, aliases=aliases, base=base, published=published)
    response = dict(published=published, url=url, saved=False)
    try:
        if bundle:
            shadowrocket_nas.check_bundle(url, summary)
        else:
            shadowrocket_nas.check_download(url, config)
        published['verified'] = True
    except PanelError as error:
        response['error'] = str(error)
    try:
        save_settings(directory, state)
    except (OSError, PanelError):
        response['error'] = 'NAS 已写入，但电脑未能保存小火箭设置。'
        return response
    if not published['verified']:
        return response
    if data.get('saveDraft') is True:
        try:
            feature.run(dict(action='save', revision=revision, ids=ids))
            response['saved'] = True
        except PanelError as error:
            response['error'] = f'配置已发布，云鉴未保存顺序。{error}'
    return response


def save_settings(directory, settings):
    path = directory / 'shadowrocket.json'
    replace_file(path, path.read_bytes() if path.exists() else None,
                 json.dumps(settings, ensure_ascii=False).encode())


def handle(feature, data):
    if not LOCK.acquire(blocking=False):
        raise PanelError('正在处理小火箭配置，请稍后再试。')
    try:
        return _handle(feature, data)
    except (OSError, UnicodeError, TypeError, ValueError, KeyError):
        raise PanelError('无法读取或保存小火箭设置，请检查文件权限。') from None
    finally:
        LOCK.release()
