"""Exercise the toolbar's workspace commands without switching any displays."""
import http.server, os, sys, tempfile, time, threading
from pathlib import Path

sys.path.insert(0,"src")
Path("work").mkdir(exist_ok=True)
os.environ["DP_DATA"]=tempfile.mkdtemp(dir="work")
import main as m

class LocalPage(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type","text/html")
        self.end_headers()
        self.wfile.write(b"<title>Toolbar</title>test")

server=http.server.ThreadingHTTPServer(("127.0.0.1",0), LocalPage)
threading.Thread(target=server.serve_forever,daemon=True).start()
root="http://127.0.0.1:"+str(server.server_port)
m.setup()
key=m.api(dict(cmd="create", name="toolbar", browser="chrome",size="1280x800"))
s=m.spaces[key]
def send(op, target="", value="", allow=False):
    return m.native_command(s,rev,dict(op=op,target=target,value=value,allow=allow))
def verify(tid, path):
    for _ in range(35):
        if any(t["id"]==tid and t["url"]==root+path for t in send("tabs")["tabs"]):
            return
        time.sleep(.1)
    raise AssertionError(path)
try:
    m.api(dict(cmd="start",id=key))
    m.api(dict(cmd="manual",id=key))
    s.transition="native"
    rev=s.rev
    with s.io:
        send("open",value=root+"/one")
        time.sleep(.6)
        first=send("tabs")["tabs"][0]["id"]
        verify(first,"/one")
        send("go",first,root+"/two")
        verify(first,"/two")
        send("back",first)
        verify(first,"/one")
        send("forward",first)
        verify(first,"/two")
        send("reload",first)
        second=send("new",first)["target"]
        send("go",second,root+"/three")
        verify(second,"/three")
        verify(first,"/two")
        send("activate",first)
        send("close",second)
        time.sleep(.5)
        assert len(send("tabs")["tabs"])==1
        print("tabs and navigation PASS")
        try:
            send("reload","deadbeef")
        except ValueError: pass
        else: raise AssertionError("invalid target")
        exe=Path("work/DpTest.exe").resolve(strict=True)
        send("exe",value=str(exe),allow=True)
        assert s.cfg["apps"][exe.name]==str(exe)
        send("revoke")
        assert not s.cfg["apps"]
        print("EXE and revoke PASS")
finally:
    s.transition=None
    if s.online:m.api(dict(cmd="stop",id=key))
    server.shutdown()
