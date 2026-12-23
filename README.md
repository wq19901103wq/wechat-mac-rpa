# WeChat Mac RPA

[![CI](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/ci.yml/badge.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/ci.yml)
[![CodeQL](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/codeql.yml/badge.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/codeql.yml)
[![MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**中文** · [English](README_EN.md) · [使用文档](docs/INDEX.md) · [故障排查](docs/04-troubleshooting/INDEX.md#symptoms)

在 Mac 上通过微信窗口读取消息、生成草稿，并按你设置的范围自动回复。RPA 发送前核对聊天名称，发送后通过新出现的本人消息气泡确认结果。

**想让回复更像你？** [Digital Human（DH）](https://github.com/wq19901103wq/digital-human) 可以从你提供的历史对话里选出相似场景，参考当时的接话方式起草回复。先用[合成对话演示](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#dh-demo)看完整流程，无需登录微信、提供私人记录或填写 API 密钥。演示使用模拟模型响应。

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
2. 需要草稿或自动回复时，按 [DH 快速开始](https://github.com/wq19901103wq/digital-human#快速开始)单独安装 DH 依赖，配置模型并准备带生产生成器的实例。示例使用相邻的 `../digital-human`。RPA 随库固定的子模块提供共用工具，不含你的实例。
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

## 一条消息如何变成回复

| 阶段 | 负责的组件 | 核对位置 |
| --- | --- | --- |
| 读取 | [wechat-reader](https://github.com/wq19901103wq/wechat-reader) 检测画面变化、识别消息并去重入库。Bot 默认用 `qwen3.7-flash` 做云端识别 | [画面刷新与费用](docs/wechat-reader.md#静止画面与云端识别用量) |
| 选择 | RPA 过滤本人消息、系统通知和免回复聊天，确定需要回复的上下文 | [主循环](src/bot/wechat_bot.py) · [回复状态](src/session/global_store.py) |
| 生成与审核 | DH 生成草稿，启用在线检索时核对信息。自动发送要求初审与复审都通过，离线 Judge 只负责评测 | [审核阶段](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#review-stages) · [调用记录](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录) |
| 发送 | RPA 在生成和审核期间暂停切聊，提交前核对标题。后续轮询发现匹配的本人新气泡，才记为已发出 | [草稿未发出或待确认](docs/04-troubleshooting/TROUBLESHOOTING.md#no-send) |

## 切换微信 Bot 版本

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
