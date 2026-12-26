from bridge import *
import secrets, time, base64, hashlib, webbrowser, urllib.request, http.server, collections, re, traceback
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else HERE.parent
DATA = Path(os.environ.get("DP_DATA", (ROOT.parent if ROOT.name.lower() == "app" else ROOT) / "data")).resolve()
DATA.mkdir(exist_ok=True, parents=True)
URL = "http://127.0.0.1:" + os.environ.get("DP_PORT", "8766")
ENGINE = HERE / "engine.exe"
CONFIG = DATA / "spaces.json"
TOKEN = DATA / "connection.json"
lock = threading.RLock()
spaces = {}
sessions = {}
admin = secrets.token_urlsafe()
agent = secrets.token_urlsafe()


def save(path, val):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(dump(val), encoding="utf8")
    tmp.replace(path)


def persist():
    save(CONFIG, {k: s.cfg for k, s in spaces.items()})


def require(b, msg):
    if not b:
        raise ValueError(msg)


def ident():
    return secrets.token_hex(6)


def getdir(id):
    return DATA / "agent-workspace-windows" / id


def load(path, default):
    return (
        json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default
    )


READ = "list_windows list_apps browser_snapshot browser_targets ui_read ui_tree ui_find screenshot browser_screenshot".split()
OPS = "browser_new_tab browser_close_tab open_browser browser_click browser_type browser_navigate click type_text key scroll focus_window move_window drag_window ui_invoke ui_set_value".split()


def setup():
    require(
        hashlib.sha256(ENGINE.read_bytes()).hexdigest()
        == "b440aa2344081d768ac0576df506e882475ba33566496c35ce8ba18a35de246e",
        "引擎校验失败",
    )
    os.environ["DP_ENGINE_DATA"] = str(DATA)
    os.environ.pop("AGENT_WORKSPACE_PERMISSIONS", None)
    global schema
    schema = load(HERE / "actions.json", {})
    for k, cfg in load(CONFIG, {}).items():
        require(re.fullmatch("dp[a-f0-9]{12}", k), "ID 无效")
        spaces[k] = Space(k, cfg)
    if spaces:
        e = Engine(ENGINE)
        try:
            for row in e.call("list")[0]["workspaces"]:
                if row["id"] in spaces and row["live"]:
                    s = spaces[row["id"]]
                    s.online = True
                    s.mode = "paused"
        finally:
            e.close()


def snapshot_result(v, fields=None):
    # Keep false/zero (e.g. an unchecked control) and all nonempty labels.
    if fields is not None:
        require(isinstance(fields, list) and fields and all(
            isinstance(k, str) and k in v for k in fields
        ), "快照字段无效")
        v = {k: v[k] for k in fields}
    else:
        v = {k: x for k, x in v.items() if x not in (None, "", [])}
    for key in ("inputs", "links"):
        if key in v:
            v[key] = [
                {k: val for k, val in row.items() if val not in (None, "")}
                if isinstance(row, dict) else row for row in v[key]
            ]
    return v


