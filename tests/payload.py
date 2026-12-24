"""Measure MCP browser_snapshot payloads on a local form (requires tiktoken)."""

import os, sys, tempfile, threading, http.server, json
from pathlib import Path
import tiktoken

enc = tiktoken.get_encoding("o200k_base")
Path("work").mkdir(exist_ok=True)
os.environ["DP_DATA"] = tempfile.mkdtemp(dir="work")
sys.path.insert(0, "src")
from main import setup, api, dump


class Form(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html;charset=utf-8")
        self.end_headers()
        text = "<title>Workspace</title><h1>Project list</h1>"
        for i in range(8):
            text += f'<input id="field{i}" placeholder="Project {i}"><a href="/{i}">View {i}</a>'
        self.wfile.write(text.encode())


setup()
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Form)
threading.Thread(target=server.serve_forever, daemon=True).start()
k = api(dict(cmd="create", name="payload", size="1280x800", browser="chrome"))
api(dict(cmd="start", id=k))
try:
    api(dict(cmd="ai", id=k))
    api(dict(cmd="bind", id=k), "test")
    api(
        dict(
            cmd="run",
            steps=[
                dict(op="open_browser", url=f"http://127.0.0.1:{server.server_port}/")
            ],
        ),
        "test",
    )

    def read(**kw):
        return api(dict(cmd="run", steps=[dict(op="browser_snapshot")], **kw), "test")[
            "text"
        ]

    compact = read()
    full = read(full=True)
    assert read() == "UNCHANGED"
    body = read(fields=["text"])
    assert json.loads(body) == {"text": json.loads(full)["text"]}
    assert read(fields=["text"]) == "UNCHANGED"
    assert json.loads(compact)["inputs"][0]["id"] == "field0"
    assert "View 7" in json.loads(body)["text"]
    assert len(json.loads(compact)["links"]) == 8
    print(
        "o200k_base full, compact, text-only:",
        *(len(enc.encode(x)) for x in (full, compact, body)),
    )
finally:
    api(dict(cmd="stop", id=k))
    server.shutdown()
