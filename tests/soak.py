"""Exercise only disposable test workspaces on a private port and data directory."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.request

import psutil

parser = argparse.ArgumentParser()
parser.add_argument("--seconds", type=int, default=28800)
parser.add_argument("--switches", type=int, default=100)
args = parser.parse_args()
exe = Path(os.environ.get("TEST_EXE", "dist06a2/app/DeskPilot.exe")).resolve(strict=True)
Path("work").mkdir(exist_ok=True)
base = Path(tempfile.mkdtemp(dir="work", prefix="soak-")).resolve()
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
env = dict(os.environ, DP_PORT=str(port), DP_DATA=str(base))
proc = subprocess.Popen([exe, "--test"], env=env, creationflags=0x8000000)
ps = psutil.Process(proc.pid)
owned = []
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(cmd, key="", reject=False, **kwargs):
    payload = json.dumps(dict(cmd=cmd, id=key, **kwargs)).encode()
    req = urllib.request.Request(
        cfg["url"], payload, {"Authorization": "Bearer " + cfg["admin"]}
    )
    with opener.open(req, timeout=45) as r:
        result = json.load(r)
    if reject:
        assert "控制状态已改变" in result.get("error", ""), result
        return
    assert "data" in result, result.get("error")
    return result["data"]


try:
    for _ in range(150):
        if (base / "connection.json").exists():
            break
        time.sleep(0.1)
    cfg = json.loads((base / "connection.json").read_text())
    assert cfg["url"] == f"http://127.0.0.1:{port}" and call("state") == []
    for name in ["left", "right"]:
        key = call("create", name=name, size="1280x800", browser="chrome")
        call("start", key)
        owned.append(key)
        call("manual", key)
        call("run", key, steps=[dict(op="clip_set", text=name)])
    for i in range(args.switches):
        key = owned[i % 2]
        old = next(x["revision"] for x in call("state") if x["id"] == key)
        call("ai", key)
        call("manual", key)
        call(
            "run", key, reject=True, rev=old, steps=[dict(op="clip_set", text="stale")]
        )
        for k, name in zip(owned, ("left", "right")):
            assert (
                json.loads(call("run", k, steps=[dict(op="clip_get")])["text"]) == name
            )
    print("stale request rejection PASS", args.switches, flush=True)
    call("run", owned[0], steps=[dict(op="open_browser", url="about:blank")])
    start = time.monotonic()
    while True:
        elapsed = time.monotonic() - start
        for k in owned:
            call("run", k, steps=[dict(op="list_windows")])
        snap = call("run", owned[0], steps=[dict(op="browser_snapshot")])
        assert json.loads(snap["text"])["url"] == "about:blank"
        print(
            "seconds",
            int(elapsed),
            "service MiB",
            round(ps.memory_info().rss / 1048576, 2),
            "handles",
            ps.num_handles(),
            "children",
            len(ps.children(recursive=True)),
            flush=True,
        )
        if elapsed >= args.seconds or (base / "stop").exists():
            break
        time.sleep(min(60, args.seconds - elapsed))
finally:
    try:
        for key in owned:
            call("stop", key)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
print("completed", round(elapsed), flush=True)
