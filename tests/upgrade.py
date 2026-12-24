"""Upgrade a disposable 0.3 profile and verify settings, storage and cookies."""

import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"""<body>test<script>
        if(location.pathname==='/set'){
            localStorage.verify='stored';
            document.cookie='demo=persist; Path=/; Max-Age=600';
        }
        document.title=localStorage.verify+'-'+document.cookie;
        </script>""")


if len(sys.argv) != 3:
    raise SystemExit("usage: upgrade.py OLD_EXE NEW_EXE")
Path("work").mkdir(exist_ok=True)
base = Path(tempfile.mkdtemp(dir="work", prefix="upgrade-")).resolve()
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
threading.Thread(target=server.serve_forever, daemon=True).start()
for version, exe in enumerate(sys.argv[1:3]):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    old = (base / "connection.json").read_bytes() if version else None
    proc = subprocess.Popen(
        [exe, "--test"],
        env=dict(os.environ, DP_PORT=str(port), DP_DATA=str(base)),
        creationflags=0x8000000,
    )
    online = False
    try:
        for _ in range(100):
            if (base / "connection.json").exists() and (
                base / "connection.json"
            ).read_bytes() != old:
                break
            time.sleep(0.1)
        config = json.loads((base / "connection.json").read_text())
        assert config["url"] == f"http://127.0.0.1:{port}"

        def call(cmd, **params):
            req = urllib.request.Request(
                config["url"],
                json.dumps(dict(cmd=cmd, **params)).encode(),
                {"Authorization": "Bearer " + config["admin"]},
            )
            with urllib.request.urlopen(req, timeout=45) as response:
                v = json.load(response)
                assert "data" in v, v.get("error")
                return v["data"]

        if not version:
            k = call("create", name="Upgrade", size="1280x800", browser="chrome")
            call("save_flow", id=k, name="test", steps=[dict(op="list_windows")])
        row = call("state")[0]
        assert (
            row["id"] == k
            and row["flows"]["test"] == [dict(op="list_windows")]
            and not row["online"]
        )
        call("start", id=k)
        online = True
        call("manual", id=k)
        url = f"http://127.0.0.1:{server.server_port}/" + ("read" if version else "set")
        call("run", id=k, steps=[dict(op="open_browser", url=url)])
        time.sleep(1)
        snap = json.loads(
            call("run", id=k, steps=[dict(op="browser_snapshot")])["text"]
        )
        assert snap["title"] == "stored-demo=persist", snap["title"]
        print(
            "PASS",
            version,
            "workspace settings, flow, localStorage and persistent test cookie",
        )
    finally:
        try:
            if online:
                call("stop", id=k)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
server.shutdown()
