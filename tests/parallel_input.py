"""Short two-desktop regression, no clipboard reads or physical input."""
import ctypes as c, os, sys, tempfile, threading, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, "src")
Path("work").mkdir(exist_ok=True)
os.environ["DP_DATA"] = tempfile.mkdtemp(dir="work")
import main as m
m.setup()
u=c.windll.user32
u.GetForegroundWindow.restype=c.c_void_p
done=threading.Event()
samples=[]
def monitor():
    while not done.is_set():
        hwnd=u.GetForegroundWindow()
        pid=c.c_ulong()
        u.GetWindowThreadProcessId(c.c_void_p(hwnd),c.byref(pid))
        samples.append((hwnd,pid.value,u.GetClipboardSequenceNumber()))
        done.wait(.01)

def run(sid,op,**kw):
    return m.api(dict(cmd="run",steps=[dict(op=op,**kw)],full=True),sid)["text"]

def exercise(sid):
    for i in range(12):
        run(sid,"click",x=80,y=90)
        run(sid,"key",key="end")
        run(sid,"type_text",text=sid)
    assert "Result "+sid*12 in run(sid,"list_windows")

thread=threading.Thread(target=monitor)
thread.start()
pids=set()
try:
    for sid in ["Alpha","Beta"]:
        k=m.api(dict(cmd="create",name=sid,size="1280x800",browser="chrome"))
        for cmd in ("start","manual"):
            m.api(dict(cmd=cmd,id=k))
        m.api(dict(cmd="launch",id=k,path=str(Path("work/DpTest.exe").resolve())))
        time.sleep(.35)
        s=m.spaces[k]
        pids.update(w["pid"] for w in s.call("list_windows")[0]["windows"] if w["title"]=="DeskPilot Test")
        m.api(dict(cmd="ai",id=k))
        m.api(dict(cmd="bind",id=k),sid)
    assert len(pids)==2
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(exercise,["Alpha","Beta"]))
    print("distinct input PASS")
finally:
    for s in m.spaces.values():
        if s.online:
            m.api(dict(cmd="stop",id=s.id))
    done.set()
    thread.join()
    print("samples",len(samples),"foreground values",len(set(h for h,_,_ in samples)),
          "clipboard sequence values",len(set(n for _,_,n in samples)),
          "test foreground samples",sum(p in pids for _,p,_ in samples))
    assert not any(p in pids for _,p,_ in samples)
