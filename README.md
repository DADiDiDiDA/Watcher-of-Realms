# 潮汐守望者 · 日常挂机

[![Release](https://img.shields.io/github/v/release/DADiDiDiDA/Watcher-of-Realms?label=release)](https://github.com/DADiDiDiDA/Watcher-of-Realms/releases/latest)
[![License](https://img.shields.io/github/license/DADiDiDiDA/Watcher-of-Realms?label=license)](LICENSE)
[![MaaFramework](https://img.shields.io/badge/framework-MaaFramework-blueviolet)](https://github.com/MaaXYZ/MaaFramework)
![Platform](https://img.shields.io/badge/platform-Windows%20%2B%20Android-3ddc84)

> 个人自用存档：基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 把《潮汐守望者》（Watcher of Realms）的日常任务自动化，项目名沿用 Tide-Watcher。
> 任务逻辑都写在 `assets/` 里，欢迎直接 copy 改造，无需询问，也无需另行告知。
> 模拟器仅在 MuMu 模拟器上测试过；若运行在 PC 端，则仅在官方服（官服）测试过。

## 它能做什么

基于 `assets/interface.json` 共提供 **24 项任务**：17 项常规任务**默认全部勾选**，另有 7 项已归档任务默认关闭。在 MAA 启动器（MFAAvalonia）的任务列表中勾选 / 取消对应项，即可自定义要运行的任务。

### 常规任务

| 任务 | 说明 | 默认勾选 | 相关选项 |
| --- | --- | --- | --- |
| **🎮 登录游戏** | 启动或进入游戏主界面，可在选项中选择启动方式 | 是 | 启动游戏方式 |
| **🎁 领取商城免费礼包** | 领取商城中的各类免费礼包 | 是 | — |
| **⚡ 一键完成** | 自动执行「一键完成」，覆盖每日目标、每周目标及其他可一键完成的内容 | 是 | — |
| **✉️领取邮件奖励** | 领取邮箱内的全部奖励 | 是 | — |
| **🎁 领取签到奖励** | 领取每日签到奖励 | 是 | — |
| **🛒 矮人超市购买** | 购买一次矮人超市金币商品并执行一次「一键购买」（需预先设好购买清单，并保证货币充足） | 是 | — |
| **💪 友情点换体力** | 使用友情点兑换体力 | 是 | — |
| **⚔️ 刷体力** | 按选项自动刷取指定副本 | 是 | 副本选择 |
| **📦 分解角色** | 自动遣散一星至三星角色，避免英雄数量超出仓库上限 | 是 | — |
| **🐉 公会巨龙** | 挑战两次公会巨龙，难度可分别在选项中设置 | 是 | 巨龙第一次难度、巨龙第二次难度 |
| **📋 领取任务奖励第一次** | 领取当前的任务奖励 | 是 | — |
| **⚡ 装备升级** | 自动将装备强化至 4 级；若每日任务没有强化装备任务则跳过（需备有可升级装备） | 是 | — |
| **🔮 英灵召唤一次** | 进行一次英灵召唤；若每日任务没有召唤任务则跳过 | 是 | — |
| **📋 领取任务奖励第二次** | 领取后续的任务奖励 | 是 | — |
| **🏛️ 公会奖励领取** | 领取公会的待领取奖励（不含公会战奖励） | 是 | — |
| **🎟️ 通行证奖励领取** | 领取通行证奖励 | 是 | — |
| **🔄 每周交易所交易** | 完成每周交易所交易 | 是 | — |

### 已归档任务

下列任务已被「⚡ 一键完成」覆盖，默认不勾选；如需单独执行请手动开启。

| 任务 | 说明 | 默认勾选 | 归档说明 |
| --- | --- | --- | --- |
| **⛏️ 矿场领取（归档）** | 领取矿场资源 | 否 | 已由「一键完成」覆盖 |
| **👥 领取友情点（归档）** | 领取并赠送友情点 | 否 | 对应「一键完成」中的「赠送和领取友情点」 |
| **⛵ 航海（归档）** | 启动航海任务（目标为上一次的派遣目标） | 否 | 对应「一键完成」中的「出海」 |
| **🌊 魔潮扫荡（归档）** | 自动扫荡魔潮副本 | 否 | 已由「一键完成」覆盖 |
| **⏰ 在线奖励领取（归档）** | 领取在线时长奖励 | 否 | 对应「一键完成」中的「每日在线奖励」 |
| **🗿 泰坦废墟任务（归档）** | 自动完成泰坦废墟领奖与扫荡 | 否 | 对应「一键完成」中的「泰坦废墟领奖和扫荡」 |
| **🚢 休伯利安（归档）** | 领取每日休伯利安奖励 | 否 | 已由「一键完成」覆盖 |

## 任务选项

| 适用任务 | 选项 | 可选值 | 默认 |
| --- | --- | --- | --- |
| 🎮 登录游戏 | 启动游戏方式 | 直接执行任务 / 启动游戏 | 直接执行任务 |
| ⚔️ 刷体力 | 副本选择 | 装备本一 / 装备本二 / 装备本三 / 神器本 | 装备本三 |
| 🐉 公会巨龙 | 巨龙第一次难度 | 噩梦Ⅲ / 噩梦IV / 深渊I | 噩梦Ⅲ |
| 🐉 公会巨龙 | 巨龙第二次难度 | 噩梦IV / 噩梦Ⅲ / 深渊I | 噩梦IV |

- **直接执行任务**（默认）：直接进入游戏执行任务。
- **启动游戏**：启动游戏应用（仅桌面端使用，模拟器环境不要选）。

## 使用前准备

- **控制器**：桌面端（Windows，窗口标题含「潮汐守望者」或「Watcher Of Realms」，`PrintWindow` 截图）或安卓端（ADB，`display_short_side: 720`）
- **模拟器**：MuMu 模拟器，分辨率建议 **720 × 1080**
- 游戏内设置：
    - 开启 **自动战斗 → 后台战斗**
    - 矮人商城：**金币购买不提示**
    - 背包 → 装备 → 排序方式 → 按 **装备等级 · 升序** 排列

### 新设备需要准备的东西（桌面端）

- 安装 **Python 3** 并加入系统 PATH
- 运行 `DependencySetup_依赖库安装_win.bat` 安装 VC++ 运行库与 .NET 10
- 安装依赖：`pip install psutil pyautogui pygetwindow opencv-python pillow`
- 手动把 `moontonlauncher.lnk` 放到 `assets/resource/agent/` 目录下

### 桌面端启动脚本说明

- 启动脚本（`assets/resource/agent/`，由 `pretask` 在桌面端任务开始前调用）已支持自动处理游戏更新：检测到「是否立即更新」确认弹窗会自动点「确定」，等待更新 / 安装完成后再自动点「开始」进入游戏。
- 每轮截图前都会把启动器窗口恢复显示并置顶，点击按钮前再抢占前台，避免启动器被其他窗口遮挡导致找不到按钮或点击落空；点击「开始」成功后自动取消置顶，不会盖住游戏窗口。

## 安装与运行

### 下载发布包（推荐）

1. 前往 [Releases](https://github.com/DADiDiDiDA/Watcher-of-Realms/releases/latest)，按操作系统与架构下载对应压缩包：
    - Windows 通常选择 `Watcher-of-Realms-win-x86_64-v*.zip`（ARM 设备选 `aarch64`）
    - macOS / Linux / Android 同理，按 `<os>-<arch>` 选择
2. 解压后运行目录中的 MFAAvalonia 启动器（Windows 为 `MFAAvalonia.exe`）。
    - 启动器为非自包含发布，若提示缺少运行时，请先安装 [.NET 10 Runtime](https://dotnet.microsoft.com/download/dotnet/10.0)
    - Android 平台压缩包不含桌面启动器，仅包含 MaaFramework 资源文件
3. 按「使用前准备」完成模拟器 / PC 端与游戏设置，在启动器中勾选任务后开始运行

### 从源码运行与打包

本仓库基于 [MaaPracticeBoilerplate](https://github.com/MaaXYZ/MaaPracticeBoilerplate) 模板：本地调试与构建流程见 [开发文档](docs/zh_cn/develop/how_to_develop.md)；推送 `v*` 标签后由 [install 工作流](.github/workflows/install.yml) 自动打包并发布 Release。

## 项目结构

```text
assets/
├── interface.json      # 任务、选项、控制器与 pretask 定义（Project Interface V2）
└── resource/
    ├── pipeline/       # 任务流水线
    ├── image/          # 图像模板
    ├── model/          # OCR 等模型
    └── agent/          # 桌面端启动脚本与素材（run_pretask.cmd、launch_via_launcher.py 等）
docs/zh_cn/develop/     # 开发与打包说明
```

## 说明

- 项目名沿用 Tide-Watcher，定位就是完成日常活跃度任务。
- 自用稳定，日常够用；遇到问题会更新修复。
- 长期不更新，即视为弃坑。
- 本项目以 [MIT License](LICENSE) 开源，仅供学习与个人使用；请遵守游戏用户协议，使用脚本产生的账号风险由使用者自行承担。
