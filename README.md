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

通过 macOS 微信界面读取消息、起草回复和发送文本。微信读取库负责截图识别和原始消息存储，RPA 选择待回复消息、核对目标会话并确认发送结果。

## 数字人如何用你的口吻回复？

**[Digital Human（DH）](https://github.com/wq19901103wq/digital-human)** 负责起草和审核微信回复。它会从历史聊天中找出你在相似场景下的回答，结合眼前的对话写出草稿。你也可以在 DH 里用同一组对话比较不同版本的回复，看看哪一版更像自己。

**[试跑离线演示](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#dh-demo)** · [接入自己的模型](https://github.com/wq19901103wq/digital-human#快速开始) · [查看历史示例如何选取](https://github.com/wq19901103wq/digital-human/tree/main/src/generator/fewshot) · [查看审核规则](https://github.com/wq19901103wq/digital-human/tree/main/prompts/review)

[演示脚本](https://github.com/wq19901103wq/digital-human/blob/main/scripts/offline_demo.py)用合成群聊、私聊和模拟模型响应跑通训练与评测。无需微信账号、个人聊天记录或 API 密钥。

## 使用微信 RPA

| 想做什么 | 从这里开始 |
| --- | --- |
| 查看 Bot 是否在运行、选了哪个版本 | `./切换微信版本.command status`，只查看状态 |
| 只读历史或采集消息 | [共用微信读取](docs/wechat-reader.md#独立采集)，持续采集可能切聊和改变已读状态 |
| 只看生成的草稿 | [草稿命令](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#草稿与自动回复)，不会发送，也不执行发送双审 |
| 配置自动回复、检查白名单 | [Bot 运行指南](docs/03-guides/AUTO_BOT_GUIDE.md) |
| 有草稿却没发、怀疑被误拦 | [按阶段排查](docs/04-troubleshooting/TROUBLESHOOTING.md#no-send) |

更多入口见[项目文档索引](docs/INDEX.md)。

---

## 快速开始

- **源码依赖**　工作区示例配置指向相邻的 [`../digital-human`](https://github.com/wq19901103wq/digital-human)。DH 需要提供生成入口、`src/review/` 和 `prompts/review/`，并准备好实例材料。配套存档使用随包保存的源码和提示词。详见[版本与依赖](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#源码依赖)。
- **环境和权限**　macOS 12+、Python 3.10+、微信 Mac 版。为实际启动应用授予[所需权限](#权限说明)。
- **安装**　运行 `python3 -m venv .venv`，再运行 `.venv/bin/python -m pip install -r requirements.txt`。依赖包括固定提交的[微信读取库](docs/wechat-reader.md)。
- **配置**　按 [.env.example](.env.example) 和 [DH 配置示例](config/digital_human.json.example) 创建本机 `.env` 和 `config/digital_human.json`。填写 API 密钥、DH 仓库路径和实例，详见[本机配置](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#本机配置)。
- **隐私**　密钥、聊天记录、个人材料和运行存档只保存在本机私有目录。
- **试用草稿**　`.venv/bin/python scripts/digital_human_draft.py --screenshot` 读取当前微信窗口并输出草稿。截图识别和生成可能调用付费服务。
- **启动 Bot**　先核对[实际配置和发送范围](docs/03-guides/AUTO_BOT_GUIDE.md)，再运行 `.venv/bin/python run_bot.py`。这会启动聊天轮询，**可能自动发送消息**。
- **Bot 解释器**　显式进程环境变量 `WECHAT_RPA_PYTHON` 优先，其次读取选中存档或工作区的配置，默认用项目 `.venv`。启动日志 `Bot 启动环境` 记录实际解释器、架构和进程号。遇到 Apple Silicon 上的 Vision 错误见 [OCR 排查](docs/04-troubleshooting/TROUBLESHOOTING.md#empty-ocr)。

首次接手代码看 [AI 快速上手](docs/01-quickstart/AI_QUICKSTART.md)。

### 切换微信 Bot 版本

在运行 Bot 的 Mac 上双击 [切换微信版本.command](切换微信版本.command)，按序号选版本，直接回车退出。也可以在仓库根目录运行 `./切换微信版本.command status` 查看版本，或运行 `./切换微信版本.command previous` 切回上一版。再次执行可切回来。**选版本会启动 Bot，静默模式、白名单、群聊开关和审核选项随版本切换，可能实际发送消息。**

切换器等当前轮次释放微信界面锁，再停止本项目的 Bot。初始化成功才保存选择，后续启动沿用该版。目标启动报错或超过 6 分钟时，切换器在确认目标进程退出后尝试恢复原版。启动日志在 `data/logs/bot-switch.log`。运行中才发现的问题可手动切回。

首次接入用 `./切换微信版本.command baseline <在用提交号> "原版"` 登记已知线上代码。以后用 `./切换微信版本.command save <提交号> "说明"` 保存候选，再从菜单选择。只更新读取库、生成器或运行配置时也要保存，可沿用同一个提交号。配套内容变化时会得到独立版本号。保存和查看都不会启停 Bot。

- **配套**保存指定提交的 `src/`、`scripts/`、`prompts/` 和 `skills/`，以及保存时本机的微信读取包、补充提示词、DH 生成与审核源码、提示词、生成器版本、设置和 Bot 运行选项。切换时先核对存档，损坏时保留运行中的 Bot。运行选项清单在 [bot_bundle.py](bot_bundle.py) 的 `OPTIONS`，启动时显式传入的环境变量仍优先。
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

### 一条回复经过哪些步骤

```mermaid
flowchart TD
    A[微信窗口] --> B[截图识别与消息去重]
    B --> C{RPA 有可回复消息吗}
    C -->|无| Z[继续轮询]
    C -->|有| D[DH 生成草稿]
    D -->|空草稿| Z
    D -->|非空| E{需要信息核对吗}
    E -->|否| F{DH 初审和复审都通过吗}
    E -->|是| J{信息核对通过吗}
    J -->|通过| F
    J -->|首次退回| K[纠正一次并重新核对]
    K --> J
    J -->|再次退回| Z
    F -->|否| Z
    F -->|是| G{RPA 确认当前会话吗}
    G -->|否| Z
    G -->|是| H[逐条提交文本]
    H --> I[后续轮询核对本人新气泡]
```

图中展示放行条件。开启并行审核和提前审核时，初审和复审可与信息核对同时开始。改稿后需要重新审核。详见 [DH 审核流程](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#review-stages)。

### 截图识别

[BotPerceptionPipeline](src/perception/bot_pipeline.py) 使用共用读取库判断画面变化。需要云端识别时，同一张截图交给本地布局解析和 `qwen3.7-flash` 并行处理。云端失败时本轮停止操作，下一轮再试。截图消息采用首次观察时间，微信原始发送时间可能更早。

静止画面也有定时复查。Bot 与独立采集器各有缓存，未打开聊天时的本地等待仅适用于独立采集器。刷新条件和成本排查见[截图识别用量](docs/wechat-reader.md#静止画面与云端识别用量)。

### 回复与审核

群聊和私聊共用 [DH 桥接](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#rpa-与-dh-的调用边界)。RPA 保留原始记录，排除系统通知后把待回复消息和上下文交给 DH。[DH Review](https://github.com/wq19901103wq/digital-human/tree/main/src/review) 负责信息核对和发送双审。要确认实际加载的提示词，见[调用来源](docs/03-guides/PROMPT_SPEC.md)。离线 Judge 负责评分，不参与微信发送决策。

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
- **文件/图片发送**由动作层提供。文件通过 AppleScript 写入剪贴板后粘贴发送，图片复用同一通道。DH 自动回复只提交文本，草稿生成器没有调用 `send_file` 的权限。
- **聊天切换**：从感知层获取左侧聊天列表项，坐标转换后调用 `cliclick` 点击目标聊天；加入 1 秒全局点击冷却，避免高频连点导致微信窗口布局异常。
- **登录恢复**：检测扫码/掉线弹窗，自动点击登录按钮并等待重连。

生成和审核期间，Bot 持有微信界面锁并保持当前会话。提交前会再核对窗口标题，提交后要等后续轮询看到匹配的本人新气泡，才记为已发出。详见[发送确认](docs/04-troubleshooting/TROUBLESHOOTING.md#no-send)。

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

### 数字人开发与评测

在 DH 中，[Gen](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-GEN.md) 负责生成候选回复，[Judge](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-JUDGE.md) 负责盲测区分真人与模型回复。对比生成方案时固定 Judge，对比评分方案时固定生成器。进入 [DH 实验目录](https://github.com/wq19901103wq/digital-human/tree/main/scripts/experiments) 查看样本清理、训练和对照实验，或从 [RPA 回放记录](docs/INDEX.md#iteration-history) 追溯已做过的对照。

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
│   ├── perception/        # L3.5: BotPerceptionPipeline 与共享读取库适配
│   ├── layout/            # L3: 布局解析
│   ├── message/           # L3: 消息提取
│   ├── session/           # L4: 回复状态与会话存储桥接
│   ├── reply/             # L4: 回复策略、DH 生成与审核桥接、发送确认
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
│   ├── badcase/           # 旧版评测与人工复核工具
│   └── tests/             # 单元与接入测试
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
├── prompts/               # RPA 侧检索和信息准备等模板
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
| **BotPerceptionPipeline** | Bot 默认感知入口，复用微信读取库的缓存和识别逻辑 |
| **GlobalStore** | 跟踪会话回复状态并接入共用消息存储 |
| **Review** | DH 的信息核对、发送初审与复审，决定草稿能否进入发送环节 |
| **Judge** | 离线评分组件，迭代和采用按现行 Judge SOP |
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
