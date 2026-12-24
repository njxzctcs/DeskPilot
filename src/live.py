"""Per-workspace Chrome input and demand-driven screencast."""

import json, time, re, socket
from pathlib import Path
import websocket


def send(ws, seq, method, **params):
    ws.send(json.dumps(dict(id=seq, method=method, params=params), ensure_ascii=False))


def request(ws, method, **params):
    send(ws, 1, method, **params)
    for _ in range(100):
        msg = json.loads(ws.recv())
        if msg.get("id") == 1:
            if msg.get("error"):
                raise ValueError(msg["error"]["message"])
            return msg["result"]
    raise ValueError("Chrome 未响应")


def connect(s, tid):
    # The engine resolves only browsers owned by the workspace job.
    with s.io:
        s.access(None, False)
        rows = s.call("browser_targets")[0]["browsers"]
        tabs = [
            (b["port"], t["target_id"])
            for b in rows
            if b.get("running")
            for t in b["targets"]
        ]
        if not tid and len(tabs) == 1:
            tid = tabs[0][1]
        for port, name in tabs:
            if name == tid and re.fullmatch("[a-fA-F0-9]+", name):
                return websocket.create_connection(
                    f"ws://127.0.0.1:{int(port)}/devtools/page/{name}",
                    timeout=3,
                    suppress_origin=True,
                    http_no_proxy=["127.0.0.1"],
                    skip_utf8_validation=True,
                )
    raise ValueError("请切换到浏览器页面并刷新，目标标签页已变化")


KEYS = {
    "select": ("a", "KeyA", 65),
    "delete": ("Delete", "Delete", 46),
    "backspace": ("Backspace", "Backspace", 8),
    "enter": ("Enter", "Enter", 13),
    "tab": ("Tab", "Tab", 9),
    "left": ("ArrowLeft", "ArrowLeft", 37),
    "right": ("ArrowRight", "ArrowRight", 39),
    "up": ("ArrowUp", "ArrowUp", 38),
    "down": ("ArrowDown", "ArrowDown", 40),
    "home": ("Home", "Home", 36),
    "end": ("End", "End", 35),
    "pageup": ("PageUp", "PageUp", 33),
    "pagedown": ("PageDown", "PageDown", 34),
    "esc": ("Escape", "Escape", 27),
}


