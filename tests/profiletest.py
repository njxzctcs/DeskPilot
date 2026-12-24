import os, sys, time, concurrent.futures as cf
from pathlib import Path

Path("work").mkdir(exist_ok=True)
os.environ["DP_DATA"] = str(Path("work/lab" + str(time.time_ns())).resolve())
sys.path.insert(0, "src")
from main import *

setup()


def check(i):
    sid = str(i)
    k = api(dict(cmd="create", name="demo" + sid, size="1280x800", browser="chrome"))

    def do(cmd, **kw):
        return api(dict(cmd=cmd, id=k, **kw))

    def run(op, **kw):
        r = api(dict(cmd="run", steps=[dict(op=op, **kw)]), sid)
        print(i, op, r["text"][:180], len((r["image"] or {}).get("data", "")))
        return r

    try:
        do("start")
        do("ai")
        api(dict(cmd="bind", id=k), sid)
        try:
            api(dict(cmd="bind", id=k), "bad")
            raise Exception("duplicate owner")
        except ValueError:
            pass
        run("open_browser", url=f"http://127.0.0.1:{port}/")
        run("browser_type", selector="#a", text="桌面" + sid)
        run("browser_click", selector="button")
        assert "桌面" + sid in run("browser_snapshot")["text"]
        assert run("browser_snapshot")["text"] == "UNCHANGED"
        run("screenshot")
        run("browser_screenshot")
        time.sleep(1.2)
        do("stop")
        do("start")
        do("ai")
        api(dict(cmd="bind", id=k), sid)
        run("open_browser", url=f"http://127.0.0.1:{port}/")
        time.sleep(0.5)
        assert "桌面" + sid in run("browser_snapshot")["text"]
        do("manual")
        try:
            run("type_text", text="err")
            raise Exception("takeover")
        except ValueError:
            pass
    finally:
        do("stop")
        do("delete")


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html;charset=utf-8")
        self.end_headers()
        self.wfile.write(
            b'<input id=a><button onclick="localStorage.saved=document.title=document.body.innerText=document.querySelector(\'#a\').value">test</button><script>document.title=localStorage.saved||""</script>'
        )


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
port = srv.server_port
threading.Thread(target=srv.serve_forever, daemon=True).start()
with cf.ThreadPoolExecutor(5) as pool:
    list(pool.map(check, range(1, 6)))
