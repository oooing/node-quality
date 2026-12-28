"""Execute the generated Node programs on loopback, without SSH, Docker or an iPad."""
from contextlib import contextmanager
import base64
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'backend'))
from catalog import digest, PanelError
import shadowrocket as sr
import shadowrocket_nas as nas

NODE = shutil.which('node.exe') or shutil.which('node')
TARGET = {'host':'192.168.20.5', 'user':'fixture', 'port':22}


def management(directory, action, content=None, previous=None):
    request = dict(action=action, config=content, expected=previous and previous['id'],
                   version=digest(content)[:16], priorVersion=previous and previous['version'])
    shell = nas.script(TARGET, request).decode()
    program = shell.split("<<'YUNJIAN_NODE'\n")[1].rsplit('\nYUNJIAN_NODE', 1)[0]
    program = program.replace("manage('/data',", "manage(process.cwd(),")
    response = subprocess.run([NODE, '-'], input=program.encode(), cwd=directory, timeout=10,
                              check=True, capture_output=True)
    return json.loads(response.stdout)


@contextmanager
def server(directory):
    shell = nas.script(TARGET, dict(action='publish')).decode()
    bash = Path('C:/Program Files/Git/bin/bash.exe')
    if bash.exists():
        subprocess.run([str(bash), '--noprofile', '--norc', '-n'], input=shell.encode(), check=True, timeout=8)
    encoded = re.search(r"program=\$\(printf '%s' '([^']+)'", shell).group(1)
    program = base64.b64decode(encoded).decode()
    program = program.replace("downloadServer('/data').listen(8080, '0.0.0.0')",
                              "downloadServer(process.cwd()).listen(0,'127.0.0.1',function(){console.log(this.address().port)})")
    with subprocess.Popen([NODE, '-e', program], stdout=subprocess.PIPE, cwd=directory) as child:
        try:
            yield 'http://127.0.0.1:' + str(int(child.stdout.readline()))
        finally:
            child.terminate()
            child.wait(timeout=5)


def main():
    names = ['🇹🇼台湾-02 H 1.0x', 'Korea 02', 'Japan 05-az']
    rows = [dict(id=str(i), name=name) for i, name in enumerate(names)]
    first = sr.make_config(rows, 'default.conf', {})
    second = sr.make_config(rows[::-1], 'default.conf', {})
    with tempfile.TemporaryDirectory() as tmp, requests.Session() as client:
        client.trust_env = False
        with server(tmp) as address:
            assert client.get(address+'/', timeout=3).status_code == 404
            original = management(tmp, 'publish', first)
            path = '/'+original['key']+'/Yunjian.conf'
            nas.check_download(address+path, first)
            assert client.head(address+path, timeout=3).status_code == 200
            assert client.post(address+path, timeout=3).status_code == 404
            assert client.get(address+path+'?query', timeout=3).status_code == 404
            assert client.get(address+'/current.json', timeout=3).status_code == 404
            assert management(tmp, 'publish', second) == {'issue':'changed'}
            new = management(tmp, 'publish', second, original)
            assert original['key'] == new['key']
            assert management(tmp, 'publish', second, original) == new
            assert management(tmp, 'publish', first, original) == {'issue':'changed'}
            assert management(tmp, 'revoke', previous=original) == {'issue':'changed'}
            try:
                nas.check_download(address+path, first)
            except PanelError:
                pass
            else:
                raise AssertionError('stale download incorrectly accepted')
            nas.check_download(address+path, second)
        with server(tmp) as address:
            nas.check_download(address+path, second)
            assert management(tmp, 'link', previous=new) == new
            assert management(tmp, 'revoke', previous=new) == {'revoked':True}
            assert client.get(address+path, timeout=3).status_code == 404
            assert management(tmp, 'link') == {'issue':'missing'}
            replacement = management(tmp, 'publish', first)
            assert replacement['key'] != original['key']
            assert client.get(address+path, timeout=3).status_code == 404
            nas.check_download(address+'/'+replacement['key']+'/Yunjian.conf', first)
    print('PASS: generated service on loopback, fixed URL, refresh, stale content, restart and revocation')


if __name__ == '__main__':
    main()