class Space:
    def __init__(self, id, cfg):
        self.id = id
        self.cfg = cfg
        self.online = False
        self.mode = "paused"
        self.owner = None
        self.io = threading.RLock()
        self.e = None
        self.history = collections.deque(maxlen=50)
        self.pointer = None
        self.clip = ""
        self.rev = 0
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.cache = {}
        self.transition = None
        self.report = None
        self.page = None
        self.busy = False
        self.allowed = False
        self.next_fit = 0

    def info(self):
        return dict(
            id=self.id,
            **self.cfg,
            online=self.online,
            mode=self.mode,
            owner=self.owner,
            allowed=self.allowed,
            pointer=self.pointer,
            history=list(self.history)[:12],
            busy=self.busy,
            draining=self.busy and self.running_rev != self.rev,
            report=self.report,
            page=self.page,
            transition=self.transition,
            revision=self.rev,
        )

    def note(self, txt):
        self.history.appendleft(time.strftime("%H:%M:%S") + "  " + txt)

    def change(self, mode):
        self.mode = mode
        self.cache.clear()
        self.rev += 1
        self.note({"ai": "允许 AI", "paused": "暂停", "manual": "人工接管"}[mode])

    def call(self, op, **args):
        if not self.e or self.e.p.poll() is not None:
            self.e = Engine(ENGINE)
        try:
            return self.pool.submit(self.e.call, op, id=self.id, **args).result(
                timeout=32
            )
        except TimeoutError:
            self.e.p.kill()
            self.e = None
            self.change("paused")
            raise ValueError("操作超时，已暂停，请检查窗口")

    def access(self, sid, write=True):
        require(self.online and not self.transition, "桌面未启动或正在切换状态")
        if sid:
            require(self.owner == sid and self.allowed, "尚未获得工作空间控制权")
            require(self.mode == "ai", "已暂停或人工接管")

        elif write:
            require(self.mode == "manual", "请先接管")

    def fit_chrome(self, windows=None):
        # Only repair managed Chrome frames, never arbitrary Chrome-like applications.
        windows = windows if windows is not None else self.call("list_windows")[0]["windows"]
        W, H = self.cfg["width"], self.cfg["height"]
        pids = None
        changed = False
        for w in windows:
            if w.get("class") != "Chrome_WidgetWin_1" or not w.get("title") or w.get("minimized"):
                continue
            width, height = min(W, w["width"]), min(H, w["height"])
            x, y = max(0, min(w["x"], W-width)), max(0, min(w["y"], H-height))
            if (x,y,width,height) == (w["x"],w["y"],w["width"],w["height"]):
                continue
            if pids is None:
                pids = {b["pid"] for b in self.call("browser_targets")[0]["browsers"] if b.get("running")}
            if w["pid"] in pids and not (self.busy and self.running_rev != self.rev):
                self.call("move_window", window_id=w["window_id"], x=x, y=y, width=width, height=height)
                changed = True
        return self.call("list_windows")[0]["windows"] if changed else windows

    def targets(self):
        return {t["target_id"]: b["pid"] for b in self.call("browser_targets")[0]["browsers"]
                if b.get("running") for t in b["targets"]}

    def tab(self, op, tid, url, sid):
        import live
        rev = self.rev
        before = self.targets()
        if op == "browser_new_tab" and not tid:
            require(len(set(before.values())) == 1, "请先打开浏览器或指定 target_id")
            tid = next(iter(before))
        require(tid in before, "请指定本工作空间有效的 target_id")
        ws = live.connect(self, tid)
        try:
            self.access(sid)
            require(self.rev == rev, "控制权已变化")
            if op == "browser_new_tab":
                tid = live.request(ws, "Target.createTarget", url=url)["targetId"]
                require(tid not in before, "未获得新标签页")
            else:
                require(live.request(ws, "Target.closeTarget", targetId=tid).get("success"), "关闭失败")
        finally:
            ws.close(timeout=0.1)
        for _ in range(25):
            self.access(sid)
            require(self.rev == rev, "控制权已变化")
            after = self.targets()
            if op == "browser_new_tab" and tid in after:
                require(set(after) == set(before)|{tid}, "标签页并发变化，请重新读取 browser_targets")
                self.page = tid
                break
            if op == "browser_close_tab" and tid not in after:
                if self.page == tid:
                    self.page = None
                break
            time.sleep(.08)
        else:
            raise ValueError("标签页变化未确认，请先检查 browser_targets 再重试")
        self.fit_chrome()
        self.note((sid or "用户")+" · "+op)
        self.cache.clear()
        return dict(ok=True, target_id=tid), None

    def action(self, a, sid):
        a = a.copy()
        op = a.pop("op")
        self.access(sid, op not in READ)
        if op == "launch":
            path = self.cfg.get("apps", {}).get(a["name"])
            require(path and Path(path).is_file(), "应用未授权")
            v, _ = self.call("launch_app", command=path, wait_window_ms=1000)
            self.note("启动 " + a["name"])
            return dict(app_id=v.get("app_id")), None
        if op == "clip_set":
            self.clip = str(a["text"])[:50000]
            return "OK", None
        if op == "clip_get":
            return self.clip[:4000], None
        if op == "clip_type":
            op = "type_text"
            a = {"text": self.clip}
        if op == "wait":
            rev = self.rev
            end = time.monotonic() + max(0, min(float(a["ms"]), 2000)) / 1000
            while self.rev == rev and (left := end - time.monotonic()) > 0:
                time.sleep(min(.05, left))
            return "OK", None
        if op == "expect":
            v, _ = self.call("browser_snapshot", max_text_chars=6000)
            require(a["text"] in v["text"], "页面缺少预期文字")
            return "OK", None
        if op in ("browser_new_tab","browser_close_tab"):
            require(set(a) <= ({"target_id","url"} if op=="browser_new_tab" else {"target_id"}), "标签页参数错误")
            url = a.get("url","about:blank")
            require(url=="about:blank" or (urlsplit(url).scheme in ("http","https") and urlsplit(url).hostname), "网址无效")
            return self.tab(op,a.get("target_id"),url,sid)
        require(op in schema, "动作不可用")
        require(
            set(a) <= set(schema[op]), "参数不支持 " + str(set(a) - set(schema[op]))
        )
        if "url" in a:
            require(
                a["url"] == "about:blank"
                or urlsplit(a["url"]).scheme in ("http", "https"),
                "仅允许 http(s) 和空白页",
            )
        if op == "key":
            mods = a.get("modifiers", [])
            mods = [mods] if isinstance(mods,str) else mods
            key = str(a["key"]).lower().replace("control","ctrl")
            if key == "ctrl+t" or (key=="t" and [str(m).lower() for m in mods] in (["ctrl"],["control"])):
                require(a.get("repeat",1)==1 and set(a)<={"key","modifiers","repeat"}, "请改用 browser_new_tab 指定目标")
                return self.tab("browser_new_tab",None,"about:blank",sid)
        if op=="screenshot" and (sid or time.monotonic() >= self.next_fit):
            self.fit_chrome()
            self.next_fit = time.monotonic()+3
        if sid and op=="click":
            for w in self.call("list_windows")[0]["windows"]:
                if w.get("class")=="Chrome_WidgetWin_1" and w["x"]<=a["x"]<w["x"]+w["width"] and w["y"]<=a["y"]<w["y"]+min(100,w["height"]):
                    if w["pid"] in self.targets().values():
                        raise ValueError("不支持可靠点击 Chrome 顶栏，请使用 browser_new_tab 或 browser_close_tab")
        if op == "open_browser":
            if self.targets():
                return self.tab("browser_new_tab",None,a.get("url","about:blank"),sid)
            a["browser"] = self.cfg["browser"]
        if op == "browser_snapshot":
            a["max_text_chars"] = min(6000, a.get("max_text_chars", 1100))
        if op == "ui_tree":
            a["max_nodes"] = min(100, a.get("max_nodes", 32))
        if op in ("browser_navigate", "browser_click", "browser_type"):
            a["snapshot"] = False
        if "window_id" in a:
            require(
                a["window_id"]
                in [w["window_id"] for w in self.call("list_windows")[0]["windows"]],
                "窗口不属于本桌面",
            )
        shot = op.endswith("screenshot")
        if shot:
            a["max_width"] = min(1920, max(240, a.get("max_width", 960)))
            target = getdir(self.id) / "frame.png"
            a["output_path"] = str(target)
        try:
            if self.busy:
                require(self.running_rev == self.rev, "控制权已变化")
            v, img = self.call(op, **a)
        finally:
            if shot:
                target.unlink(missing_ok=True)
        if op == "open_browser":
            require(not v.get("reused"), "浏览器被复用，未确认新页，请检查 browser_targets")
            v["target_id"] = v.get("browser_target_id")
            self.fit_chrome()
        if op in ("focus_window","move_window","drag_window"):
            self.fit_chrome()
        if op == "list_windows":
            v["windows"] = self.fit_chrome(v["windows"])
        if sid and isinstance(v, dict) and (v.get("target_id") or a.get("target_id")):
            self.page = v.get("target_id") or a["target_id"]
        if shot:
            require(img, "未获取画面")
            return {
                k: v[k]
                for k in ("width", "height", "scale", "origin", "notes", "target_id")
                if k in v
            }, img
        if op in ("click", "scroll"):
            self.pointer = [a["x"], a["y"]]
        if op not in READ:
            self.note((sid or "用户") + " · " + op)
            if isinstance(v, dict):
                v = {
                    k: v[k]
                    for k in (
                        "app_id",
                        "target_id",
                        "title",
                        "url",
                        "ok",
                        "error",
                        "success",
                        "warning",
                        "clicked",
                        "typed",
                        "reused",
                    )
                    if k in v
                } or "OK"
        if op == "list_windows":
            v = [
                {k: w[k] for k in ("window_id", "title", "x", "y", "width", "height")}
                for w in v["windows"]
                if w.get("title")
            ]
        if op == "browser_snapshot":
            v = {
                k: v.get(k)
                for k in (
                    "title",
                    "url",
                    "text",
                    "inputs",
                    "links",
                    "target_id",
                    "text_truncated",
                )
            }
            v["inputs"] = [
                {
                    key: val
                    for key, val in x.items()
                    if key not in ("value", "defaultValue")
                }
                if isinstance(x, dict)
                else x
                for x in (v.get("inputs") or [])[:24]
            ]
            v["links"] = (v.get("links") or [])[:12]
        return v, None

    def run(self, steps, sid, full=False, expected=None, fields=None):
        require(
            isinstance(steps, list)
            and all(
                isinstance(step, dict) and isinstance(step.get("op"), str)
                for step in steps
            ),
            "每一步都需要指定动作 op",
        )
        require(0 < len(steps) <= 30, "每批 1–30 步")
        rev = self.rev if expected is None else expected
        require(fields is None or steps[-1]["op"] == "browser_snapshot", "仅网页快照支持字段筛选")
        with self.io:
            self.running_rev = rev
            self.busy = True
            try:
                for i, a in enumerate(steps):
                    require(rev == self.rev, "控制权已变化，停止后续步骤")
                    v, img = self.action(a, sid)
                    require(rev == self.rev, "控制权已变化，停止后续步骤")
                    if isinstance(v, dict) and (
                        v.get("error")
                        or v.get("ok") is False
                        or v.get("success") is False
                    ):
                        raise ValueError(str(v)[:240])
                if sid and a["op"] == "browser_targets":
                    v = [
                        dict(
                            id=t["target_id"],
                            title=t["title"][:100],
                            url=t["url"].split("?")[0][:200],
                        )
                        for b in v["browsers"]
                        if b["running"]
                        for t in b["targets"]
                    ]
                txt = dump(v)
                if sid and a["op"] == "browser_snapshot":
                    compact = dump(snapshot_result(v, fields))
                    if not full or fields is not None:
                        txt = compact
                if sid and a["op"] in READ and not img:
                    key = (sid, rev, dump(a), dump(fields))
                    canonical = compact if a["op"] == "browser_snapshot" else txt
                    h = hashlib.sha256(canonical.encode()).digest()
                    if self.rev != rev:
                        raise ValueError("控制权已变化")
                    if not full and self.cache.get(key) == h:
                        txt = "UNCHANGED"
                    if len(self.cache) > 128:
                        self.cache.clear()
                    self.cache[key] = h
                if len(txt) > 5000:
                    txt = txt[:5000] + "…[truncated]"
                return dict(
                    text=(f"{len(steps)} steps · " if len(steps) > 1 else "") + txt,
                    image=img,
                )
            except Exception as ex:
                self.note(
                    "失败 · " + str(a.get("op", "?")) if isinstance(a, dict) else "失败"
                )
                raise ValueError(f"step {i + 1}: {ex}") from ex
            finally:
                self.busy = False

    def lifecycle(self, op):
        with self.io:
            if op == "start":
                require(not self.online, "已运行")
                self.call(
                    "start",
                    acknowledge_hidden_workspace=True,
                    width=self.cfg["width"],
                    height=self.cfg["height"],
                    open_viewer=False,
                )
                self.online = True
                self.change("paused")
            elif op == "stop":
                require(self.online, "未运行")
                self.change("paused")
                # Allow Chromium to flush cookies and site storage before ending the job.
                closed = False
                for w in self.call("list_windows")[0]["windows"]:
                    if w.get("class") == "Chrome_WidgetWin_1" and w.get("title"):
                        try:
                            self.call("close_window", window_id=w["window_id"])
                            closed = True
                        except ValueError:
                            pass
                if closed:
                    time.sleep(1.25)
                self.call("stop")
                self.online = False
                self.owner = None
                self.allowed = False
                self.pointer = None
                self.clip = ""
                self.cache.clear()
                self.e.close()
                self.e = None
                self.pool.shutdown(wait=False)
                self.pool = ThreadPoolExecutor(max_workers=1)
            self.note(op)


