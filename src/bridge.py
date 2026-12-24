import json, subprocess, sys, os, threading
from pathlib import Path


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


class Engine:
    def __init__(self, path):
        self.p = subprocess.Popen(
            [str(path), "mcp"],
            stdout=subprocess.PIPE,
            stdin=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={
                **os.environ,
                "LOCALAPPDATA": os.environ.get(
                    "DP_ENGINE_DATA", os.environ["LOCALAPPDATA"]
                ),
            },
            creationflags=0x8000000,
        )
        self.lock = threading.Lock()
        self.id = 0
        self.rpc(
            "initialize",
            dict(
                protocolVersion="2025-06-18",
                capabilities={},
                clientInfo=dict(name="DeskPilot", version="0.3.0"),
            ),
        )
        self.send(dict(jsonrpc="2.0", method="notifications/initialized"))

    def send(self, x):
        self.p.stdin.write((dump(x) + "\n").encode())
        self.p.stdin.flush()

    def rpc(self, m, p):
        with self.lock:
            self.id += 1
            self.send(dict(jsonrpc="2.0", method=m, params=p, id=self.id))
            while True:
                buf = self.p.stdout.readline()
                if not buf:
                    raise RuntimeError("引擎已断开")
                x = json.loads(buf)
                if x.get("id") == self.id:
                    if "error" in x:
                        raise ValueError(x["error"]["message"])
                    return x["result"]

    def call(self, name, **args):
        r = self.rpc("tools/call", dict(name="workspace_" + name, arguments=args))
        t = next((c["text"] for c in r["content"] if c["type"] == "text"), "{}")
        if r.get("isError"):
            raise ValueError(t[:400])
        try:
            v = json.loads(t)
        except ValueError:
            v = t
        return v, next((c for c in r["content"] if c["type"] == "image"), None)

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(2)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()


if __name__ == "__main__":
    e = Engine(sys.argv[1])
    tools = {t["name"]: t["inputSchema"] for t in e.rpc("tools/list", {})["tools"]}
    Path("work/tools.json").write_text(dump(tools), encoding="utf8")
    for k, v in tools.items():
        if any(
            w in k
            for w in (
                "browser",
                "shot",
                "click",
                "type",
                "key",
                "start",
                "list",
                "observe",
                "capture",
                "control",
                "stop",
                "scroll",
                "window",
                "inspect",
                "launch",
            )
        ):
            print(k, ",".join(v.get("properties", {})))
    e.close()
