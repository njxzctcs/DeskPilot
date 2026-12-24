import os, sys, time, ctypes
from pathlib import Path

Path("work").mkdir(exist_ok=True)
os.environ["DP_DATA"] = str(Path("work/nativelab").resolve())
sys.path.insert(0, "src")
from main import *

setup()
k = api(dict(cmd="create", name="native" + ident(), size="1280x800", browser="chrome"))


def do(cmd, **kw):
    return api(dict(cmd=cmd, id=k, **kw))


def run(op, **kw):
    r = do("run", steps=[dict(op=op, **kw)])
    print(op, r["text"][:300])
    return r["text"]


f = ctypes.windll.user32.GetForegroundWindow()
try:
    do("start")
    do("manual")
    do("launch", path=str(Path("work/DpTest.exe").resolve()))
    time.sleep(0.45)
    run("list_windows")
    run("click", x=80, y=90)
    run("type_text", text="测试123")
    time.sleep(0.35)
    assert "测试123" in run("list_windows")
    print("foreground unchanged", f == ctypes.windll.user32.GetForegroundWindow())
    do("stop")
    do("start")
    do("manual")
    run("list_windows")
finally:
    if spaces[k].online:
        do("stop")
    do("delete")
