"""Isolated, opt-in Shadowrocket publisher on QNAP. Never reload the VPN."""
import base64
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

import requests
from urllib3.exceptions import HTTPError

from ai_nas import ssh_command
from catalog import PanelError

PORT = 18438
BUNDLE_PORT = 18440
MESSAGES = {
    'changed': 'NAS 上已有另一份小火箭配置，已停止覆盖。请核对设备和发布记录。',
    'missing': '未找到已发布的配置，请检查 NAS 上的云鉴下载服务。',
    'collision': 'NAS 上有同名容器或数据卷，已停止操作。',
    'image': 'NAS 没有可用的 proxy 镜像，无法创建独立的下载服务。',
    'sources': 'NAS 未同步这些订阅，或订阅已更换。请先核对 NAS 订阅并同步 NAS 主备，再发布合并订阅。',
    'cache': 'NAS 订阅缓存不完整或无法读取。请等 NAS 更新完成后重试，原发布内容未替换。',
    'empty': 'NAS 缓存中没有匹配的主备节点，请先核对订阅和节点名称。',
    'duplicate': '同一订阅有重名节点，无法安全区分。请核对该订阅。',
    'unsupported': '所选主备中有小火箭无法合并的节点，请换用支持的节点或选择「仅分流」。',
}


def checked_origin(value):
    if not isinstance(value, str):
        raise PanelError('请填写 HTTPS 地址。')
    value = value.strip().rstrip('/')
    if not value:
        return ''
    if not re.fullmatch(r'https://[a-zA-Z0-9.-]{1,253}(:[0-9]{1,5})?', value):
        raise PanelError('请填写专用 HTTPS 域名，不要包含账号、路径或参数。')
    try:
        parts = urlsplit(value)
        if not parts.hostname or parts.port == 0 or any(
                not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                for label in parts.hostname.split('.')):
            raise ValueError
    except ValueError:
        raise PanelError('HTTPS 地址或端口无效。') from None
    return value.lower()


def url(target, origin, key, *, bundle=False):
    port, ext = (BUNDLE_PORT, 'yaml') if bundle else (PORT, 'conf')
    address = checked_origin(origin) or f"http://{target['host']}:{port}"
    return f'{address}/{key}/Yunjian.{ext}'


def download_headers(address):
    # The NAS renders fresh content for HEAD without sending node credentials.
    # Never follow a redirect or pass the private URL to a system proxy.
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.head(address, timeout=(4, 10), allow_redirects=False,
                              headers={'Accept-Encoding':'identity'}) as result:
                if result.status_code == 200:
                    return result.headers
    except (requests.RequestException, HTTPError, OSError):
        pass
    return {}


def check_bundle(address, summary):
    headers = download_headers(address)
    if (headers.get('X-Yunjian-Digest') != summary['sha256'] or
            headers.get('Content-Length') != str(summary['length'])):
        raise PanelError('合并订阅已写入，下载地址未核对通过。请检查 NAS 的 18440 端口及反向代理。')


def check_lan_link(address, *, bundle):
    headers = download_headers(address)
    length = headers.get('Content-Length', '')
    if (headers.get('Content-Type', '').split(';')[0].strip().lower() != 'text/plain' or
            not re.fullmatch(r'[1-9][0-9]{0,6}', length) or int(length) > 4 * 1024 * 1024 or
            (bundle and not re.fullmatch('[0-9a-f]{64}', headers.get('X-Yunjian-Digest', '')))):
        raise PanelError('无法从局域网读取小火箭配置。请检查 NAS 的下载服务和订阅缓存，再重试。')


def check_download(address, config):
    expected = config.encode()
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.get(address, timeout=(4, 6), allow_redirects=False,
                             headers={'Accept-Encoding': 'identity'}, stream=True) as result:
                if result.status_code == 200 and result.raw.read(len(expected) + 1, decode_content=True) == expected:
                    return
    except (requests.RequestException, HTTPError, OSError):
        pass
    raise PanelError('NAS 已写入，下载内容未确认。请检查网络和下载地址，勿用网页预览链接。')


def bundle_preflight(sources):
    reader = Path(__file__).with_name('nas_agent.cjs').read_text(encoding='utf8')
    return ('if ! "$d" exec -i proxy node - <<\'YUNJIAN_CHECK\'\n' + reader +
            '\nhasMobileSources(' + json.dumps(sources) + ').then(ok=>{if(!ok)process.exitCode=1})'
            '.catch(()=>{process.exitCode=1})\nYUNJIAN_CHECK\nthen issue sources; fi\n')