def release(sid):
    with lock:
        for s in spaces.values():
            if s.owner == sid:
                s.owner = None
                s.rev += 1
                s.cache.clear()
                s.note("释放会话")
        sessions.pop(sid, None)


def recover_native(space_id):
    # Only a crashed helper can reach this fallback. Never switch a locked or unrelated desktop.
    import ctypes as c
    u = c.WinDLL("user32", use_last_error=True)
    H = c.c_void_p
    u.OpenDesktopW.restype = u.OpenInputDesktop.restype = H
    active = u.OpenInputDesktop(0, False, 1)
    if not active:
        return
    try:
        name = c.create_unicode_buffer(256)
        size = c.c_ulong()
        if not u.GetUserObjectInformationW(H(active), 2, name, c.sizeof(name), c.byref(size)):
            return
        if name.value == "agentws-" + space_id:
            home = u.OpenDesktopW("Default", 0, False, 0x100)
            if home:
                try:
                    u.SwitchDesktop(H(home))
                finally:
                    u.CloseDesktop(H(home))
    finally:
        u.CloseDesktop(H(active))


def native_command(s,expected,req):
    # Called only via the child process pipes, while native_session owns s.io.
    import live
    from contextlib import nullcontext
    def check():
        require(s.transition=="native" and s.online and s.rev==expected and s.mode=="manual",
                "控制状态已改变，请返回桌面")
    check()
    op=req["op"]
    tid=req.get("target")
    value=req.get("value","").strip()
    if op=="hello":
        return {"ok":True}
    if op=="tabs":
        return {"tabs":[{"id":t["target_id"],"title":t.get("title","")[:120],"url":t.get("url","")[:4096]}
                for browser in s.call("browser_targets")[0]["browsers"] if browser.get("running")
                for t in browser["targets"]]}
    if op in ("new","close","activate","reload","back","forward"):
        class LockedPage:
            io=nullcontext()
            rev=expected
            call=s.call
            note=s.note
            def access(self,*args):
                check()
        require(tid,"请先启动浏览器")
        return live.edit(LockedPage(),dict(target=tid,action=op,rev=expected))
    if op in ("go","open"):
        if not value:
            value="about:blank"
        if "://" not in value and value!="about:blank":
            value="https://"+value
        require(value=="about:blank" or (urlsplit(value).scheme in ("http","https") and urlsplit(value).hostname),"请输入有效网址")
        if op=="go" and tid:
            s.call("browser_navigate",target_id=tid,url=value,snapshot=False)
        else:
            s.call("open_browser",browser=s.cfg["browser"],url=value)
    elif op=="exe":
        path=Path(value.strip('"'))
        require(path.is_absolute() and path.suffix.lower()==".exe" and path.is_file(),"请输入已安装程序的完整 EXE 路径")
        s.call("launch_app",command=str(path),wait_window_ms=1000)
        if req.get("allow") is True:
            with lock:
                check()
                s.cfg.setdefault("apps",{})[path.name]=str(path)
                persist()
    elif op=="revoke":
        with lock:
            check()
            s.cfg["apps"]={}
            persist()
    else:
        raise ValueError("未知工具栏操作")
    s.note("全屏接管 · "+op)
    return {"ok":True}


