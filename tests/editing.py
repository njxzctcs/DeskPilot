import os, sys, time, subprocess, json, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

exe = os.environ.get("TEST_EXE", str(Path("dist06/app/DeskPilot.exe").resolve()))
Path("work").mkdir(exist_ok=True)
base = Path("work/qa" + str(time.time_ns())).resolve()
import socket

with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
os.environ.update(DP_PORT=str(port), DP_DATA=str(base))
p = subprocess.Popen([exe, "--test"], creationflags=0x8000000)
sessions = []


def rpc(c, method, params):
    c.stdin.write(
        (
            json.dumps(dict(id=1, jsonrpc="2.0", method=method, params=params)) + "\n"
        ).encode()
    )
    c.stdin.flush()
    return json.loads(c.stdout.readline())["result"]


def tool(c, name, **kw):
    r = rpc(c, "tools/call", dict(name=name, arguments=kw))
    print(name, r["content"][0]["text"][:130])
    return r


try:
    for _ in range(80):
        if (base / "connection.json").exists():
            break
        time.sleep(0.1)
    config = json.loads((base / "connection.json").read_text())
    with sync_playwright() as pw:
        b = pw.chromium.launch(
            executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",
            headless=True,
        )
        import threading, http.server

        events = []

        class TestPage(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith("/event"):
                    events.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "text/html;charset=utf-8")
                self.end_headers()
                self.wfile.write(b"""<style>body{margin:0;height:400vh;background:white}button,input{position:absolute;left:40%;top:40%;width:20%;height:10%;background:red}input{top:60%;background:lime}</style>
            <button onclick="document.title='clicked'">test</button><input>
            <script>
            let a=document.querySelector('input')
            document.addEventListener('keydown',ev=>report('key='+ev.key))
            document.addEventListener('focusin',ev=>report('focus='+ev.target.tagName))
            let old=''
            setInterval(()=>{
              let state=[a.value,a.selectionStart,a.selectionEnd].join('|')
              if(old!==state){old=state;report('state='+encodeURIComponent(state))}
              document.body.style.backgroundColor='hsl('+(Date.now()/10%360)+',40%,92%)'
            },25)
            function report(t){fetch('/event?'+t)}
            report([innerWidth,innerHeight,devicePixelRatio])
            onclick=e=>report([e.clientX,e.clientY,e.target.nodeName])
            oninput=e=>report('input='+encodeURIComponent(e.target.value))
            onscroll=()=>report('scroll='+scrollY)
            </script>""")

            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), TestPage)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        page = b.new_page(viewport=dict(width=1350, height=840))
        page.set_default_timeout(5500)
        page.on("pageerror", lambda e: print("JS ERROR", e))
        page.on("dialog", lambda d: d.accept())
        page.goto(config["url"] + "/#" + config["admin"])
        click = lambda t: page.get_by_role("button", name=t, exact=True).first.click()
        page.locator("#empty button").click()
        page.locator("#namebox").fill("独立浏览器")
        assert page.locator("#make option[value=edge]").count() == 0
        page.select_option("#size", os.environ.get("SIZE", "1280x800"))
        click("创建")
        click("启动")
        click("允许 AI")
        expect(page.locator("#badge")).to_have_text("允许 AI")
        for i in range(2):
            c = subprocess.Popen(
                [exe, "mcp"], stdin=-1, stdout=-1, creationflags=0x8000000
            )
            sessions.append(c)
            rpc(c, "initialize", dict(protocolVersion="2025-06-18"))
            assert len(rpc(c, "tools/list", {})["tools"]) == 5
            id = json.loads(tool(c, "workspace", cmd="list")["content"][0]["text"])[0][
                "id"
            ]
            assert bool(tool(c, "workspace", cmd="bind", id=id).get("isError")) == bool(
                i
            )

        c = sessions[0]
        result = tool(
            c,
            "run",
            steps=[dict(op="open_browser", url=f"http://127.0.0.1:{srv.server_port}/")],
        )
        assert not result.get("isError")

        def page_ready():
            expect(page.locator("#kind")).to_have_value(
                "browser_screenshot", timeout=12000
            )
            page.wait_for_selector("#screen")
            expect(page.locator("#status")).to_contain_text("坐标校准")

        page_ready()
        print("MCP auto view passed")
        click("返回桌面")
        page.wait_for_timeout(2800)
        expect(page.locator("#kind")).to_have_value("screenshot")
        click("适配网页")
        page_ready()
        page.reload()
        page_ready()
        print("pin, fit and reload passed")
        page.select_option("#fps", "6")
        click("全屏")
        expect(page.locator("#exitFull")).to_be_visible()
        expect(page.locator("#fps")).to_have_value("6")
        click("退出全屏 · Esc")
        click("全屏接管")
        expect(page.locator("#exitFull")).to_be_visible()
        expect(page.locator("#fullLabel")).to_contain_text("人工接管")
        expect(page.locator("#fps")).to_have_value("30")
        expect(page.locator("#status")).to_contain_text("网页直播")
        click("退出全屏 · Esc")
        expect(page.locator("#badge")).to_have_text("人工接管")
        expect(page.locator("#fps")).to_have_value("6")
        page.select_option("#fps", "0")
        click("全屏接管")
        expect(page.locator("#fps")).to_have_value("30")
        page.locator("#screen").focus()
        page.keyboard.press("Escape")
        expect(page.locator("#fps")).to_have_value("0")
        page.select_option("#fps", "1")
        print("fullscreen fps PASS")
        page.wait_for_selector("#tools")
        assert page.locator("#typing").count() == 0
        assert tool(c, "run", steps=[dict(op="type_text", text="bad")]).get("isError")
        page.wait_for_timeout(750)
        page.locator("#screen").scroll_into_view_if_needed()
        print("VIEW", events, page.locator("#status").inner_text())

        def hit(y):
            box = page.locator("#screen").bounding_box()
            page.mouse.click(
                box["x"] + box["width"] * 0.5, box["y"] + box["height"] * y
            )
            page.wait_for_timeout(750)

        from urllib.parse import unquote

        def state(expectation):
            for _ in range(55):
                entries = [
                    unquote(v.split("state=")[1]) for v in events if "state=" in v
                ]
                if entries and entries[-1] == expectation:
                    break
                page.wait_for_timeout(70)
            print(
                "expected",
                expectation,
                "observed",
                entries[-1],
                "msg",
                page.locator("#msg").inner_text(),
            )
            assert entries[-1] == expectation

        hit(0.65)

        cdp = page.context.new_cdp_session(page)

        def preedit(text):
            cdp.send(
                "Input.imeSetComposition",
                dict(text=text, selectionStart=len(text), selectionEnd=len(text)),
            )

        def commit(value):
            cdp.send("Input.insertText", dict(text=value))

        def chinese():
            preedit("ni")
            preedit("nihao")
            page.wait_for_timeout(300)
            state("|0|0")
            commit("你好")
            state("你好|2|2")
            preedit("shijie")
            commit("世界")
            state("你好世界|4|4")
            preedit("quxiao")
            preedit("")
            page.wait_for_timeout(350)
            state("你好世界|4|4")
            page.keyboard.press("Control+a")
            page.keyboard.press("Backspace")
            state("|0|0")

        chinese()
        page.keyboard.type("abcdef")
        page.keyboard.press("Home")
        page.keyboard.press("Shift+End")
        state("abcdef|0|6")
        page.keyboard.press("Delete")
        state("|0|0")
        if os.getenv("STRESS"):
            text="aB9xy"*200
            started=time.monotonic()
            page.keyboard.type(text)
            state(text+"|1000|1000")
            print("1000 keys PASS", round(time.monotonic()-started, 2))
            page.keyboard.press("Control+a")
            page.keyboard.press("Delete")
            state("|0|0")
        page.keyboard.type("abcde")
        state("abcde|5|5")
        page.keyboard.press("Control+a")
        state("abcde|0|5")
        page.keyboard.press("Backspace")
        state("|0|0")
        for key in ["Delete", "Backspace"]:
            page.keyboard.type("ab")
            state("ab|2|2")
            page.locator("#screen").focus()
            page.keyboard.press("Control+a")
            state("ab|0|2")
            page.keyboard.press(key)
            state("|0|0")
        page.select_option("#fps", "30")
        page.wait_for_timeout(1600)
        print(
            "STREAM",
            page.locator("#status").inner_text(),
            page.locator("#msg").inner_text(),
        )
        page.evaluate(
            """()=>{window.framesSeen=0;new MutationObserver(rs=>window.framesSeen+=rs.length).observe(document.querySelector('#screen'),{attributes:true,attributeFilter:['src']})}"""
        )
        page.wait_for_timeout(4000)
        print(
            "FPS",
            page.evaluate("window.framesSeen") / 4,
            page.locator("#rate").inner_text(),
        )
        assert "网页直播" in page.locator("#status").inner_text()
        hit(0.65)
        click("全屏接管")
        expect(page.locator("#exitFull")).to_be_visible()
        page.wait_for_timeout(400)
        hit(0.65)
        chinese()
        click("退出全屏 · Esc")
        page.wait_for_timeout(500)
        page.locator("#screen").scroll_into_view_if_needed()
        hit(0.65)
        page.keyboard.type("xyz")
        state("xyz|3|3")
        page.keyboard.press("Control+a")
        page.keyboard.press("Delete")
        state("|0|0")
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        page.keyboard.press("Tab")
        page.wait_for_timeout(400)
        print("KEY EVENTS", [e for e in events if "key=" in e or "focus=" in e][-6:])
        assert "/event?key=Enter" in events and "/event?key=Tab" in events
        click("收起预览")
        page.wait_for_timeout(500)
        frames = page.evaluate("window.framesSeen")
        page.wait_for_timeout(800)
        assert frames == page.evaluate("window.framesSeen")
        page.select_option("#fps", "1")
        click("展开预览")
        click("暂停")
        expect(page.locator("#badge")).to_have_text("已暂停")
        assert not page.locator("#tools").is_visible()
        click("允许 AI")
        expect(page.locator("#badge")).to_have_text("允许 AI")
        assert not tool(c, "observe", query=dict(op="browser_snapshot")).get("isError")
        results = []
        t = threading.Thread(
            target=lambda: results.append(
                tool(
                    c,
                    "run",
                    steps=[
                        dict(op="wait", ms=1500),
                        dict(op="clip_set", text="blocked"),
                    ],
                )
            )
        )
        t.start()
        page.wait_for_timeout(350)
        click("暂停")
        t.join(5)
        assert (
            results[0].get("isError") and "step 2" in results[0]["content"][0]["text"]
        )
        click("允许 AI")
        expect(page.locator("#badge")).to_have_text("允许 AI")
        c.stdin.close()
        c.wait(4)
        sessions.pop(0)
        assert not tool(sessions[0], "workspace", cmd="bind", id=id).get("isError")
        click("人工接管")
        page.wait_for_selector("#tools")
        assert page.locator("#typing").count() == 0
        print(
            "WINDOWS",
            page.evaluate(
                """async ()=>await api('run',{steps:[{op:'list_windows',class_contains:'Chrome_WidgetWin_1'}]})"""
            ),
        )
        click("关闭浏览器窗口")
        expect(page.locator("#msg")).to_contain_text("浏览器窗口已关闭", timeout=6500)
        expect(page.locator("#kind")).to_have_value("screenshot")
        expect(page.locator("#badge")).to_have_text("人工接管")
        print("CLOSE OK")
        page.locator("#url").fill("http://example.test")
        page.locator("aside button").first.click()
        page.locator("#namebox").fill("second")
        click("创建")
        page.wait_for_timeout(500)
        print(
            "SWITCH",
            page.locator("#title").inner_text(),
            page.locator("#url").input_value(),
            page.locator("#kind").input_value(),
        )
        assert page.locator("#title").inner_text() == "second"
        assert not page.locator("#url").input_value()
        assert page.locator("#kind").input_value() == "screenshot"
        print("PASS", os.environ.get("SIZE", "1280x800"))
        b.close()
finally:
    for c in sessions:
        c.stdin.close()
        c.wait(5)
    if (base / "connection.json").exists():

        def api(**kw):
            return json.load(
                urllib.request.urlopen(
                    urllib.request.Request(
                        config["url"],
                        json.dumps(kw).encode(),
                        {"Authorization": "Bearer " + config["admin"]},
                    )
                )
            )

        for s in api(cmd="state")["data"]:
            if s["online"]:
                print(api(cmd="stop", id=s["id"]))
    p.terminate()
    p.wait(4)