def edit(s, p):
    action = p["action"]
    s.access(None)
    rev = p.get("rev", s.rev)
    ws = connect(s, p.get("target"))
    try:
        with s.io:

            def guard():
                s.access(None)
                if rev != s.rev:
                    raise ValueError("控制权已变化")

            def press(key):
                guard()
                name, code, vk = KEYS[key]
                args = dict(
                    key=name,
                    code=code,
                    windowsVirtualKeyCode=vk,
                    modifiers=2 if key == "select" else (8 if p.get("shift") else 0),
                )
                request(
                    ws,
                    "Input.dispatchKeyEvent",
                    type="keyDown" if key == "enter" else "rawKeyDown",
                    **args,
                    **({"text": "\r"} if key == "enter" else {}),
                )
                request(ws, "Input.dispatchKeyEvent", type="keyUp", **args)

            guard()
            if action in ("new", "activate", "close", "back", "forward", "reload"):
                tid = p["target"]
                if not tid:
                    raise ValueError("请先打开网页")
                if action == "new":
                    tid = request(ws, "Target.createTarget", url="about:blank")["targetId"]
                elif action == "activate":
                    request(ws, "Target.activateTarget", targetId=tid)
                elif action == "close":
                    request(ws, "Target.closeTarget", targetId=tid)
                    tid = None
                elif action == "reload":
                    request(ws, "Page.reload")
                else:
                    history = request(ws, "Page.getNavigationHistory")
                    index = history["currentIndex"] + (-1 if action == "back" else 1)
                    if not 0 <= index < len(history["entries"]):
                        raise ValueError("没有更多历史记录")
                    guard()
                    request(ws, "Page.navigateToHistoryEntry", entryId=history["entries"][index]["id"])
                s.note("用户 · " + action)
                return {"target": tid}
            if action == "copy":
                selection = request(ws, "Runtime.evaluate", returnByValue=True,
                    expression="""(()=>{const e=document.activeElement;
                    if(e?.type==='password')return '';
                    return (typeof e?.selectionStart==='number'?
                    e.value.slice(e.selectionStart,e.selectionEnd):String(getSelection())).slice(0,50000)})()""")
                guard()
                text = selection["result"].get("value")
                if not text:
                    raise ValueError("请先选中普通文本")
                return {"selection":text}
            if action in ("undo","redo"):
                request(ws,"Input.dispatchKeyEvent",type="rawKeyDown",key="z",code="KeyZ",
                        modifiers=2 if action=="undo" else 10,windowsVirtualKeyCode=90,
                        commands=[action])
                request(ws,"Input.dispatchKeyEvent",type="keyUp",key="z",code="KeyZ",windowsVirtualKeyCode=90)
                return {"text":"OK"}
            if action == "gesture":
                points = p["points"]
                if not 1 <= len(points) <= 36:
                    raise ValueError("拖动路径无效")
                button = "right" if p.get("right") else "left"
                count = 2 if p.get("double") else 1
                def mouse(kind, point):
                    request(ws,"Input.dispatchMouseEvent",type=kind,button=button,
                            buttons=0 if kind=="mouseReleased" else (2 if button=="right" else 1),
                            clickCount=count if kind!="mouseMoved" else 0,
                            x=int(point["x"]),y=int(point["y"]))
                mouse("mousePressed",points[0])
                last=points[0]
                try:
                    for point in points[1:]:
                        guard()
                        mouse("mouseMoved",point)
                        last=point
                finally:
                    mouse("mouseReleased",last)
                return {"text":"OK"}
            if action == "wheel":
                x, y, dy = (int(p[k]) for k in ("x", "y", "delta"))
                if not (0 <= x <= 8192 and 0 <= y <= 8192 and abs(dy) <= 4096):
                    raise ValueError("滚动参数无效")
                request(ws, "Input.dispatchMouseEvent", type="mouseWheel",
                        x=x, y=y, deltaX=0, deltaY=dy)
                return {"text": "OK"}
            if action in (
                "select",
                "clear",
                "replace",
                "insert",
                "backspace",
                "delete",
            ):
                ok = request(
                    ws,
                    "Runtime.evaluate",
                    expression="""(()=>{let e=document.activeElement;while(e?.shadowRoot?.activeElement)e=e.shadowRoot.activeElement;return !!e&&!e.disabled&&!e.readOnly&&(e.isContentEditable||e.tagName==='TEXTAREA'||(e.tagName==='INPUT'&&['text','search','email','password','tel','url','number'].includes(e.type)))})()""",
                    returnByValue=True,
                )
                if not ok["result"].get("value"):
                    raise ValueError("请先点击网页里可编辑的输入框")
            if action in ("clear", "replace"):
                press("select")
            if action in ("insert", "replace"):
                guard()
                if not p.get("text"):
                    raise ValueError("请输入文字")
                request(ws, "Input.insertText", text=p["text"])
            elif action == "clear":
                press("backspace")
            else:
                press(action)
            s.note("用户 · " + action)
            return {"text": "OK"}
    finally:
        ws.close(timeout=0.1)


def stream(h, s, p):
    fps = p.get("fps", 30)
    if fps not in (3, 6, 15, 30):
        raise ValueError("预览帧率不支持")
    revision = p.get("rev", s.rev)
    ws = connect(s, p.get("target"))
    try:
        viewport = request(ws, "Page.getLayoutMetrics")["cssLayoutViewport"]
        h.send_response(200)
        h.send_header("Content-Type", "application/x-ndjson")
        h.send_header("Cache-Control", "no-store")
        h.send_header("Connection", "close")
        h.end_headers()
        h.close_connection = True

        def emit(data):
            h.wfile.write((json.dumps(data, separators=(",", ":")) + "\n").encode())

        try:
            send(
                ws,
                1,
                "Page.startScreencast",
                format="jpeg",
                quality=70,
                maxWidth=1280,
                maxHeight=900,
                everyNthFrame=1,
            )
            seq = 2
            last = 0
            quality = 70
            slow = fast = 0
            ws.settimeout(1.0)
            while s.online and not s.transition and revision == s.rev:
                try:
                    msg = json.loads(ws.recv())
                except websocket.WebSocketTimeoutException:
                    emit({})
                    continue
                if "error" in msg:
                    break
                if msg.get("method") != "Page.screencastFrame":
                    continue
                args = msg["params"]
                time.sleep(max(0, last + 1 / fps - time.monotonic()))
                if revision != s.rev or s.transition:
                    break
                last = time.monotonic()
                emit(
                    dict(
                        jpg=args["data"],
                        width=viewport["clientWidth"],
                        height=viewport["clientHeight"],
                    )
                )
                send(ws, seq, "Page.screencastFrameAck", sessionId=args["sessionId"])
                seq += 1
                # A slow consumer should not force sustained high quality encoding.
                if fps >= 15:
                    blocked = time.monotonic() - last > 0.6 / fps
                    slow = slow + 1 if blocked else 0
                    fast = 0 if blocked else fast + 1
                    if (slow >= 4 and quality > 50) or (fast >= 150 and quality < 70):
                        quality += -10 if blocked else 10
                        send(ws, seq, "Page.startScreencast", format="jpeg",
                             quality=quality, maxWidth=1280, maxHeight=900, everyNthFrame=1)
                        seq += 1
                        slow = fast = 0
        except (OSError, ValueError, websocket.WebSocketException):
            pass
    finally:
        try:
            send(ws, 0, "Page.stopScreencast")
        except Exception:
            pass
        ws.close(timeout=0.1)


