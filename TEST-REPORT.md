# DeskPilot 0.4.0 Beta 1 测试记录

本机 Windows x64，测试使用独立的临时目录和端口。所有耗时均为本次测量，无法保证其他电脑相同。长期测试仍在进行，本记录不代表正式版验收。

| 测试 | 结果 |
| --- | --- |
| 启停压力 | 开发构建中 3 个空空间轮换 200 次，每轮启动、接管、列出窗口、停止，中位 691 ms。第 200 轮服务进程约 33.23 MiB。退出后未见该测试的引擎残留 |
| 低负载 | 无托盘测试服务在 5 秒采样内 CPU 约 0%，内存约 33 MiB。与 0.3 接近。未计入 Chrome 和引擎 |
| 并发 | 5 个独立 Chrome 空间并行输入、截图、重启和存储恢复通过 |
| 控制权 | 2 个临时空间轮换 100 次，过期版本写入均被拒绝，两个空间内的独立文本缓冲区保持原值。另测了中途暂停 MCP 批量操作 |
| 输入 | 1280×800、1600×900、1920×1080 分别连续键入 500 个字符，验证完整文本和光标位置。中文合成、取消、全选、删除、Shift 选区及 Enter、Tab 通过 |
| 滚轮 | 1600×900 验证嵌套滚动区、反向回顶和外层滚动。未测物理触控板手势 |
| 动态页 | 目标 30 FPS 档，本地动态网页 4 秒采样约 29.25–29.5 FPS。按前端图片更新计数，不能代表端到端输入延迟或原生桌面帧率 |
| 布局 | 1440×900、1024×680、800×500、390×760 循环调整视口，主面板无溢出。未实测跨物理显示器不同 DPI |
| 原生控件 | 测试程序输入中文成功，前台窗口未改变 |
| 升级 | 用 0.3 创建测试空间和工作流，写入 localStorage 及一个持久 Cookie。停止测试空间后用 0.4 读回成功。未迁移用户数据，真实网站登录仍取决于网站策略 |
| 长时间运行 | 已启动 8 小时测试。两个临时空间，其中一个运行 Chrome 空白页，每分钟检查一次窗口、快照和进程资源。仅覆盖低负载，不代表长时间高帧率交互 |

## MCP 返回体测量

本地页面包含 8 个输入框和 8 个链接。用 o200k_base 统计单次快照文本，不包含工具描述和模型输出。完整格式 538 个 Token，默认精简 506 个，降幅约 6%。仅请求正文为 31 个，此时不返回控件和链接。默认精简未达到预期的 20% 降幅。相同字段的重复观察返回 UNCHANGED。

## 复测

在仓库根目录完成构建，安装系统 Chrome、playwright、psutil。payload.py 还需 tiktoken。原生控件测试使用 .NET Framework 的 csc.exe，将 tests\Test.cs 以 /target:winexe 编译为 work\DpTest.exe。

    $env:STRESS = '1'
    python tests/editing.py
    python tests/interaction.py
    python tests/qa.py
    python tests/responsive.py
    python tests/profiletest.py
    python tests/payload.py
    python tests/performance.py .\dist\app\DeskPilot.exe 200
    python tests/isolation.py .\dist\app\DeskPilot.exe
    python tests/soak.py --seconds 28800 --switches 100
    python tests/upgrade.py <旧版程序路径> .\dist\app\DeskPilot.exe

测试数据仅存放在 work 下。测试过程请保持电脑开机，长期测试末尾会停止该测试创建的临时桌面。不要把测试数据或使用后的程序目录打包分享。
