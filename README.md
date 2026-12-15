# WeChat Mac RPA

![CI](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/ci.yml/badge.svg)
![Quality](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/quality.yml/badge.svg)
![CodeQL](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/codeql.yml/badge.svg)
![License](https://img.shields.io/badge/License-MIT-blue.svg)
![GitHub stars](https://img.shields.io/github/stars/wq19901103wq/wechat-mac-rpa?style=social)
![GitHub forks](https://img.shields.io/github/forks/wq19901103wq/wechat-mac-rpa?style=social)
![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)
![macOS](https://img.shields.io/badge/macOS-12+-000000?logo=apple)

**中文** | [English](README_EN.md)

让 AI 通过微信界面交互并生成回复。当前 Bot 默认通过截图/OCR 感知消息，私聊、群聊统一使用 digital-human production 生成器。截图消息使用首次观察时间，缺少可靠时间或明确发言人时拒绝生成。详见 [digital-human 接入](docs/03-guides/DIGITAL_HUMAN_DRAFT.md)。

从 [项目文档索引](docs/INDEX.md) 按问题找对应章节、负责代码和已有日志。

基于**多模态视觉感知**与**LLM Agent**的 macOS 微信自动化框架。截图/OCR 用于识别聊天与消息，digital-human 负责生成回复，系统级自动化负责界面交互。

核心设计：**感知 → 推理 → 行动 → 记忆 → 数据飞轮**，五个子系统构成完整的认知闭环。每一次认知循环的完整链路都被结构化日志逐条记录，形成**可追溯、可回归、可量化**的生产质量资产。

---

## 快速开始

- **源码依赖**：工作区默认使用相邻的 `../digital-human` 主仓库。选择配套存档后，Bot 加载存档里的生成源码。RPA 通过常驻子进程调用草稿函数，优先使用 DH 自己的 `.venv`。详见 [接入说明](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#源码依赖)。
- **环境**：macOS 12+，Python 3.10+，微信 Mac 版
- **依赖**：微信原始采集与读取由独立的公开 `wechat-reader` 库提供，可通过 HTTPS 匿名安装，无需 GitHub token。执行 `python3 -m venv .venv`，然后 `.venv/bin/python -m pip install -r requirements.txt`，安装与个人助理相同的固定提交；运行时使用同一个项目虚拟环境，避免混用全局 Anaconda 依赖。离线开发与 CI 访问见 [共用微信读取](docs/wechat-reader.md)。
- **配置**：复制 `.env.example` 为 `.env`，填入所需 API Key；复制 `config/digital_human.json.example` 为 `config/digital_human.json`，配置 DH 的 `repository`、`instance`、私有材料 `instances_root`、`env_file`，可显式指定 `settings_file`。准备实例的 production 材料，详见 [digital-human 接入](docs/03-guides/DIGITAL_HUMAN_DRAFT.md)
- **隐私**：`.env` 与 `data/` 默认不进入 Git；不要把 API Key、聊天记录或真实人设提交到仓库
- **权限**：Bot 依赖 macOS 辅助功能/屏幕录制权限，详见下文[权限说明](#权限说明)
- **仅生成草稿**：`.venv/bin/python scripts/digital_human_draft.py --screenshot`，只输出草稿，不发送消息。
- **启动 Bot**：`.venv/bin/python run_bot.py`，按发送策略处理消息，静默白名单内仍可能自动发送。
- **Bot 解释器**：在仓库根目录的 `.env` 用 `WECHAT_RPA_PYTHON` 指定已安装项目依赖的 Python。手动、定时任务和 LaunchAgent 都由 `run_bot.py` 读取这一设置。进程环境中的同名变量优先，未指定时沿用 `.venv`。启动日志 `Bot 启动环境` 记录实际解释器、架构和进程号。遇到 Apple Silicon 上的 Vision 错误见 [OCR 排查](docs/04-troubleshooting/TROUBLESHOOTING.md#empty-ocr)。
首次接手代码看 [AI 快速上手](docs/01-quickstart/AI_QUICKSTART.md)。

### 切换微信 Bot 版本

在运行 Bot 的 Mac 上双击 [切换微信版本.command](切换微信版本.command)，按序号选版本，直接回车退出。也可以在仓库根目录运行 `./切换微信版本.command status` 查看版本，或运行 `./切换微信版本.command previous` 切回上一版。再次执行可切回来。**选版本会启动 Bot，静默模式、白名单、群聊开关和审核选项随版本切换，可能实际发送消息。**

切换器等当前轮次释放微信界面锁，再停止本项目的 Bot。初始化成功才保存选择，后续启动沿用该版。目标启动报错或超过 6 分钟时，切换器在确认目标进程退出后尝试恢复原版。启动日志在 `data/logs/bot-switch.log`。运行中才发现的问题可手动切回。

首次接入用 `./切换微信版本.command baseline <在用提交号> "原版"` 登记已知线上代码。以后用 `./切换微信版本.command save <提交号> "说明"` 保存候选，再从菜单选择。只更新读取库、生成器或运行配置时也要保存，可沿用同一个提交号。配套内容变化时会得到独立版本号。保存和查看都不会启停 Bot。

- **配套**保存指定提交的 `src/`、`scripts/`、`prompts/` 和 `skills/`，以及保存时本机的微信读取包、补充提示词、DH 生成源码、生成器版本和设置、Bot 运行选项。切换时先核对存档，损坏时保留运行中的 Bot。运行选项清单在 `bot_bundle.py` 的 `OPTIONS`，启动时显式传入的环境变量仍优先。
- **旧存档**共用本机依赖。用 `./切换微信版本.command complete <旧存档完整提交号>` 补齐后标为**补录**。补录采用当下的本机材料，无法据提交号还原未保存的历史配置。原文件保留，运行中版本在下次启动时加载补录内容。
- **共用内容**包括启动器、Python 环境、连接地址和密钥、聊天、记忆、发送及待确认记录。切回旧版不会倒退业务数据。带训练来源证明的生成器还依赖[原路径的版本材料](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#源码依赖)。请保留这些材料和本机私有存档 `backups/bot-versions/`，不要上传。数据库结构和环境依赖的变更需另行安排回退。

<a id="bot-service"></a>
### Bot 常驻（LaunchAgent）

```bash
# 安装并启动（登录自动启动；异常退出自动重启，正常 exit 0 不重启）
scripts/install_bot_launchagent.sh

# 仅生成 plist 不启动 / 卸载
scripts/install_bot_launchagent.sh install --no-start
scripts/install_bot_launchagent.sh uninstall
```

- 查看状态：`launchctl list | grep com.wechat-mac-rpa.bot`
- 日志：`tail -f data/logs/bot_launchd.out.log data/logs/bot_launchd.err.log`
- 单实例互斥由 `run_bot.py` 的 `SingleInstanceLock` 保证；手动前台运行前请先停止 LaunchAgent。

<a id="admin-service"></a>
### 管理后台（LaunchAgent 常驻）

```bash
# 首次加载（用户登录时自动启动，崩溃自动重启）
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.wechat-mac-rpa.admin.plist
launchctl enable gui/$(id -u)/com.wechat-mac-rpa.admin
launchctl kickstart gui/$(id -u)/com.wechat-mac-rpa.admin
```

- 查看状态：`launchctl list | grep com.wechat-mac-rpa.admin`
- 手动重启：`launchctl kickstart -k gui/$(id -u)/com.wechat-mac-rpa.admin`
- 停止服务：`launchctl bootout gui/$(id -u)/com.wechat-mac-rpa.admin`
- 日志：`tail -f logs/admin-launchd.log logs/admin.log`
- 前台运行：`python3 scripts/admin.py`

---

## 权限说明

Bot 通过 macOS 公开 API 与微信交互，需要以下系统权限：

| 权限 | 用途 | 设置位置 |
|------|------|---------|
| **屏幕录制** | `screencapture` 截取微信窗口画面 | 系统设置 → 隐私与安全 → 屏幕录制 → 终端/运行 Bot 的应用 |
| **辅助功能** | AppleScript 控制微信窗口（点击、输入、激活） | 系统设置 → 隐私与安全 → 辅助功能 → 终端/运行 Bot 的应用 |
| **自动化** | System Events 进程间通信（keystroke、click） | 首次运行时会弹窗授权 |

> 权限必须授予**实际启动 Bot 的应用**。生产运行使用普通终端或 LaunchAgent。截图失败、点击无效或行为异常时见 [按症状排查](docs/04-troubleshooting/INDEX.md#symptoms)。

---

## 系统架构

### 总览：五层认知闭环

```mermaid
graph LR
    subgraph Perception["感知层"]
        C[窗口截图]
        P[视觉理解 + 布局解析]
        W[全量聊天记录初始化]
    end

    subgraph Reasoning["推理层"]
        R[回复决策 → Digital Human]
    end

    subgraph Action["行动层"]
        A[UI 交互抽象]
    end

    subgraph Memory["记忆层"]
        M[LLM Wiki + 向量数据库]
    end

    subgraph Flywheel["数据飞轮"]
        D[离线 Judge / Gen 迭代]
    end

    C --> P
    P -->|PerceptionResult| R
    R -->|ActionResult| A
    A -->|反馈| M
    M -->|上下文| R
    W -->|全量聊天记录初始化| M
    A -->|生产数据| D
    D -.->|采用决定| R
```

---

### 感知层：把像素变成结构化数据

感知层的任务是**忠实还原界面上的文字、布局和状态**，不"理解"对话，只负责提取。

项目保留以下 OCR 感知管道：

- **SmartPipeline** 的 OCR 路径：本地预判 + 多模态 API 兜底。先用像素 Diff 判断截图是否有实质变化，无变化时零 API 调用直接跳过；有变化时调用多模态大模型提取消息内容。
- **VisionPipeline**（Fallback）：纯本地 OCR 备用管道，在多模态 API 不可用时降级运行。

当前默认入口为 SmartPipeline 截图/OCR 路径。digital-human 的观察输入使用截图捕获时间，无需原始聊天 ID；该时间仅代表首次观察，不代表微信发送时间。下图描述感知流程。

```mermaid
graph TB
    Capture[窗口截图] --> Hash{全图哈希比对}
    Hash -->|相同| Reuse[复用上轮结果<br/>零 API 调用]
    Hash -->|变化| Diff{分区像素 Diff}
    Diff -->|消息区/列表区有变化| API[多模态 API<br/>qwen3.6-flash]
    Diff -->|均静止| Skip[本地跳过]
    API --> Layout[布局解析]
    Layout --> Result["PerceptionResult<br/>结构化消息 + 坐标"]
```

---

### 推理层：回复决策与生成

Bot 从感知结果提取可回复消息，按回复策略决定是否生成。群聊和私聊通过同一个 Digital Human 桥接入口，返回的草稿由 RPA 按发送策略处理。选例、资料查询和调用追踪见 [Digital Human 接入](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#rpa-与-dh-的调用边界)。


---

### 记忆与历史消息

历史消息的读取与存储由[共用微信组件](docs/wechat-reader.md)提供。当前生成如何使用近期聊天、Wiki 和人物资料，见 [Digital Human 接入](docs/03-guides/DIGITAL_HUMAN_DRAFT.md)。RPA 本地记忆检索和索引维护见[记忆检索说明](docs/03-guides/MEMORY_SEARCH_SPEC.md)。早期设计见[历史文档索引](docs/archive/README.md)。

如需向 DH 导出 RPA 数据库中的历史，可显式指定聊天 ID 映射（不按同名群或显示名推断）：

```bash
python3 scripts/export_dh_history.py \
  --database data/chat_history.db \
  --source-chat-ids '{"local-room":"source-room"}' \
  --self-account owner \
  --output data/dh-history.jsonl \
  --sent-replies-db data/reply_cases.db \
  --sent-output data/dh-sent-replies.json
```

路径和账号须替换为本地实际值。两个发送记录参数须同时提供，也可同时省略。读取源数据库时使用只读连接，输出文件必须尚不存在。历史仅保留最后一个未知时间缺口之后的连续记录；图片等非文本内容只保留类型占位，不把 OCR 当作可靠原文。发送记录包括已确认发送和部分成功发送的文本，按聊天来源区分；原始聊天 ID 缺失时，仅用历史库中完全一致的消息定位。两个输出均包含私人数据，应留在被忽略的 `data/` 下。


---

### 行动层：把文本变成界面操作

行动层负责把推理层的决策翻译成对微信 GUI 的实际操作。面对不稳定的 GUI 环境（窗口可能被遮挡、焦点可能丢失、剪贴板可能被污染），我们用 **UIInteractor** 抽象所有坐标级交互，上层 Action 基于该抽象实现，便于替换底层自动化方案。

行动层目前覆盖四类核心动作，均基于同一套 UI 抽象，内置安全机制（frontmost 验证、异常熔断、剪贴板清理）：

- **消息发送**：文本通过 AppleScript 写入剪贴板并粘贴到输入框，发送前做剪贴板内容回读验证。
- **文件/图片发送**：文件通过 AppleScript 将 POSIX 文件对象设置到剪贴板，再粘贴发送；图片发送复用同一剪贴板通道。`send_file` 作为动态工具向 Agent 暴露，可发送 `data/shareable_files.json` 白名单中的文件。
- **聊天切换**：从感知层获取左侧聊天列表项，坐标转换后调用 `cliclick` 点击目标聊天；加入 1 秒全局点击冷却，避免高频连点导致微信窗口布局异常。
- **登录恢复**：检测扫码/掉线弹窗，自动点击登录按钮并等待重连。

Bot 每个 tick 检测并切换到未读数最高的聊天逐个处理，同一目标在短时间内不会重复切换。

```mermaid
graph TB
    Decision["回复决策"] --> UI["UIInteractor 抽象<br/>点击 / 聚焦 / 输入"]
    UI --> Send["消息发送"]
    UI --> Media["文件 / 图片发送"]
    UI --> Switch["聊天切换"]
    UI --> Recovery["登录恢复"]
    Send --> Verify["剪贴板验证"]
    Media --> Verify
    Verify --> Log["结构化日志"]
```

---

### 数据飞轮设计

Judge 和生成器各自沿用[现行 SOP](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop)。从[历史迭代记录](docs/INDEX.md#iteration-history)查已有结论、冻结评测材料和采用决定。


---

## 工程基础设施

- **Benchmark Dashboard**：自动生成可视化报告，汇总各 benchmark 的历史趋势与当前状态
- **管理后台**：内置 FastAPI 开发者后台（`scripts/admin.py`），提供 Dashboard、Tick 查看、人工标注、截图 OCR、Benchmark 报告、实验管理
- **全链路 Profile**：整个链路植入统一的性能打点，覆盖截图、OCR、布局、生成、记忆、发送各阶段

---

## 离线评测

从 [现行实验 SOP](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop) 找流程和数据口径，从 [评测结果与日志](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#results) 查已保存的结果。早期 Benchmark 成绩见 [历史归档](docs/archive/README.md#historical-benchmarks)。

---

## 项目结构

```
wechat-mac-rpa/
├── src/
│   ├── bot/               # L5: 主循环编排
│   ├── perception/        # L3.5: SmartPipeline / VisionPipeline
│   ├── layout/            # L3: 布局解析
│   ├── message/           # L3: 消息提取
│   ├── session/           # L4: 回复状态与会话存储桥接
│   ├── reply/             # L4: 回复策略与 Digital Human 桥接
│   ├── memory/            # L4: 记忆系统（工作 / 会话 / 长期记忆 + LLM Wiki + Overrides）
│   ├── tools/             # L4: 工具注册 + 内置工具
│   ├── action/            # L4: UI 交互 / 消息发送 / 聊天切换 / 登录恢复
│   ├── capture/           # L2: 窗口截图
│   ├── ocr/               # L2: macOS Vision 文字识别
│   ├── models/            # L1: 领域模型
│   ├── db/                # L1: SQLite 兼容导出与资料仓库
│   ├── llm/               # LLM 客户端（Kimi 本地代理 / DashScope API）
│   ├── logging/           # 结构化日志与全链路追踪
│   ├── utils/             # L1-L5 共享工具
│   ├── badcase/           # Badcase 闭环（数据库 / 生成器 / Judge / 审核）
│   └── tests/             # 9 个 benchmark 套件 + 单元测试
├── tests_integration/     # 集成测试（真实截图 + 端到端）
├── scripts/               # 后台 / Dashboard 生成 / 实验框架 / 数据迁移
│   └── db/                # 数据库迁移、备份、去重脚本
├── docs/                  # 完整文档体系
│   ├── 01-quickstart/
│   ├── 02-architecture/
│   ├── 03-guides/
│   ├── 04-troubleshooting/
│   └── 05-meta/
├── data/                  # 运行时数据（gitignored）
│   ├── debug/             # tick 级 debug JSON
│   ├── logs/              # 运行日志
│   ├── screenshots/       # 截图存档
│   ├── memory/wiki/       # 用户/群聊/话题 wiki
│   ├── memory/cache/      # BGE 语义索引（vector_index_dense_messages.pkl）
│   ├── benchmark_history/ # Benchmark 历史数据
│   ├── experiments/       # 实验结果归档
│   └── cases.db           # Badcase 核心数据库
├── prompts/               # 系统 prompt 模板
├── skills/                # 可插拔 Skill（Markdown）
├── models/                # 模型配置与缓存
└── run_bot.py             # 生产环境入口
```

---

## 数据模型

[共用微信组件](docs/wechat-reader.md)维护 SQLite 原始消息和去重。RPA 的 [GlobalStore](docs/02-architecture/MODULE_INDEX.md#session-store)负责回复状态和发送标记。旧 schema、数据模型迁移方案和评审见[历史文档索引](docs/archive/README.md)。


---

## 核心术语

| 术语 | 说明 |
|------|------|
| **Tick** | Bot 主循环的一轮，包含感知、合并消息、回复决策与动作 |
| **Perception** | 感知层，将微信窗口截图转换为结构化数据（聊天名、消息列表、未读数等） |
| **Layout** | 布局解析，把 OCR 文字元素按 UI 区域分组（聊天列表、标题栏、消息区等） |
| **SmartPipeline** | 感知层实现之一：OCR + 视觉模型 API，带像素 diff 缓存，降低 API 调用频率 |
| **GlobalStore** | 跟踪会话回复状态并接入共用消息存储 |
| **Judge** | 评估回复的组件，迭代和采用按现行 Judge SOP |
| **Skill** | Markdown 格式的可插拔知识卡片，可被工具动态加载 |

## 文档索引

从 [项目文档索引](docs/INDEX.md) 进入离线实验、回复质量、运行排查与架构资料。

---

## License

本项目采用 [MIT License](LICENSE) 开源。

---

## 数据安全

- **OCR 路径**：通过 macOS 公开 API 截取微信窗口画面，不再依赖额外的本地读库服务。
- API Key、原始数据库、聊天记录和记忆索引保存在本地 `.env`、`data/` 目录，不上传至本项目自建服务器。启用外部 LLM / 多模态 API 时，相关 Prompt 或截图会按功能需要发送给所配置的 API 服务商，请同时遵守服务商的数据政策。

## 免责声明

本项目仅用于个人学习和研究目的。使用自动化工具操作微信可能违反微信用户协议，请自行评估风险。本项目作者不对任何使用后果负责。

---

## Star History

[![Star History](docs/assets/star-history.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/stargazers)

---

如果这个项目对你有启发，欢迎点个 ⭐ 支持一下——这是开源项目最好的鼓励。