def native_session(s, expected, probe):
    # No global lock during the switch. Reject every other operation on this space.
    try:
        with s.io:
            require(s.rev == expected and s.online, "接管已取消")
            guard = HERE / "NativeGuard.exe" if getattr(sys, "frozen", False) else ROOT / "build/NativeGuard.exe"
            require(guard.is_file(), "缺少原生接管组件，请重新构建")
            require(s.rev == expected, "控制状态已改变")
            proc = subprocess.Popen([str(guard), s.id, str(os.getpid()), "probe" if probe else "take"],
                                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                    creationflags=0x8000000)
            try:
                for line in proc.stdout:
                    try:
                        req=json.loads(line)
                        require(not probe or req["op"]=="hello","预检期间禁止操作")
                        response=native_command(s,expected,req)
                    except Exception as e:
                        response={"error":str(e)[:180]}
                    proc.stdin.write((dump(response)+"\n").encode())
                    proc.stdin.flush()
            except (BrokenPipeError,OSError):
                pass
            finally:
                proc.stdin.close()
                proc.stdout.close()
            result = proc.wait()
            if not probe and result not in range(8):
                recover_native(s.id)
            errors = {
                3: "请从当前 Windows 用户的默认桌面接管",
                4: "无法打开此隐藏桌面",
                5: "返回按钮或 Ctrl+Alt+F11 未就绪，已取消切换",
                6: "Windows 拒绝切换桌面",
                7: "已有原生接管正在进行",
            }
            require(result == 0, errors.get(result, "原生接管组件异常退出"))
            if not probe:
                s.fit_chrome()
            return "预检通过，未切换桌面" if probe else "已返回原桌面，AI 仍处于暂停状态"
    finally:
        with lock:
            s.transition = None
            s.change("manual" if s.mode == "manual" else "paused")