def script(target, request, *, bundle=False):
    # Only validated numeric IPv4 and fixed identifiers enter shell syntax. Neither
    # plan names nor credentials are interpolated in shell commands or arguments.
    library = Path(__file__).with_name('shadowrocket_server.cjs').read_text(encoding='utf8')
    preflight = mount = verify_mount = ''
    manager = 'manage'
    if bundle:
        library += '\n' + Path(__file__).with_name('shadowrocket_bundle.cjs').read_text(encoding='utf8')
        manager = 'manageBundle'
        if request['action'] == 'publish':
            preflight = bundle_preflight(request['config']['sources']) + r'''
root=$("$d" inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' proxy)
case "$root" in /*) ;; *) issue sources ;; esac
case "$root" in *,*|*:*|*'"'*) issue sources ;; esac
providers="$root/providers"
test -d "$providers" && test ! -L "$providers" || issue sources
'''
            mount = '--mount "type=bind,src=$providers,dst=/providers,readonly"'
            verify_mount = r'''
actual=$("$d" inspect -f '{{range .Mounts}}{{if eq .Destination "/providers"}}{{.Source}}:{{.RW}}{{end}}{{end}}' "$name")
test "$actual" = "$providers:false" || issue collision
'''
    render = ', buildBundle' if bundle else ''
    server = library + f"\ndownloadServer('/data'{render}).listen(8080, '0.0.0.0')\n"
    encoded = base64.b64encode(server.encode()).decode()
    setup = r'''
set -eu
d="$(getcfg container-station Install_Path -f /etc/config/qpkg.conf)/bin/docker"
name=yunjian-shadowrocket__SUFFIX__
vol="$name-v1"
label=site.oooing.yunjian.shadowrocket__SUFFIX__
issue() { printf '{"issue":"%s"}\n' "$1"; exit 0; }
__PREFLIGHT__
if "$d" container inspect "$name" >/dev/null 2>&1; then
  test "$("$d" inspect -f '{{index .Config.Labels "site.oooing.yunjian.shadowrocket__SUFFIX__"}}' "$name")" = v1 || issue collision
  if test "$("$d" inspect -f '{{.State.Running}}' "$name")" != true; then
    test '__ACTION__' = publish || issue missing
    "$d" start "$name" >/dev/null
  fi
else
  test '__ACTION__' = publish || issue missing
  image=$("$d" inspect --type container -f '{{.Image}}' proxy) || issue image
  if "$d" volume inspect "$vol" >/dev/null 2>&1; then
    test "$("$d" volume inspect -f '{{index .Labels "site.oooing.yunjian.shadowrocket__SUFFIX__"}}' "$vol")" = v1 || issue collision
  else
    "$d" volume create --label "$label=v1" "$vol" >/dev/null
  fi
  program=$(printf '%s' '__PROGRAM__' | base64 -d)
  "$d" run -d --name "$name" --label "$label=v1" --restart unless-stopped \
    --pull never --no-healthcheck --cap-drop ALL --security-opt no-new-privileges \
    --read-only --memory 96m --pids-limit 64 --cpus 0.25 --user 65534:65534 \
    --publish __HOST__:__PORT__:8080 --volume "$vol:/data" __MOUNT__ --workdir /data \
    --entrypoint node "$image" -e "$program" >/dev/null
fi
__VERIFY_MOUNT__
"$d" exec -i --user 0 "$name" node - <<'YUNJIAN_NODE'
'''
    setup = (setup.replace('__ACTION__', request['action']).replace('__PROGRAM__', encoded)
             .replace('__HOST__', target['host']).replace('__PORT__', str(BUNDLE_PORT if bundle else PORT))
             .replace('__SUFFIX__', '-bundle' if bundle else '').replace('__MOUNT__', mount)
             .replace('__VERIFY_MOUNT__', verify_mount).replace('__PREFLIGHT__', preflight))
    command = f"\nconsole.log(JSON.stringify({manager}('/data', " + json.dumps(request) + ")))\n"
    return (setup + library + command + 'YUNJIAN_NODE\n').encode()


def remote(target, action, *, expected=None, config=None, version=None, prior_version=None, bundle=False):
    if action not in ('link', 'publish', 'revoke'):
        raise PanelError('不支持的发布操作。')
    request = dict(action=action, expected=expected, config=config, version=version, priorVersion=prior_version)
    try:
        result = subprocess.run(ssh_command(target, 'sh -s'), input=script(target, request, bundle=bundle),
                                capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
                                timeout=40, check=True)
        reply = json.loads(result.stdout)
        if not isinstance(reply, dict):
            raise ValueError
        if reply.get('issue') in MESSAGES:
            raise PanelError(MESSAGES[reply['issue']])
        if action == 'revoke':
            if reply.get('revoked') is not True:
                raise ValueError
        elif (not re.fullmatch('[a-f0-9]{48}', reply.get('key', ''))
              or not re.fullmatch('[a-f0-9-]{36}', reply.get('id', ''))
              or not re.fullmatch('[a-f0-9]{16}', reply.get('version', ''))
              or (expected and reply['id'] != expected)
              or (action == 'publish' and reply['version'] != version)):
            raise ValueError
        if bundle and action == 'publish':
            info = reply['bundle']
            if (not isinstance(info, dict) or not re.fullmatch('[0-9a-f]{64}', info['sha256']) or
                    not 0 < info['length'] <= 4*1024*1024 or len(info['counts']) != len(config['sources']) or
                    not all(type(v) is int and 0 < v <= 3000 for v in info['counts']) or
                    not all(type(v) is int and 0 <= v < len(config['order']) for v in info['absent']) or
                    not isinstance(info['skipped'], int) or info['skipped'] < 0):
                raise ValueError
        return reply
    except (subprocess.SubprocessError, OSError, ValueError, TypeError, KeyError):
        port = BUNDLE_PORT if bundle else PORT
        raise PanelError(f'NAS 未确认小火箭操作。请检查 SSH、Container Station 和 {port} 端口。') from None
