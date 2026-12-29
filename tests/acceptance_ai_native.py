"""Run from the project directory. Only simulated HTTP feeds and a separate loopback Mihomo."""

import json
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
import requests
import yaml
from acceptance_ai_failover import Proxy, ThreadingHTTPServer, port, BaseHTTPRequestHandler, GROUP, SELECTOR

from test_ai_failover import Fixture
from ai_failover import AIFailover
from ai_switches import SwitchRecorder
from ai_routes import alias
from clash_control import ClashControl
from store import Store
from subscriptions import read_yaml, extract_nodes
import ai_native


servers = []


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    servers.append(server)
    return server


def node(i, name):
    return dict(name=name, server="127.0.0.1", type="http", port=servers[i].server_port)


class Source(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        key = self.path[1:]
        reads[key] += 1
        if feeds[key] is None:
            self.send_error(503)
            return
        body = yaml.safe_dump(dict(proxies=feeds[key]), allow_unicode=True).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class MeasuredProxy(Proxy):
    def do_GET(self):
        self.server.requests += 1
        super().do_GET()


for i in range(6):
    proxy = serve(MeasuredProxy)
    proxy.requests = 0
    proxy.online = True
    proxy.label = str(i)
feed = serve(Source)
extra = node(5, "extra")
feeds = {
    "A": [extra, node(2, "2"), node(0, "one.+[🇰🇷]" + chr(96))],
    "B": [node(1, "one.+[🇰🇷]" + chr(96)), extra],
    "C": [extra, node(3, "3")],
}
reads = dict.fromkeys(feeds, 0)
order = ["one.+[🇰🇷]`（A）", "one.+[🇰🇷]`（B）", "2（A）", "3（C）"]
url = f"http://127.0.0.1:{servers[5].server_port}/test"


def generate(home):
    fixture = Fixture(home)
    for record, key in zip(fixture.records["items"][1:], feeds):
        record.update(type="remote", name=key, url=f"http://127.0.0.1:{feed.server_port}/" + key)
        (home / "profiles" / record["file"]).write_text(
            json.dumps({"proxies": feeds[key]}, ensure_ascii=False), encoding="utf8"
        )
    (home / "profiles.yaml").write_text(json.dumps(fixture.records), encoding="utf8")
    fixture.sub.scan()
    for source in fixture.sub.items.values():
        source["nodes"] = extract_nodes(read_yaml(source["cache"]), source, source["source_root"])
    fixture.request = versioned(fixture.request)
    ids = {alias(n): n["id"] for n in fixture.sub.nodes()}

    def act(action, **kw):
        return fixture.feature.run(
            dict(action=action, confirm=True, revision=fixture.feature.run({})["revision"], **kw)
        )

    act("save", ids=[ids[n] for n in order])
    act("install")
    base = {
        "proxy-groups": [{"name": SELECTOR, "type": "select", "proxies": ["DIRECT"]}],
        "rules": ["MATCH," + SELECTOR],
    }
    script = (
        fixture.script.read_bytes()
        + b"\nconsole.log(JSON.stringify(main("
        + json.dumps(base).encode()
        + b")));"
    )
    config = json.loads(subprocess.check_output(["node", "-"], input=script))
    assert config["rules"] == base["rules"] and config["proxy-groups"][0]["proxies"] == ["DIRECT", GROUP]
    assert len(config["proxy-providers"]) == 3
    for provider in config["proxy-providers"].values():
        assert provider["interval"] == 86400
        provider["interval"] = 2
    group = config["proxy-groups"][-1]
    assert group["interval"] == 60
    group.update(interval=1, url=url)
    config["proxy-groups"][0]["proxies"].reverse()
    config.update(
        {
            "mode": "rule",
            "external-controller": addr,
            "port": port(),
            "secret": secrets.token_hex(20),
            "profile": {"store-selected": False},
            "allow-lan": False,
            "tun": {"enable": False},
            "ipv6": False,
        }
    )
    return config


def versioned(request):
    def respond(method, path):
        if path == "/version":
            return {"version": "v1.19.35"}
        return request(method, path)

    return respond


addr = "127.0.0.1:" + str(port())
with tempfile.TemporaryDirectory(dir="test-results") as temp:
    cfg = generate(Path(temp).resolve())
    published = AIFailover._path(Path(temp).resolve()).read_bytes()
admin = requests.Session()
admin.trust_env = False
admin.headers["Authorization"] = "Bearer " + cfg["secret"]
client = requests.Session()
client.trust_env = False
client.proxies = {"http": "http://127.0.0.1:" + str(cfg["port"])}
exe = sys.argv[1] if len(sys.argv) > 1 else "resources/engine/mihomo.exe"


def check(expected, label, desc):
    start = time.monotonic()
    last = None
    while time.monotonic() - start < 8:
        assert proc.poll() is None, (runtime / "log").read_text(encoding="utf8")[-600:]
        try:
            groups = admin.get("http://" + addr + "/proxies", timeout=0.3).json()["proxies"]
            g = groups[GROUP]
            last = g["all"], g["now"]
            if g["all"] == expected and g["now"] == (order[1] if label == 1 else expected[0]):
                if label is None:
                    try:
                        assert client.get(url, timeout=1).status_code != 204
                    except requests.RequestException:
                        pass
                else:
                    route = client.get(url, timeout=1).headers.get("X-Route")
                    last = last, route
                    if route != str(label):
                        time.sleep(0.1)
                        continue

                class Controller:
                    def request(self, method, path):
                        assert method == "GET"
                        return admin.get("http://" + addr + path, timeout=2).json()

                controller = Controller()
                ai_native.check_core(controller)
                plan = [cfg["proxy-providers"], cfg["proxy-groups"][-1]]
                state = ai_native.runtime(plan, cfg, controller, g, order)
                assert state[0], state
                print("PASS", desc, round(time.monotonic() - start, 2), last, reads, flush=True)
                return
        except (KeyError, requests.RequestException):
            pass
        time.sleep(0.1)
    raise AssertionError((desc, last, reads, (runtime / "log").read_text(encoding="utf8")[-800:]))


with tempfile.TemporaryDirectory(dir="test-results") as temp:
    runtime = Path(temp).resolve()
    (runtime / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf8")
    (runtime / "clash-verge.yaml").write_bytes((runtime / "config.yaml").read_bytes())
    AIFailover._path(runtime).write_bytes(published)
    control = ClashControl(SimpleNamespace(roots=[runtime]))
    recorder = SwitchRecorder(AIFailover(runtime, control), Store(runtime / "history.sqlite3"))
    with (runtime / "log").open("wb") as log:
        proc = subprocess.Popen(
            [exe, "-d", str(runtime)],
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    try:
        check(order, 0, "start")
        feeds["A"] = [node(4, "one.+[🇰🇷]" + chr(96)), extra, node(2, "2")]
        check(order, 4, "changed address")
        recorder.poll()
        assert recorder.live["current"] == order[0]
        servers[4].online = False
        check(order, 1, "fallback")
        recorder.poll()
        assert recorder.live["current"] == order[1]
        servers[4].online = True
        check(order, 4, "recovery")
        recorder.poll()
        events = list(reversed(recorder.history()["events"]))
        assert [e["kind"] for e in events] == ["down", "backup", "up", "return"], events
        assert events[1]["node"] == order[1] and events[3]["node"] == order[0]
        assert events[2]["down_at"] == events[0]["at"]
        print("PASS: observed primary failure, cross-provider fallback, recovery and return")
        feeds["A"] = [node(2, "2"), extra]
        check(order[1:], 1, "deleted primary")
        recorder.poll()
        assert recorder.history()["events"][0]["kind"] == "plan"
        feeds["B"] = [extra]
        check(order[2:], 2, "deleted only selected member")
        feeds["A"] = [extra]
        feeds["C"] = [extra]
        check(["REJECT"], None, "all deleted")
        feeds["C"] = [node(3, "3")]
        check(order[-1:], 3, "C recovered")
        for failure in (None, []):
            feeds["C"] = failure
            before = reads["C"]
            deadline = time.monotonic() + 8
            while reads["C"] < before + 2:
                assert time.monotonic() < deadline
                time.sleep(0.1)
            check(order[-1:], 3, "preserve cache on invalid source")
        proc.terminate()
        proc.wait(timeout=5)
        with (runtime / "log").open("ab") as log:
            proc = subprocess.Popen(
                [exe, "-d", str(runtime)],
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        check(order[-1:], 3, "restart with cache")
        feeds["C"] = [extra]
        check(["REJECT"], None, "delete after restart")
        feeds["A"] = [node(4, "one.+[🇰🇷]" + chr(96)), extra, node(2, "2")]
        feeds["B"] = [node(1, "one.+[🇰🇷]" + chr(96)), extra]
        feeds["C"] = [extra, node(3, "3")]
        check(order, 4, "returned in original order")
        assert servers[5].requests == 0, "unselected or direct route used"
    finally:
        proc.terminate()
        proc.wait(timeout=5)

for server in servers:
    server.shutdown()
    server.server_close()