def native_edit(s, p):
    # Run on a disposable thread attached to this workspace only.
    import ctypes as c
    import ctypes.wintypes as w
    from concurrent.futures import ThreadPoolExecutor

    op = p["action"]
    rev = p.get("rev", s.rev)

    def apply():
        u = c.WinDLL("user32", use_last_error=True)
        H = w.HWND
        u.OpenDesktopW.restype = H
        u.GetAncestor.restype = H
        d = u.OpenDesktopW("agentws-" + s.id, 0, False, 1 | 64)
        if not d:
            raise ValueError("找不到隐藏桌面")
        try:
            if not u.SetThreadDesktop(H(d)):
                raise ValueError("无法关联隐藏桌面")

            class Info(c.Structure):
                _fields_ = (
                    [("size", w.DWORD), ("flags", w.DWORD)]
                    + [(n, H) for n in "active focus capture menu move caret".split()]
                    + [("rect", w.RECT)]
                )

            def check():
                s.access(None)
                if rev != s.rev:
                    raise ValueError("已暂停")
                roots = []

                @c.WINFUNCTYPE(w.BOOL, H, w.LPARAM)
                def collect(hwnd, _):
                    if hwnd in allowed and u.IsWindowVisible(H(hwnd)):
                        roots.append(hwnd)
                    return True

                if not u.EnumDesktopWindows(H(d), collect, 0):
                    raise ValueError("无法确认桌面窗口")
                for root in roots:
                    pid = w.DWORD()
                    tid = u.GetWindowThreadProcessId(H(root), c.byref(pid))
                    if not tid or pid.value != allowed[root]:
                        continue
                    info = Info()
                    info.size = c.sizeof(Info)
                    if not u.GetGUIThreadInfo(tid, c.byref(info)) or not info.focus:
                        continue
                    child = H(info.focus)
                    if (
                        u.GetAncestor(child, 2) != root
                        or u.GetWindowThreadProcessId(child, None) != tid
                    ):
                        continue
                    buf = c.create_unicode_buffer(256)
                    u.GetClassNameW(child, buf, 256)
                    if re.fullmatch(
                        r"(?:edit|richedit\w*|windowsforms\d+\.edit\..+)",
                        buf.value,
                        re.I,
                    ):
                        return info.focus
                    break
                raise ValueError(
                    "未确认标准文本框。Chrome 请切换到「适配网页」再编辑。"
                )

            dest = check()

            def sendmsg(msg, a, b):
                if check() != dest or not u.SendMessageTimeoutW(
                    H(dest), msg, a, b, 2, 800, None
                ):
                    raise ValueError("输入框已切换或无响应")

            if op not in ("select", "clear", "replace"):
                raise ValueError("不支持该操作")
            sendmsg(0xB1, 0, -1)
            if op != "select":
                sendmsg(0xC2, 1, c.c_wchar_p(p["text"] if op == "replace" else ""))
            return {"text": "OK"}
        finally:
            # The desktop handle is closed by the caller after the thread exits.
            handles.append(d)

    handles = []
    with s.io:
        s.access(None)
        rows = s.call("list_windows")[0]["windows"]
        allowed = {
            t["window_id"]: t["pid"] for t in rows if t.get("visible") and t.get("pid")
        }
        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                v = executor.submit(apply).result()
                s.note("用户 · " + op)
                return v
        finally:
            for handle in handles:
                c.windll.user32.CloseDesktop(w.HWND(handle))