def api(p, sid=None):
    op = p["cmd"]
    id = p.get("id", "")
    with lock:
        if sid:
            sessions[sid] = time.monotonic()
            if op == "release":
                release(sid)
                return "OK"
            if op == "ping":
                return "OK"
            if op == "status":
                visible = [s for s in spaces.values() if s.online and s.allowed and not s.transition]
                if not visible:
                    return "无已授权的在线工作空间，请启动并允许 AI"
                return "可绑定" if any(s.mode=="ai" and s.owner in (None,sid) for s in visible) else "没有空闲工作空间，已占用或暂停"
            if op == "list":
                return [
                    dict(
                        id=k,
                        name=s.cfg["name"],
                        apps=list(s.cfg.get("apps", {})),
                        mode=s.mode,
                        busy=bool(s.owner),
                        mine=s.owner == sid,
                    )
                    for k, s in spaces.items()
                    if s.online and s.allowed and not s.transition
                ]
            if op == "bind":
                s = spaces[id]
                require(
                    not s.transition and s.online and s.allowed and s.mode == "ai",
                    "请在控制台允许 AI",
                )
                require(s.owner in (None, sid), "已被其他会话占用")
                release(sid)
                sessions[sid] = time.monotonic()
                s.report = None
                s.owner = sid
                s.note("绑定 " + sid)
                return dict(session=sid, id=id)
            require(op in ("run", "report"), "MCP 无管理权限")
            s = next((s for s in spaces.values() if s.owner == sid), None)
            require(s, "请先绑定工作空间")
            if op == "report":
                s.access(sid)
                require(p.get("status") in ("done", "help", "error"), "状态无效")
                s.report = dict(status=p["status"], event=ident())
                s.note({"done":"AI 报告完成","help":"AI 请求接管","error":"AI 报告异常"}[p["status"]])
                return "OK"
        else:
            if op == "state":
                return [s.info() for s in spaces.values()]
            if op == "pause_all":
                for s in spaces.values():
                    if s.online:
                        s.change("paused")
                return "OK"
            if op == "create":
                name = p["name"].strip()
                require(
                    0 < len(name) <= 40
                    and all(s.cfg["name"] != name for s in spaces.values()),
                    "名称为空、重复或过长",
                )
                w, h = map(int, p["size"].split("x"))
                require(800 <= w <= 1920 and 600 <= h <= 1080, "尺寸无效")
                require(p["browser"] == "chrome", "浏览器无效")
                k = "dp" + ident()
                spaces[k] = Space(
                    k, dict(name=name, width=w, height=h, browser=p["browser"])
                )
                persist()
                return k
            s = spaces[id]
            require(p.get("rev", s.rev) == s.rev, "控制状态已改变，请重新操作")
            require(not s.transition, "正在启动或停止，请稍候")
            if op in ("native_probe", "native_take"):
                require(s.online and s.mode == "manual", "请先人工接管")
                require(p.get("rev") == s.rev, "请刷新后重试")
                require(not any(x.transition == "native" for x in spaces.values()), "已有原生接管正在进行")
                if op == "native_take":
                    require("--test" not in sys.argv, "测试服务禁止切换屏幕")
                    require(p.get("confirmed") is True, "需要确认双屏切换")
                s.change("manual")
                s.transition = "native"
            if op == "rename":
                name = p["name"].strip()
                require(0 < len(name) <= 40 and all(other is s or other.cfg["name"] != name
                        for other in spaces.values()), "名称为空、重复或过长")
                s.cfg["name"] = name
                persist()
                return "OK"
            if op == "delete":
                require(not s.online and not s.io.locked(), "请先停止")
                s.pool.shutdown(wait=False)
                del spaces[id]
                persist()
                return "OK"
            if op in ("ai", "manual", "paused"):
                require(s.online, "请先启动")
                if op == "ai":
                    s.allowed = True
                s.change(op)
                return "OK"
            if op == "unbind":
                s.change("paused")
                s.allowed = False
                if s.owner:
                    release(s.owner)
                return "OK"
            if op == "revoke_apps":
                s.cfg["apps"] = {}
                persist()
                return "OK"
            if op == "save_flow":
                require(re.fullmatch(r"[\w -]{1,40}", p["name"]), "工作流名称无效")
                require(
                    isinstance(p["steps"], list) and 0 < len(p["steps"]) <= 30,
                    "请提供 1–30 个动作",
                )
                s.cfg.setdefault("flows", {})[p["name"]] = p["steps"]
                persist()
                return "OK"
            if op == "del_flow":
                del s.cfg["flows"][p["name"]]
                persist()
                return "OK"
            if op in ("start", "stop"):
                if op == "stop":
                    s.change("paused")
                s.transition = op
        expected = s.rev
    if op in ("native_probe", "native_take") and not sid:
        return native_session(s, expected, op == "native_probe")
    if op in ("start", "stop"):
        try:
            s.lifecycle(op)
            return "OK"
        finally:
            with lock:
                s.transition = None
    if op == "tabs" and not sid:
        with s.io:
            s.access(None, False)
            return [dict(id=t["target_id"], title=t.get("title","")[:120], url=t.get("url","")[:2048])
                    for b in s.call("browser_targets")[0]["browsers"] if b.get("running")
                    for t in b["targets"] if t.get("target_id")]
    if op == "launch" and not sid:
        path = Path(p["path"].strip('" '))
        require(
            path.is_absolute() and path.suffix.lower() == ".exe" and path.is_file(),
            "请选择已安装程序的完整 exe 路径",
        )
        with s.io:
            s.access(None)
            require(expected == s.rev, "控制状态已改变")
            s.call("launch_app", command=str(path), wait_window_ms=1000)
            s.note("启动 " + path.name)
            if p.get("allow"):
                s.cfg.setdefault("apps", {})[path.name] = str(path)
                persist()
        return "OK"
    if op == "run":
        if "flow" in p:
            if not p["flow"]:
                return list(s.cfg.get("flows", {}))
            p["steps"] = s.cfg["flows"][p["flow"]]
        return s.run(p["steps"], sid, p.get("full"), expected, p.get("fields"))
    raise ValueError("未知操作")


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self, data, mime="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src data: blob: 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/" and self.headers.get("Host") == URL[7:]:
            self.answer((HERE / "index.html").read_bytes(), "text/html")
        else:
            self.send_error(404)

    def do_POST(self):
        try:
            require(
                self.headers.get("Host") == URL[7:]
                and self.headers.get("Origin", URL) == URL,
                "拒绝跨域",
            )
            t = self.headers.get("Authorization", "")
            require(
                t in ("Bearer " + admin, "Bearer " + agent), "请从托盘重新打开控制台"
            )
            n = int(self.headers["Content-Length"])
            require(0 < n < 1000000, "请求过大")
            p = json.loads(self.rfile.read(n))
            sid = None
            if t == "Bearer " + agent:
                sid = p.pop("sid")
                require(re.fullmatch("[0-9a-f]{12}", sid), "会话无效")
            if sid is None and p.get("rev") is not None:
                current = spaces.get(p.get("id"))
                require(
                    current and current.rev == p["rev"], "控制状态已改变，请重新操作"
                )
            if sid is None and p["cmd"] in ("edit", "stream", "native_edit"):
                import live

                space = spaces[p["id"]]
                if p["cmd"] == "stream":
                    return live.stream(self, space, p)
                result = {
                    "data": (
                        live.native_edit if p["cmd"] == "native_edit" else live.edit
                    )(space, p)
                }
            else:
                result = {"data": api(p, sid)}
        except Exception as e:
            result = {"error": str(e)[:500] or "执行失败"}
        try:
            self.answer(dump(result).encode())
        except OSError:
            pass


