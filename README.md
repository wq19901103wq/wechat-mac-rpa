# WeChat Mac RPA

[![CI](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/ci.yml/badge.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/ci.yml)
[![CodeQL](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/codeql.yml/badge.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/codeql.yml)
[![MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**中文** · [English](README_EN.md) · [快速开始](#快速开始) · [系统架构](#系统架构) · [使用文档](docs/INDEX.md) · [故障排查](docs/04-troubleshooting/INDEX.md#symptoms)

在 Mac 上通过微信窗口读取消息、生成草稿，并按你设置的范围自动回复。RPA 发送前核对聊天名称，发送后通过新出现的本人消息气泡确认结果。

**数字人怎么记住一个人，又怎么学会你的口吻？** [Digital Human（DH）](https://github.com/wq19901103wq/digital-human) 按需查找称呼、关系和过去聊过的事，再参考你在相似场景里的真实回复。可以先看[记忆层的例子](#dh-memory)，或用[合成对话和模拟模型试跑](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#dh-demo)，无需微信账号、私人记录或 API 密钥。

## 四层架构总览

**感知和行动在 RPA，数字人的记忆在 DH。** 推理时，RPA 先选出需要回应的消息，DH 结合当前对话、记忆和历史示例起草并审核回复。RPA 拿到通过审核的文本后，核对会话、提交并确认发送结果。

```mermaid
flowchart LR
    P["感知层 · RPA<br/>截图、OCR 与布局"] -->|会话与消息| R["推理层<br/>RPA 选消息，DH 生成与审核"]
    M["记忆层 · DH<br/>人物资料、Wiki 与历史原文"] -->|按需提供背景| R
    R -->|获准发送的草稿| A["行动层 · RPA<br/>核对会话、输入与提交"]
    A -->|下一轮观察发送结果| P
```

例如，按下回车后微信迟迟没有显示新气泡。Bot 先记录「待确认」，后续轮询看到匹配的本人新消息才确认发出。排查时可以沿着同一轮的截图、草稿、审核和提交记录，定位回复停在哪一步。

## 选择使用方式

| 你想做什么 | 入口 | 对微信的影响 |
| --- | --- | --- |
| 只采集消息 | [独立采集器](docs/wechat-reader.md#独立采集) | 单次读取当前聊天。持续采集可能切聊并改变已读状态 |
| 只看回复草稿 | [生成一条草稿](#生成一条草稿) | 读取当前窗口，输出草稿，不发送 |
| 自动回复 | [核对发送范围](#启动自动回复) | 持续轮询，符合条件时会实际发送文本 |
| 改进回复风格或审核 | [示例选择](https://github.com/wq19901103wq/digital-human/tree/main/src/generator/fewshot) · [审核规则](https://github.com/wq19901103wq/digital-human/tree/main/prompts/review) · [训练与评测](https://github.com/wq19901103wq/digital-human/tree/main/scripts/experiments) | 在 DH 中开发，离线对照无需操作微信 |

## 快速开始

在 macOS 12 或更高版本上准备 Git 和 Python。以下命令使用与 CI 一致的 Python 3.10。在空目录中执行。

```sh
git clone --recurse-submodules https://github.com/wq19901103wq/wechat-mac-rpa.git
cd wechat-mac-rpa
python3.10 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_bot.py --versions status
```

最后一条命令只查状态。首次安装通常显示 `Bot PID 未运行 · 已选版本 工作区`。已有本地存档时，启动 Bot 会沿用已选版本。新克隆若漏了子模块，在仓库根目录运行 `git submodule update --init --recursive`。

### 权限说明

登录 Mac 版微信，保持桌面会话可用。在「系统设置 → 隐私与安全性」中给**实际运行命令的应用**授予屏幕录制权限。切聊和发送还需要辅助功能权限，并按系统提示允许自动化控制。[默认点击操作](src/action/system_automation.py)使用 cliclick，请检查 `/opt/homebrew/bin/cliclick`，Apple Silicon 上可用 `brew install cliclick` 安装。

### 配置微信读取和数字人

1. 在 RPA 仓库根目录运行 `cp -n .env.example .env`，按[示例](.env.example)填写截图识别用的 `DASHSCOPE_API_KEY`。只采集时，接下来直接看[单次采集命令](docs/wechat-reader.md#独立采集)。
2. 需要草稿或自动回复时，在相邻的 `../digital-human` 中[单独安装依赖](https://github.com/wq19901103wq/digital-human/blob/main/docs/OPERATIONS.md#先验证框架)，再[配置模型并连接实例](https://github.com/wq19901103wq/digital-human/blob/main/docs/OPERATIONS.md#连接一个实例)。实例需要已有生产生成器。RPA 随库固定的子模块提供共用工具，不含你的实例。
3. 运行 `cp -n config/digital_human.json.example config/digital_human.json`，把 `YOUR_INSTANCE` 换成实例名，核对源码、实例目录和 DH 环境文件的路径。相对路径从 RPA 根目录计算。详见[配置字段](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#本机配置)。

### 生成一条草稿

在微信里打开目标聊天，再运行以下命令。脚本使用工作区配置，读取当前截图并输出 JSON。此步骤跳过发送初审和复审，不会发送消息。

```sh
.venv/bin/python scripts/digital_human_draft.py --screenshot
```

也可以用[手写文本或结构化输入](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#草稿与自动回复)试用。截图识别、生成和审核都可能产生费用。

### 启动自动回复

**直接运行 `.venv/bin/python run_bot.py` 可能给联系人发送消息。** 先核对[当前版本、静默名单和免回复聊天](docs/03-guides/AUTO_BOT_GUIDE.md#启动前核对发送范围)。默认关闭群聊回复，私聊不受群聊开关限制。

想观察轮询又不允许发送时，可在前台运行下面的命令，按 `Ctrl+C` 停止。

```sh
WECHAT_SILENT_MODE=1 SILENT_WHITELIST="" .venv/bin/python run_bot.py
```

静默模式仍会识别画面，并将跳过的消息标为已处理，之后不会补发。静默白名单非空时，名单内仍可能发送。只想预览回复请用上面的草稿命令。

<a id="一条消息如何变成回复"></a>
## 系统架构

每轮 [Tick](src/bot/wechat_bot.py) 从观察微信窗口开始。[wechat-reader](https://github.com/wq19901103wq/wechat-reader) 读取画面，RPA 合并消息、核对上次的发送结果，再决定哪些新消息需要交给 DH 起草和审核。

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

图中展示放行条件。开启并行审核和提前审核时，初审和复审可与信息核对同时开始。改稿后需要重新审核。主动空回复和明确拦截记为已处理，请求失败则保留待回复状态。详见 [DH 审核流程](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#review-stages)。

<a id="截图识别"></a>
### 感知层：把像素变成结构化数据

[BotPerceptionPipeline](src/perception/bot_pipeline.py) 使用共用读取库判断画面变化。需要云端识别时，同一张截图交给本地布局解析和 `qwen3.7-flash` 并行处理。云端失败时本轮停止操作，下一轮再试。截图消息采用首次观察时间，微信原始发送时间可能更早。

```mermaid
flowchart TD
    C[窗口截图] --> H[比较整图哈希和消息区、列表区的像素差异]
    H --> Q{首次读取、明显变化或到期复查？}
    Q -->|否| L[复用会话和列表，不重复上报消息]
    Q -->|是| V[本地 OCR 与布局解析]
    Q -->|是| W[云端识别消息和会话]
    V --> B[按会话名合并同一帧的结果]
    W -->|成功| B
    W -->|失败| F[保留上次成功的比较基线，下一轮重试]
    B --> O[PerceptionResult · 消息、未读与坐标]
```

Bot 与独立采集器各有缓存，未打开聊天时的本地等待仅适用于独立采集器。刷新条件和成本排查见[截图识别用量](docs/wechat-reader.md#静止画面与云端识别用量)。

聊天列表里，云端返回的顺序可能与屏幕不同。Bot 用本地布局确定点击坐标，先匹配完整会话名，再匹配带省略号的名称。只有两边都能唯一对应时才合并。云端漏报未读数时保留当前画面的本地角标，识别红点时检查整块红色区域的大小，避免把红色头像当成未读。

<a id="回复与审核"></a>
### 推理层：回复决策、生成与审核

群聊和私聊共用 [DH 桥接](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#rpa-与-dh-的调用边界)。RPA 保留原始记录，排除系统通知后把待回复消息和上下文交给 DH。[DH Review](https://github.com/wq19901103wq/digital-human/tree/main/src/review) 负责信息核对和发送双审。要确认实际加载的提示词，见[调用来源](docs/03-guides/PROMPT_SPEC.md)。离线 Judge 负责评分，不参与微信发送决策。

<a id="记忆与历史消息"></a>
<a id="dh-memory"></a>
### 记忆层：DH 怎么知道在和谁聊、以前聊过什么

举个合成例子。朋友问「上次咱俩吃面那家叫啥来着？」如果当时的聊天里写着「到青禾面馆了」，DH 就有依据回「青禾面馆啊」。店名来自这两个人的历史记录，句尾的「啊」可以借鉴本人过去回答类似问题时的口吻。

| 生成时要解决的问题 | 材料如何到达 DH |
| --- | --- |
| 眼下在说什么？ | [RPA 桥接](src/reply/digital_human.py)从当前会话最近 200 条记录中筛选消息，过滤系统通知。首条待回复消息之前的上文最多回看 24 小时。 |
| 对方是谁？一起经历过什么？ | DH 的 [Wiki](https://github.com/wq19901103wq/digital-human/tree/main/src/share/wiki) 整理有来源的称呼、关系和事件，[Memory](https://github.com/wq19901103wq/digital-human/tree/main/src/share/memory) 按账号、来源和时间只读查询。开启 [`online_lookup`](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#本机配置) 后，还可以按需查本机近期聊天原文。 |
| 本人通常怎么接这句话？ | DH 的 [Few-shot](https://github.com/wq19901103wq/digital-human#一道题如何选出历史示例) 从当前时间点之前的合格历史中选择相似对话，供生成器参考措辞。示例里别人的经历不能当作这次对话的事实。 |

RPA 另存[会话处理状态](src/session/global_store.py)，跟踪哪些消息待回复、哪些发送待确认。[微信读取库](docs/wechat-reader.md)负责原始消息存储和去重。[导出历史到 DH](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#导出微信历史到-dh)时显式映射聊天 ID，避免同名会话混在一起。配置发送账本后，可从本人示例中排除能可靠匹配的机器人回复。

### 行动层：把文本变成界面操作

窗口可能被遮挡，输入焦点可能漂移，剪贴板也可能被其他应用改写。[UIInteractor](src/action/ui_interactor.py) 封装点击和聚焦，[SystemAutomation](src/action/system_automation.py) 封装 macOS 系统调用。上层把“发给谁”“输入了什么”“是否真的发出”分开核对。

- **会话切换**由感知层定位列表项，转换坐标后点击。生成和审核期间，Bot 持有界面锁，暂停切聊。
- **文本发送**用 `pbcopy` 写入剪贴板，通过 AppleScript 粘贴，回读输入框内容。提交前还要核对微信在前台且聊天标题匹配。
- **文件发送**有独立接口，DH 自动回复只提交文本。
- **登录恢复**能识别并点击登录按钮，遇到扫码或手机确认时等待用户操作。

```mermaid
graph LR
    Draft["审核通过"] --> Chat["核对会话"]
    Chat --> Paste["粘贴并回读输入框"]
    Paste --> Focus["确认微信仍在前台"]
    Focus --> Submit["提交文本"]
    Submit --> Pending["待确认"]
    Pending -->|后续轮询匹配本人新气泡| Sent["记为已发出"]
```

[MessageSender](src/action/message_sender.py) 完成键盘操作后，仍可能因为网络或界面变化看不到新气泡。排查时可从[发送确认记录](docs/04-troubleshooting/TROUBLESHOOTING.md#no-send)区分卡在提交前还是提交后。

## 工程基础设施

- **Benchmark Dashboard**：汇总各 benchmark 的历史趋势与当前状态。
- **管理后台**：FastAPI 开发者后台（`scripts/admin.py`），提供 Dashboard、Tick 查看、人工标注、截图 OCR、Benchmark 报告和实验管理。
- **全链路 Profile**：统一性能打点覆盖截图、OCR、布局、生成、记忆和发送。

<a id="数字人开发与评测"></a>
## 离线评测

RPA 提供[离线回放记录](docs/INDEX.md#iteration-history)。生成与评分实验在 DH 中进行，比较 [Gen](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-GEN.md) 时固定 Judge，比较 [Judge](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-JUDGE.md) 时固定生成器和同一批回复。

从[现行实验 SOP](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop)了解流程和数据口径，从[评测结果与日志](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#results)查看已保存结果。早期 Benchmark 成绩见[历史归档](docs/archive/README.md#historical-benchmarks)。

## 切换微信 Bot 版本

日常跟随 DH 生产版本时，可在 Bot 暂停期间执行 `./切换微信版本.command select-base`。该命令只设置下次启动使用工作区和生产指针，保留固定存档。菜单第 0 项会直接启动日常版。

`./切换微信版本.command status` 只查看状态。双击[切换微信版本.command](切换微信版本.command)选择存档或执行 `previous` 回退都会启动 Bot，即使原来处于暂停状态。已选存档保留保存时的代码、生成器、提示词和运行选项。修改工作区后需要另外保存并选用新版本。详见[保存、切换和回退](docs/03-guides/AUTO_BOT_GUIDE.md#保存和回退版本)。

<a id="bot-service"></a>
<a id="admin-service"></a>
## 运维与开发

- [常驻运行与停止](docs/03-guides/AUTO_BOT_GUIDE.md#管理常驻进程) · [本机管理后台](docs/03-guides/AUTO_BOT_GUIDE.md#管理后台) · [运行日志](docs/04-troubleshooting/INDEX.md#logs)
- [导出微信历史到 DH](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#导出微信历史到-dh) · [离线回放](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop) · [找回旧版 C0 和 Skill](docs/archive/README.md#rpa-c0)
- [开发与测试](CONTRIBUTING.md#development-setup) · [模块索引](docs/02-architecture/MODULE_INDEX.md) · [贡献指南](CONTRIBUTING.md)

## 数据与使用风险

聊天、截图、调用记录、密钥和版本存档应留在本机私有目录。使用云端服务时，服务商可能收到截图、提示词及相关对话。请核对数据政策与调用费用，分享问题时仅使用合成材料。

项目采用 [MIT 许可证](LICENSE)，仅供个人学习和研究。自动操作微信可能违反微信用户协议，使用者需自行评估并承担风险。

## Star History

[![Star History](docs/assets/star-history.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/stargazers)
