import os, sys, time, subprocess, json, urllib.request
from pathlib import Path

Path("work").mkdir(exist_ok=True)
from playwright.sync_api import sync_playwright

exe = os.environ.get("TEST_EXE", str(Path("app/DeskPilot.exe").resolve()))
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
        page = b.new_page(viewport=dict(width=1350, height=840))
        page.set_default_timeout(5500)
        page.on("pageerror", lambda e: print("JS ERROR", e))
        page.on("dialog", lambda d: d.accept())
        page.goto(config["url"] + "/#" + config["admin"])
        click = lambda t: page.get_by_role("button", name=t, exact=True).first.click()
        page.locator("#empty button").click()
        page.locator("#namebox").fill("独立浏览器")
        click("创建")
        click("启动")
        click("允许 AI")
        from playwright.sync_api import expect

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
        assert not tool(
            c,
            "run",
            steps=[
                dict(op="open_browser", url="about:blank"),
                dict(op="browser_snapshot"),
            ],
        ).get("isError")
        expect(page.locator("#fullTake")).to_be_visible()
        assert tool(c,"run",steps=[dict(op="native_take")]).get("isError")
        click("人工接管")
        page.wait_for_selector("#tools")
        assert page.locator("#typing").count() == 0
        assert tool(c, "run", steps=[dict(op="type_text", text="bad")]).get("isError")
        page.wait_for_selector("#screen")
        page.wait_for_timeout(1000)
        click("全屏接管")
        expect(page.locator("#nativeNotice")).to_contain_text("预检通过", timeout=12000)
        expect(page.locator("#nativeGo")).to_be_enabled()
        page.screenshot(path="work/native06.png")
        page.locator("#nativeCancel").click()
        expect(page.locator("#badge")).to_have_text("人工接管")
        assert tool(c,"run",steps=[dict(op="type_text",text="blocked")]).get("isError")
        # Exercise opt-in without allowing a real desktop switch.
        page.evaluate("""() => {
          window.savedRun=nativeRun
          window.takes=0
          nativeRun=async probe=>{if(probe)nativeGo.disabled=false;else window.takes++}
          localStorage.setItem(pref('quickNative'),'1')
        }""")
        page.locator("#fullTake").click()
        assert page.evaluate("window.takes") == 1
        page.locator("#nativeCancel").click()
        page.locator("#fullTake").click(modifiers=["Shift"])
        assert page.evaluate("window.takes") == 1
        expect(page.locator("#fastTake")).not_to_be_checked()
        page.locator("#nativeCancel").click()
        page.evaluate("() => {nativeRun=window.savedRun}")
        print("native readiness, cancel and MCP rejection PASS")
        page.screenshot(path="work/ui.png")
        print(page.locator("#status").inner_text())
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