def local(p, role="admin"):
    cfg = load(TOKEN, {})
    require(cfg.get("url") == URL, "请先启动 DeskPilot")
    req = urllib.request.Request(
        URL, dump(p).encode(), {"Authorization": "Bearer " + cfg[role]}
    )
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=150) as r:
            ans = json.load(r)
    except urllib.error.URLError as ex:
        if isinstance(ex.reason, ConnectionRefusedError):
            raise ValueError("DeskPilot 服务未运行，请启动主程序") from ex
        raise
    if "error" in ans:
        raise ValueError(ans["error"])
    return ans["data"]


def tool(name, desc, props, required):
    return dict(
        name=name,
        description=desc,
        inputSchema=dict(
            type="object",
            properties=props,
            required=required,
            additionalProperties=False,
        ),
    )


string = {"type": "string"}
action = {
    "type": "object",
    "properties": {
        "op": dict(
            type="string",
            enum=READ
            + OPS
            + ["launch", "clip_get", "clip_set", "clip_type", "wait", "expect"],
        )
    },
    "required": ["op"],
    "additionalProperties": True,
}
TOOLS = [
    tool(
        "workspace",
        "Check availability with status, list enabled desktops, bind by id, release or report status (done/help/error) to the user.",
        dict(cmd=dict(type="string", enum=["list", "status", "bind", "release", "report"]), id=string, status=dict(type="string",enum=["done","help","error"])),
        ["cmd"],
    ),
    tool(
        "observe",
        "Read bound desktop. Default list_windows. browser_snapshot supports fields to limit output. full=true forces refresh.",
        dict(query=action, full={"type": "boolean"}, fields=dict(
            type="array", minItems=1, items=dict(type="string", enum=[
                "title","url","text","inputs","links","target_id","text_truncated"
            ]))),
        [],
    ),
    tool(
        "run",
        'Execute 1-30 actions sequentially. Stop on failure. Only final result returned. Use browser_new_tab(url optional) and browser_close_tab(target_id) instead of tab strip clicks. Example [{"op":"open_browser","url":"about:blank"}].',
        dict(steps=dict(type="array", items=action)),
        ["steps"],
    ),
    tool(
        "workflow",
        "List saved flows with empty name, or run one by name.",
        dict(name=string),
        [],
    ),
    tool(
        "help",
        "Get action parameter names. e.g. browser_type uses CSS selector and text.",
        dict(op=string),
        ["op"],
    ),
]


