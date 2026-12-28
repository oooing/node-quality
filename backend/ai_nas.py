"""Explicit NAS publishing. Reuse the local saved order, never the local selector."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import threading

import ai_domains
import ai_native
from ai_routes import alias
from catalog import PanelError

GROUP = '云鉴主备'
DOMAINS = ai_domains.DOMAINS
CHECKS = {
    'ChatGPT': ('https://chatgpt.com/robots.txt', '200'),
    'Claude': ('https://claude.ai/robots.txt', '200'),
    'Gemini': ('https://gemini.google.com/robots.txt', '200'),
    'Google 204': ('https://www.gstatic.com/generate_204', '204'),
}
LOCK = threading.Lock()
REMOTE = ('d=$(getcfg container-station Install_Path -f /etc/config/qpkg.conf)/bin/docker; '
          '"$d" exec -i proxy node -')


def make_plan(root, nodes, check):
    plan = dict(group=GROUP, domains=DOMAINS, rows=[])
    if not 2 <= len(nodes) <= 12:
        return dict(plan, issue='请先保存 2 至 12 条有效线路。')
    url, status = CHECKS[check]
    try:
        providers, group = ai_native.plan_for(root, nodes, GROUP, url)
    except PanelError as error:
        return dict(plan, issue=str(error))
    group['expected-status'] = status
    by_suffix = {}
    for key, spec in providers.items():
        if not spec['url'].startswith('https://'):
            return dict(plan, issue='仅支持 HTTPS 订阅。')
        spec['url'] = hashlib.sha256(spec['url'].encode()).hexdigest()
        spec.pop('header')
        spec['path'] = spec['path'].replace('yunjian-', 'yj-nas-')
        by_suffix[spec['override']['additional-suffix']] = key
    for node in nodes:
        key = by_suffix['（' + node['profile_name'] + '）']
        plan['rows'].append(dict(name=node['name'], label=alias(node), key=key))
    plan['overlay'] = {
        'proxy-providers': providers,
        'append-proxy-groups': [group],
        'prepend-rules': ['DOMAIN-SUFFIX,' + domain + ',' + GROUP for domain in DOMAINS],
    }
    return plan


def connection(data):
    try:
        host = ipaddress.IPv4Address(str(data['host']))
        port = int(data['port'])
        user = data['user']
        if (not any(host in ipaddress.ip_network(cidr) for cidr in
                    ('192.168.0.0/16', '172.16.0.0/12', '10.0.0.0/8')) or
                not 1 <= port <= 65535 or not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_.-]{0,31}', user)):
            raise ValueError
        return dict(host=str(host), port=port, user=user)
    except (KeyError, ValueError, TypeError):
        raise PanelError('请填写 NAS 内网 IPv4、SSH 端口和用户名。') from None


class NasResponseLost(PanelError):
    """No authoritative response from the NAS publishing process."""


def ssh_command(target, command):
    ssh = Path(os.environ['SystemRoot']) / 'System32/OpenSSH/ssh.exe'
    return [str(ssh), '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ClearAllForwardings=yes', '-o', 'ForwardAgent=no', '-o', 'ConnectTimeout=8',
            '-p', str(target['port']), target['user'] + '@' + target['host'], command]


def execute(target, plan, action, revision):
    args = ssh_command(target, REMOTE)
    agent = Path(__file__).with_name('nas_agent.cjs').read_text(encoding='utf8')
    scope = dict(target, destination=plan['destination'], unified=plan['unified'])
    payload = json.dumps([dict(plan, target=scope), action, revision])
    script = agent + '\npublishNas(...JSON.parse(' + json.dumps(payload) + """))
      .then(result=>console.log(JSON.stringify(result)))
      .catch(error=>console.log(JSON.stringify({error:error instanceof Notice ? error.message :
        '无法确认 NAS 状态，请检查 MetaCubeXD 服务和当前订阅。'})))
    """
    try:
        result = subprocess.run(args, input=script.encode(), capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW,
                                timeout=40 if action in ('preview', 'domains') else 240)
        if result.returncode:
            raise NasResponseLost('NAS 连接中断，请核对 SSH 密钥、已信任的主机及 proxy 容器，重新预览。')
        report = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise NasResponseLost('未收到 NAS 确认，请重新预览以核对实际状态。') from None
    if 'error' in report:
        raise PanelError(report['error'])
    return report


def local_step(feature, data):
    view = feature.run({})
    if view.get('revision') != data['revision'] or view.get('reason'):
        raise PanelError(view.get('reason') or '本机清单已变化，请刷新后再试。')
    unchanged = view.get('matches') and not view.get('needsMigration') and data['ids'] == view['ids']
    if data.get('takeover') is True:
        unchanged = unchanged and not view.get('needsDomainUpdate')
        if view.get('sharedPartial') or (data.get('unified') and view.get('scopeError')):
            raise PanelError(view.get('scopeError') or '请先核对本机分流范围。')
        if unchanged and view.get('active') and view.get('enabled'):
            return 'unchanged'
        return 'publish'
    if unchanged:
        return 'unchanged'
    if view.get('ready') or view.get('independent') or view.get('repairable'):
        if view.get('requiresReactivation') and data.get('reactivate') is not True:
            raise PanelError('请确认重新激活本机 Clash 订阅。')
        return 'apply'
    if view.get('active') or (data.get('unified') and view.get('scopeError')):
        raise PanelError(view.get('scopeError') or '请先核对本机主备组。')
    return 'install'


def finish_sync(feature, data, step):
    revision = data['revision']
    ids = data['ids']
    if step in ('apply', 'publish'):
        result = feature.run(dict(action=step, ids=ids, revision=revision, confirm=True,
                                  unified=data.get('unified') is True,
                                  reactivate=data.get('reactivate') is True))
        return result.get('pending', False)
    if step == 'unchanged':
        return
    view = feature.run({})
    if view.get('revision') != revision:
        raise PanelError('本机清单已变化，请刷新后核对。')
    if ids != view['ids']:
        feature.run(dict(action='save', ids=ids, revision=revision))
        view = feature.run({})
        if view.get('ids') != ids:
            raise PanelError('本机清单已变化，请刷新后核对。')
    if step == 'install':
        feature.run(dict(action='install', revision=view['revision'], confirm=True,
                         unified=data.get('unified') is True))


def handle(feature, data):
    path = feature.directory / 'nas-target.json'
    action = data.get('action')
    if action == 'settings':
        saved = json.loads(path.read_bytes()) if path.exists() else {}
        return dict(target=saved, checks=list(CHECKS), domains=DOMAINS)
    if action == 'domains':
        if not path.exists():
            raise PanelError('请先在「NAS 设置」中连接设备。')
        target = connection(json.loads(path.read_bytes()))
        plan = dict(group=GROUP, destination='nas', unified=False)
        try:
            report = execute(target, plan, action, None)
        except NasResponseLost:
            raise PanelError('无法连接 NAS，请检查设备和 SSH 设置。') from None
        return ai_domains.describe(report['rules'], report['mode'], (GROUP,), DOMAINS)
    if action not in ('preview', 'apply', 'disable') or data.get('check') not in CHECKS:
        raise PanelError('NAS 操作或检测地址无效。')
    if action != 'preview' and (data.get('confirm') is not True or not data.get('stamp')):
        raise PanelError('请先预览并确认 NAS 操作。')
    target = connection(data)
    if not LOCK.acquire(blocking=False):
        raise PanelError('正在处理 NAS 请求，请稍后再试。')
    try:
        # Release the desktop selection lock before starting the SSH operation.
        request = dict(action='nas-plan', revision=data.get('revision'), check=data['check'])
        if 'ids' in data:
            request['ids'] = data['ids']
        plan = feature.run(request)
        destination = data.get('destination', 'nas')
        if destination not in ('nas', 'both'):
            raise PanelError('请选择同步目标。')
        # Bind confirmation to the exact target, order and scope shown in the preview.
        plan['destination'] = destination
        plan['unified'] = data.get('unified') is True
        step = 'save'
        if action == 'apply':
            if plan.get('issue') or not data.get('ids'):
                raise PanelError(plan.get('issue') or '请先选择线路。')
            if destination == 'both':
                step = local_step(feature, data)
        try:
            report = execute(target, plan, action, data.get('stamp'))
        except NasResponseLost as error:
            if action != 'apply':
                raise
            # A lost SSH response doesn't prove the NAS failed. Re-read once,
            # without issuing another POST or restarting the proxy again.
            try:
                verified = execute(target, plan, 'preview', None)
            except PanelError:
                raise error from None
            if not verified.get('matches'):
                raise error
            report = verified
        if action == 'apply':
            if not report.get('matches'):
                raise PanelError('NAS 未确认同步，本机 Clash 未改动。请重新预览。')
            try:
                pending = finish_sync(feature, data, step)
                report['local'] = 'pending' if pending is True else step
                if step in ('unchanged', 'publish'):
                    current = feature.run({})
                    taken = current.get('active') and current.get('enabled')
                    if (not current.get('matches') or current.get('ids') != data['ids']
                            or (data.get('takeover') and (not taken or current.get('needsDomainUpdate')))):
                        report['local'] = 'pending'
                    else:
                        report['localCount'] = current['publishedCount']
                        if taken:
                            report['localCurrent'] = current['current']
            except PanelError as error:
                report['localError'] = str(error)
        if action == 'preview':
            try:
                path.write_text(json.dumps(dict(target, check=data['check'])), encoding='utf8')
            except OSError:
                pass
        return report
    finally:
        LOCK.release()
