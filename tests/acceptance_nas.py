"""QNAP acceptance test. No live data mount, no host ports, no external networking."""
from pathlib import Path
import os
import subprocess
import secrets
import sys

image = "sha256:dc1235b7d0e5490b3bb8d03facab251ae878431821a763a12cf8bdf720efa918"
patch = "/share/Container/metacubexd-aio/mihomo-startup-60s.nitro.mjs"
name = "yj-isolated-" + secrets.token_hex(6)
ssh = ["ssh.exe", "-T", "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes",
       "-o", "ConnectTimeout=9", "-p", os.environ["YJ_TEST_PORT"], os.environ["YJ_TEST_SSH"]]
docker = 'd=$(getcfg container-station Install_Path -f /etc/config/qpkg.conf)/bin/docker; '


def remote(command, data=b""):
    subprocess.run(ssh + [docker + command], input=data, timeout=100, check=True)


runner = Path(__file__).with_suffix(".cjs").read_bytes()
if "--integration" in sys.argv:
    import json
    import tempfile
    sys.path.insert(0, str(Path('backend').resolve()))
    import ai_nas
    from catalog import digest

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        profiles = [dict(type='remote', name=k, uid=k, url='https://mock.invalid/'+k) for k in 'AB']
        (root/'profiles.yaml').write_text(json.dumps({'items': profiles}), encoding='utf8')
        nodes = [dict(name=n, profile_name=k, profile_id=digest([str(root), k])[:24])
                 for k, n in [('A', '台'), ('B', '台'), ('A', '日')]]
        plan = ai_nas.make_plan(root, nodes, 'ChatGPT')
        assert 'mock.invalid' not in json.dumps(plan)
        runner = b'const generated=' + json.dumps(plan).encode() + b';\n' + runner
    runner = Path("backend/nas_agent.cjs").read_bytes() + b"\n" + runner
remote(f'test "$(sha256sum {patch} | cut -c1-64)" = c88d6aa2d70351bd0dedbadacff006a42de990dc3234e736fb3bf6486fba0e2b && '
       f'"$d" run -d --name {name} --pull never --network none --no-healthcheck '
       f'--memory 320m --cpus 0.75 --pids-limit 128 --cap-drop ALL --security-opt no-new-privileges '
       f'-v {patch}:/app/server/chunks/nitro/nitro.mjs:ro -e CONTROL_TOKEN=isolated-only {image}')
try:
    for phase in ("initial", "restart"):
        if phase == "restart":
            remote(f'"$d" restart -t 5 {name}')
        remote(f'"$d" exec -i {name} node - {phase}', runner)
except Exception:
    remote(f'"$d" logs --tail 14 {name}')
    raise
finally:
    remote(f'"$d" rm -fv {name}')