def mcp():
    sid = ident()

    def send(**d):
        return local(dict(sid=sid, **d), "agent")

    def heartbeat():
        while True:
            time.sleep(25)
            try:
                send(cmd="ping")
            except Exception:
                pass

    threading.Thread(target=heartbeat, daemon=True).start()
    try:
        for line in sys.stdin.buffer:
            msg = json.loads(line)
            if "id" not in msg:
                continue
            r = dict(jsonrpc="2.0", id=msg["id"])
            m = msg["method"]
            if m == "initialize":
                r["result"] = dict(
                    protocolVersion=msg["params"]["protocolVersion"],
                    serverInfo=dict(name="DeskPilot", version="0.7.1"),
                    capabilities=dict(tools={}),
                )
            elif m == "tools/list":
                r["result"] = dict(tools=TOOLS)
            elif m == "ping":
                r["result"] = {}
            elif m == "tools/call":
                try:
                    p = msg["params"]
                    name = p["name"]
                    a = p.get("arguments", {})
                    if name == "workspace":
                        require(a["cmd"] in ("list", "status", "bind", "release", "report"), "invalid cmd")
                        v = send(**a)
                    elif name == "help":
                        v = load(HERE / "actions.json", {}).get(
                            a["op"],
                            {
                                "browser_new_tab": "url? target_id?",
                                "browser_close_tab": "target_id required",
                                "launch": "name as listed by workspace",
                                "wait": "ms<=2000",
                                "expect": "text",
                                "clip_set": "text",
                                "clip_type": "",
                                "clip_get": "",
                            }.get(a["op"], "unknown"),
                        )
                    elif name == "workflow":
                        v = send(cmd="run", flow=a.get("name", ""))
                    elif name == "observe":
                        q = a.get("query", {"op": "list_windows"})
                        require(q["op"] in READ, "read only")
                        v = send(cmd="run", steps=[q], full=a.get("full", False), fields=a.get("fields"))
                    elif name == "run":
                        v = send(cmd="run", steps=a["steps"])
                    else:
                        raise ValueError("unknown tool")
                    if not isinstance(v, dict) or "text" not in v:
                        v = {"text": dump(v)}
                    content = [dict(type="text", text=v["text"])]
                    if v.get("image"):
                        content.append(v["image"])
                    r["result"] = dict(content=content)
                except Exception as ex:
                    r["result"] = dict(
                        isError=True, content=[dict(type="text", text=str(ex))]
                    )
            else:
                r["error"] = dict(code=-32601, message="Unknown method")
            sys.stdout.buffer.write((dump(r) + "\n").encode())
            sys.stdout.buffer.flush()
    finally:
        try:
            send(cmd="release")
        except Exception:
            pass


