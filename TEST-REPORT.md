# DeskPilot 0.5.0 Beta 1 测试报告

Windows x64 本机测试，使用临时数据、独立端口和本地测试页面。结果只反映这次运行。

| 项目 | 结果 |
| --- | --- |
| 总览 | 读取会话和 AI 完成提示，按原文复制绑定指令。列表模式及模拟标签页隐藏后均未再次请求缩略图 |
| 标签页 | 新建、切换、关闭通过。两个页面分别收到指定文字。另测 200 次激活命令，返回的 ID 均符合预期 |
| 网页交互 | 右键、双击和拖动事件通过。选区复制使用模拟剪贴板，没有覆盖日常剪贴板 |
| 连续输入 | 1,000 个字符及光标位置匹配。中文合成、取消、全选和删除通过 |
| 预览 | 30 FPS 档的本地动态页 4 秒内平均 29.5 FPS。以浏览器画面更新计数 |
| 布局 | 1440×900、1024×680、800×500、390×760 主面板均未溢出 |
| 并发 | 五个独立 Chrome 工作空间并行输入、截图和重启恢复通过 |
| 启停 | 300 轮空工作空间启停及窗口查询，中位 668 ms。末轮服务进程约 31.93 MiB，不含托盘、Chrome 和引擎 |
| 控制权 | 两个临时空间轮换 200 次，过期写入被拒绝，文本缓冲区未串用 |
| 升级 | 0.4 测试资料在 0.5 中读回，工作空间、工作流、localStorage 和持久 Cookie 均保留。没有操作用户资料 |
| 长期测试 | 已启动 24 小时低负载测试，打包时尚未完成。每分钟采集两个临时空间的窗口、一个 Chrome 空白页快照及服务进程资源 |

未覆盖所有网站的原生菜单、复杂拖放、物理键鼠、系统通知投递和跨显示器 DPI 变化。浏览器权限及页面本身会影响剪贴板和通知。旧版长期测试最后一条记录为 17481 秒，缺少完成记录，未计为通过。

## 在源码仓库复测

安装 requirements.txt、Playwright、psutil 和系统 Chrome，运行 build.ps1 后从仓库根目录执行。测试日志、浏览器测试资料及截图不要公开分享。

    $env:TAB_STRESS='1'
    $env:STRESS='1'
    python tests/dashboard.py
    python tests/editing.py
    python tests/qa.py
    python tests/responsive.py
    python tests/interaction.py
    python tests/ai_browser.py
    python tests/profiletest.py
    python tests/performance.py .\dist05\app\DeskPilot.exe 300
    python tests/soak.py --seconds 86400 --switches 200
    python tests/upgrade.py <旧版程序路径> .\dist05\app\DeskPilot.exe
