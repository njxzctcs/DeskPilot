# DeskPilot 0.7.0 测试记录

沿用 0.6.0-alpha.2 主程序，更新控制台和 NativeGuard。使用独立临时数据运行 qa、takeover、responsive、toolbar，均通过。验证了预检、取消、MCP 权限、标签导航、应用授权、模拟快速接管及 Shift 恢复确认。

ToolbarSize 验证了 60 组布局、100 组选区、5 档超时计算及模拟剪贴板成功和失败。未切换物理显示器、写入真实剪贴板或长时间等待空闲返回。双屏混合 DPI、快捷键冲突和实际紧急返回仍需人工验收。

# DeskPilot 0.6.0 Alpha 2 测试记录

在 Windows 上使用独立的临时工作空间及端口测试。未对用户工作空间做自动启停操作。

| 检查项 | 结果 |
| --- | --- |
| 打包版预检 | 在临时隐藏桌面创建 WinForms 返回窗口、注册 Ctrl + Alt + F11、检测心跳并退出成功。没有切换物理屏幕 |
| 确认流程 | 全屏接管从 AI 模式和人工模式均可进入，自动预检，预检成功后可取消，取消后 AI 写入仍被拒绝 |
| 悬浮工具栏后端 | 临时工作空间内通过启动 Chrome、跳转、前进、后退、刷新、新建标签页、独立页面导航、切换及关闭、无效标签拒绝、启动测试 EXE 和撤销授权 |
| MCP 隔离 | 通过 MCP 运行原生接管动作被拒绝 |
| 守护进程模拟 | 3 组单元测试覆盖缺少确认、过期请求、空桌面、测试模式、接管期间的互斥、独立空间和异常退出处理 |
| 控制台回归 | 常规 QA、网页标签、总览、网页编辑、滚动及四档视口布局通过 |

预检验证了组件通信，不会实际点击悬浮工具栏。尚未验证真实 SwitchDesktop、在物理键盘上触发热键、双屏显示、切换后输入法、120 秒超时返回、锁屏和进程崩溃后的实际恢复。预检只确认窗口、热键注册和消息循环就绪，不能保证系统一定允许切换或返回。

## 复测

先构建 dist06a2/app，安装 Playwright 和 Chrome。下列测试不切换当前输入桌面。测试服务会拒绝真实切换请求，测试临时资料位于 work 目录。

    python tests/takeover.py
    python tests/qa.py
    python tests/responsive.py
    python tests/dashboard.py
    python tests/editing.py
    python tests/interaction.py

工具栏后端测试需要先使用 .NET Framework csc.exe 将 tests\Test.cs 编译为 work\DpTest.exe，再运行 python tests/toolbar.py。

截图按钮通过 36 组布局测试、模拟剪贴板写入成功及失败测试及接管预检。未实测物理屏幕截图或系统剪贴板粘贴。