def serve():
    class Server(http.server.ThreadingHTTPServer):
        allow_reuse_address = False

    server = Server(("127.0.0.1", int(URL.split(":")[-1])), Handler)
    setup()
    save(TOKEN, dict(url=URL, admin=admin, agent=agent))

    def expire():
        while True:
            time.sleep(15)
            with lock:
                for sid, t in list(sessions.items()):
                    if t < time.monotonic() - 90:
                        release(sid)

    threading.Thread(target=expire, daemon=True).start()
    if "--test" in sys.argv:
        server.serve_forever()
        return
    import pystray
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (64, 64), "#102535")
    g = ImageDraw.Draw(im)
    g.rounded_rectangle((7, 9, 57, 46), 6, outline="#57e2bd", width=6)
    g.line((17, 54, 47, 54), fill="white", width=5)

    def show():
        webbrowser.open(URL + "/#" + admin)

    def quitapp(icon, item):
        api(dict(cmd="pause_all"))
        server.shutdown()
        icon.stop()

    menu = pystray.MenuItem
    icon = pystray.Icon(
        "DeskPilot",
        im,
        "DeskPilot 0.7.1",
        pystray.Menu(
            menu("打开控制台", show, default=True),
            menu("暂停全部 AI", lambda: api(dict(cmd="pause_all"))),
            menu("退出控制台（不停止桌面）", quitapp),
        ),
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if "--quiet" not in sys.argv:
        show()
    icon.run()


if __name__ == "__main__":
    if "mcp" in sys.argv:
        mcp()
    elif "cli" in sys.argv:
        requests = json.loads(sys.stdin.buffer.read())
        sid = ident()
        try:
            for item in requests:
                require(item["cmd"] in ("list", "bind", "run", "release"), "未知命令")
                item["sid"] = sid
                print(dump(local(item, "agent")))
        finally:
            local(dict(cmd="release", sid=sid), "agent")
    else:
        if getattr(sys, "frozen", False) and "--test" not in sys.argv:
            import ctypes

            kernel = ctypes.windll.kernel32
            kernel.GetConsoleWindow.restype = ctypes.c_void_p
            if kernel.GetConsoleProcessList((ctypes.c_ulong * 2)(), 2) == 1:
                ctypes.windll.user32.ShowWindow(
                    ctypes.c_void_p(kernel.GetConsoleWindow()), 0
                )
        try:
            serve()
        except OSError as ex:
            if getattr(ex, "winerror", None) == 10048:
                local(dict(cmd="state"))
                webbrowser.open(URL + "/#" + load(TOKEN, {})["admin"])
            else:
                raise
