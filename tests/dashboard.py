import os, sys, time, subprocess, json, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

exe = os.environ.get("TEST_EXE", str(Path("dist06a2/app/DeskPilot.exe").resolve()))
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
            <div style="overflow:auto;position:absolute;top:10%;left:5%;width:24%;height:28%" onscroll="report('inner='+this.scrollTop)"><div style="height:250vh;background:silver"></div></div>
            <script>
            function report(t){fetch('/event?'+t)}
            report([innerWidth,innerHeight,devicePixelRatio])
            onclick=e=>report([e.clientX,e.clientY,e.target.nodeName])
            ondblclick=()=>report('double')
            oncontextmenu=e=>{e.preventDefault();report('right')}
            onmousemove=e=>{if(e.buttons)report('drag')}
            oninput=e=>report('input='+encodeURIComponent(e.target.value)+'&page='+location.pathname)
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
        page.evaluate(
            """()=>{Object.defineProperty(navigator,'clipboard',{value:{writeText:async value=>{window.copied=value}}})}"""
        )
        click("复制 AI 指令")
        assert (
            page.evaluate("window.copied")
            == f"请使用 DeskPilot MCP，绑定工作空间「独立浏览器」，ID 为 {id}"
        )
        assert not tool(c, "workspace", cmd="report", status="done").get("isError")
        frames = []

        def watch(req):
            if (
                req.method == "POST"
                and req.post_data_json.get("steps", [{}])[0].get("max_width") == 480
            ):
                frames.append(1)

        page.on("request", watch)
        click("总览")
        page.wait_for_selector("#cards img[src]")
        expect(page.locator("#cards")).to_contain_text("AI 报告完成")
        page.screenshot(path="work/overview05.png")
        click("列表")
        expect(page.locator("#cards img")).to_be_hidden()
        count = len(frames)
        page.wait_for_timeout(3300)
        assert count > 0 and len(frames) == count
        click("网格")
        page.wait_for_timeout(500)
        page.evaluate(
            """()=>{Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))}"""
        )
        count = len(frames)
        page.wait_for_timeout(3450)
        assert count == len(frames)
        page.evaluate(
            """()=>{delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))}"""
        )
        print("hidden and list snapshots stopped")
        click("进入")
        click("人工接管")
        page.wait_for_selector("#tools")
        assert page.locator("#typing").count() == 0
        assert tool(c, "run", steps=[dict(op="type_text", text="bad")]).get("isError")
        page.locator("#url").fill(f"http://127.0.0.1:{srv.server_port}/")
        click("启动浏览器")
        expect(page.locator("#kind")).to_have_value("browser_screenshot", timeout=30000)
        page.wait_for_selector("#screen")
        page.wait_for_timeout(750)
        page.locator("#screen").scroll_into_view_if_needed()
        print("VIEW", events, page.locator("#status").inner_text())

        def hit(y):
            box = page.locator("#screen").bounding_box()
            page.mouse.click(
                box["x"] + box["width"] * 0.5, box["y"] + box["height"] * y
            )
            page.wait_for_timeout(750)

        page.wait_for_selector("#tabs button.selected")
        page.screenshot(path="work/tabs05.png")
        first = page.locator("#tabs button.selected").get_attribute("data-tab")
        page.locator('#tabs [title="新标签页"]').click()
        page.wait_for_function(
            "k=>document.querySelector('#tabs .selected')?.dataset.tab && document.querySelector('#tabs .selected').dataset.tab!==k",
            arg=first,
        )
        second = page.locator("#tabs button.selected").get_attribute("data-tab")
        assert first != second
        print("NEW TAB", second)
        page.locator("#url").fill(f"http://127.0.0.1:{srv.server_port}/second")
        click("转到网址")
        page.wait_for_function(
            "k=>document.querySelector('#tabs .selected')?.dataset.tab===k && !document.querySelector('#view').hidden",
            arg=second,
        )
        page.wait_for_timeout(600)
        hit(0.65)
        page.keyboard.type("second")
        page.wait_for_timeout(900)
        assert "/event?input=second&page=/second" in events, events[-12:]
        page.locator(f'#tabs [data-tab="{first}"]').click()
        page.wait_for_function(
            "k=>document.querySelector('#tabs .selected')?.dataset.tab===k && !document.querySelector('#view').hidden",
            arg=first,
        )
        page.wait_for_timeout(400)
        box = page.locator("#screen").bounding_box()
        x, y = box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.65
        page.mouse.dblclick(x, y)
        page.mouse.click(x, y, button="right")
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 55, y, steps=8)
        page.mouse.up()
        page.wait_for_timeout(700)
        print(events[-15:])
        assert all("/event?" + v in events for v in ("right", "double", "drag"))
        hit(0.65)
        page.keyboard.type("bound")
        page.keyboard.press("Control+a")
        page.keyboard.press("Control+c")
        page.wait_for_function("()=>window.copied==='bound'")
        assert "/event?input=bound&page=/" in events, events[-12:]
        assert not any("input=bound&page=/second" in e for e in events)
        print("COPY and independent tab inputs PASS")
        if os.getenv("TAB_STRESS"):
            page.evaluate(
                """async ([first,second])=>{
              for(let i=0;i<200;i++){
                const tid=i%2?first:second
                const r=await api('edit',{rev:s.revision,action:'activate',target:tid})
                if(r.target!==tid)throw Error('wrong tab')
              }
            }""",
                [first, second],
            )
            print("200 tab commands PASS")
        page.locator(f'#tabs [data-tab="{second}"] + button').click()
        expect(page.locator("#tabs [data-tab]")).to_have_count(1)
        click("停止")
        click("删除")
        page.wait_for_selector("#empty")
        print("PASS")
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
