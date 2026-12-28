"""Run the real publisher against a disposable proxy on a test QNAP.

Pass a private NAS target JSON as the only argument. Only the image identifier is
read from the installed proxy. Two uniquely named containers use their own data.
No real providers, subscription addresses, dashboard secrets or VPN APIs.
"""
from pathlib import Path
from unittest.mock import patch, Mock
import hashlib
import json
import secrets
import subprocess
import sys
import time

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

import ai_nas
import shadowrocket
import shadowrocket_nas as nas
from catalog import PanelError, digest

TARGET = ai_nas.connection(json.loads(Path(sys.argv[1]).read_bytes()))
RUN = secrets.token_hex(8)
NAME = 'yj-sr-check-' + RUN
FAKE = NAME + '-fixture'
LABEL = 'site.oooing.yunjian.test-' + RUN
PORT = 18439
DOCKER = 'set -eu\nd="$(getcfg container-station Install_Path -f /etc/config/qpkg.conf)/bin/docker"\n'
ORIGINAL = nas.script


def command(program):
    result = subprocess.run(ai_nas.ssh_command(TARGET, 'sh -s'), input=(DOCKER+program).encode(),
                            capture_output=True, timeout=45, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise AssertionError((result.returncode, result.stderr.decode(errors='replace')[-250:]))
    return result.stdout.decode().strip()


def script(target, request, *, bundle):
    assert bundle
    content = ORIGINAL(target, request, bundle=True).decode()
    content = (content.replace('yunjian-shadowrocket-bundle',NAME)
               .replace('site.oooing.yunjian.shadowrocket-bundle',LABEL)
               .replace('exec -i proxy node', 'exec -i '+FAKE+' node')
               .replace("}}' proxy)","}}' "+FAKE+")")
               .replace('--restart unless-stopped','--restart no')
               .replace(':18440:8080',f':{PORT}:8080'))
    assert 'exec -i proxy ' not in content and "' proxy)" not in content
    assert 'name='+NAME+'\n' in content and 'name=yunjian' not in content
    return content.encode()


def setup():
    command(f"""
test -z "$("$d" ps -aq --filter name={NAME})"
test -z "$("$d" ps -aq --filter publish={PORT})"
test -z "$("$d" volume ls -q --filter name={NAME})"
image=$("$d" inspect --type container -f '{{{{.Image}}}}' proxy)
"$d" run --rm -d --network none --no-healthcheck --name {FAKE} --label {LABEL}=v1 \\
    --env CLASH_API_PORT=8080 --env CONTROL_PORT=8080 \\
    --pull never --read-only --cap-drop ALL --security-opt no-new-privileges --memory 96m \\
    --pids-limit 48 --cpus 0.3 --entrypoint node "$image" -e '
const fs=require("node:fs")
fs.mkdirSync("/data/providers",{{recursive:true}})
require("node:http").createServer((req,res)=>{{
  if (req.method!=="GET") {{res.writeHead(403);res.end();return}}
  const responses=JSON.parse(fs.readFileSync("/data/mock","utf8"))
  if (!Object.hasOwn(responses,req.url)) {{res.writeHead(404);res.end();return}}
  res.setHeader("Content-Type","application/json")
  res.end(JSON.stringify(responses[req.url]))
}}).listen(8080,"127.0.0.1")
setTimeout(()=>process.exit(),900000)
' -- >/dev/null
""")


def simulate(plan, stage):
    data, providers, active, profiles = {}, {}, {}, []
    for i,source in enumerate(plan['sources']):
        key = '云鉴订阅-' + source['file'][7:-5]
        url = 'https://source.invalid/'+str(i)
        profiles.append(dict(id=str(i),type='remote',url=url))
        providers[key] = {'type':'http', 'url':url, 'path':'./providers/'+source['file'],
                          'override':{'additional-suffix':source['suffix']}}
        active[key] = {'vehicleType':'HTTP'}
        nodes = [dict(type='anytls', name='同名节点', server='192.0.2.88', password='demo',
                      port=30000+i, sni='example.invalid', udp=True),
                 dict(type='trojan', name='其它节点', server='192.0.2.88', port=30200+i, password='demo'),
                 dict(type='anytls', name='剩余流量 650 GB', server='192.0.2.88', port=30500, password='demo')]
        if stage=='update':
            if i==0:
                nodes[0]['port']=31333
                nodes.append(dict(nodes[0],name='新增'))
            if i==1:
                nodes.pop(0)
        if stage=='all-missing':
            nodes.pop(0)
        if stage=='duplicate' and i==0:
            nodes.append(nodes[0])
        raw = dict(proxies=nodes, rules=['MATCH,REJECT'], secret='not-for-device', script='not-for-device')
        data[source['file']] = yaml.safe_dump(raw, allow_unicode=True) if stage!='bad' or i else 'proxies: ['
    if stage=='missing-source':
        profiles.pop()
    if stage=='large':
        for i,source in enumerate(plan['sources']):
            proxy_list = yaml.safe_load(data[source['file']])['proxies'][:2]
            base = proxy_list[0]
            proxy_list.extend(dict(base,name='节点'+str(k)) for k in range([43,32,41][i]))
            data[source['file']] = yaml.safe_dump({'proxies':proxy_list}, allow_unicode=True)
    profiles.append(dict(name='云鉴 · NAS AI 主备',id='overlay',enabled=True,type='merge'))
    content = yaml.safe_dump({'proxy-providers':providers},allow_unicode=True)
    raw = '# yunjian-nas-v1 '+hashlib.sha256(content.encode()).hexdigest()+'\n'+content
    responses = {'/api/control/profiles':profiles, '/api/control/profiles/overlay':{'content':raw},
                 '/providers/proxies':{'providers':active}}
    command(f'''
test "$("$d" inspect -f '{{{{index .Config.Labels "{LABEL}"}}}}' {FAKE})" = v1
"$d" exec -i {FAKE} node - <<'TEST_FIXTURE'
const fs = require("node:fs")
fs.writeFileSync('/data/mock',JSON.stringify({json.dumps(responses)}))
for (const [file,text] of Object.entries({json.dumps(data)})){{
  fs.writeFileSync('/data/providers/'+file+'.new',text)
  fs.renameSync('/data/providers/'+file+'.new','/data/providers/'+file)
}}
TEST_FIXTURE
''')


def cleanup():
    # Only remove objects bearing this run's random name and private label.
    print(command(f'''
for name in {NAME} {FAKE}; do
  if "$d" container inspect "$name" >/dev/null 2>&1; then
    test "$("$d" inspect -f '{{{{index .Config.Labels "{LABEL}"}}}}' "$name")" = v1
    "$d" rm -fv "$name" >/dev/null
  fi
done
if "$d" volume inspect {NAME}-v1 >/dev/null 2>&1; then
  test "$("$d" volume inspect -f '{{{{index .Labels "{LABEL}"}}}}' {NAME}-v1)" = v1
  "$d" volume rm {NAME}-v1 >/dev/null
fi
test -z "$("$d" ps -aq --filter name={NAME})"
test -z "$("$d" volume ls -q --filter name={NAME})"
echo "PASS: isolated containers and publisher volume removed"
'''))


def check(client):
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        entries = [dict(type='remote',uid=label,name=label,url='https://source.invalid/'+str(i))
                   for i,label in enumerate('ABC')]
        (root/'profiles.yaml').write_text(json.dumps(dict(items=entries)),encoding='utf8')
        nodes = [dict(name='同名节点',profile_name=k,profile_id=digest([str(root),k])[:24]) for k in 'ABC']
        generated = ai_nas.make_plan(root,nodes,'ChatGPT')
        plan = shadowrocket.bundle_plan(Mock(run=Mock(return_value=generated)),['a','b','c'],'v')
    assert 'source.invalid' not in json.dumps(plan)
    version = digest(plan)[:16]
    simulate(plan,'initial')
    reply=nas.remote(TARGET,'publish',config=plan,version=version,bundle=True)
    assert reply['bundle']['counts']==[2,2,2]
    address=nas.url(TARGET,'',reply['key'],bundle=True).replace(':18440/',f':{PORT}/')
    nas.check_bundle(address,reply['bundle'])
    def download():
        response=client.get(address,timeout=10)
        assert response.status_code==200
        assert b'not-for-device' not in response.content and b'source.invalid' not in response.content
        assert response.headers['X-Yunjian-Digest']==hashlib.sha256(response.content).hexdigest()
        return yaml.safe_load(response.content)
    data = download()
    assert data['proxy-groups'][0]['proxies']==plan['order']
    assert data['rules'][:len(ai_nas.DOMAINS)]==['DOMAIN-SUFFIX,'+d+',云鉴主备' for d in ai_nas.DOMAINS]
    assert data['rules'][-2:]==['GEOIP,CN,DIRECT','MATCH,PROXY']
    assert len(data['proxies'])==6 and len({p['name'] for p in data['proxies']})==6
    assert client.get(address.replace('Yunjian.yaml','Yunjian.conf'),timeout=4).status_code==404
    assert client.get(address+'?leak',timeout=4).status_code==404
    print('PASS: generated config, three subscriptions, same names, 20 domains, no source rules or URLs')
    simulate(plan,'update')
    updated=download()
    assert updated['proxy-groups']==data['proxy-groups']
    assert updated['proxies'][0]['port']==31333
    assert plan['order'][1] not in {p['name'] for p in updated['proxies']}
    assert '新增（A）' in {p['name'] for p in updated['proxies']}
    request = dict(expected=reply['id'], prior_version=version, bundle=True)
    assert nas.remote(TARGET,'publish',config=plan,version=version,**request)['bundle']['absent']==[1]
    print('PASS: cache replacement, new port, deletion and stable missing position')
    for stage in ['bad','duplicate','all-missing','missing-source']:
        simulate(plan,stage)
        if stage!='missing-source':
            assert client.get(address,timeout=10).status_code==503
        try:
            nas.remote(TARGET,'publish',config=plan,version=version,**request)
        except PanelError as error:
            assert str(error) in [nas.MESSAGES[k] for k in ['sources','cache','duplicate','empty']], str(error)
        else:
            raise AssertionError('bad source was published')
    simulate(plan,'initial')
    assert download()==data
    simulate(plan,'large')
    assert len(download()['proxies'])==122
    print('PASS: no partial download on invalid caches, duplicate or no matching lines; 122-node refresh')
    plan['order'].reverse()
    new_version=digest(plan)[:16]
    updated=nas.remote(TARGET,'publish',config=plan,version=new_version,**request)
    assert updated['key']==reply['key']
    assert download()['proxy-groups'][0]['proxies']==plan['order']
    command(f'''test "$("$d" inspect -f '{{{{index .Config.Labels "{LABEL}"}}}}' {NAME})" = v1
"$d" restart -t 2 {NAME} >/dev/null
''')
    time.sleep(1)
    nas.check_bundle(address,updated['bundle'])
    assert nas.remote(TARGET,'link',expected=reply['id'],bundle=True)['key']==reply['key']
    nas.remote(TARGET,'revoke',expected=reply['id'],prior_version=new_version,bundle=True)
    assert client.get(address,timeout=5).status_code==404
    print('PASS: same-link reorder, publisher restart, revocation')


if __name__ == '__main__':
    try:
        setup()
        with requests.Session() as client, patch.object(nas,'script',script):
            client.trust_env=False
            check(client)
    finally:
        cleanup()
