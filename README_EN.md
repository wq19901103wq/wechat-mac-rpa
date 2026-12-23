# WeChat Mac RPA

[![CI](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/ci.yml/badge.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/ci.yml)
[![CodeQL](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/codeql.yml/badge.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/codeql.yml)
[![MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[中文](README.md) · **English** · [Guides](docs/INDEX.md) · [Troubleshooting](docs/04-troubleshooting/INDEX.md#symptoms)

Read WeChat conversations on macOS, preview a draft, or let the bot reply to selected chats. The bot checks the chat title before sending and looks for a new outgoing message bubble afterward to confirm the send in the WeChat window.

**Want replies that sound like you?** [Digital Human (DH)](https://github.com/wq19901103wq/digital-human) can select examples from your own conversations and use them to draft replies. Its [offline demo](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#dh-demo) uses synthetic chats and simulated model responses. You can try it without a WeChat account, private data or API keys.

## Choose a mode

| Goal | Start here | Effect on WeChat |
| --- | --- | --- |
| Collect messages | [Standalone reader](docs/wechat-reader.md#独立采集) | A single capture reads the open chat. Continuous capture may switch chats and mark messages as read. |
| Preview a reply | [Draft command](#preview-a-draft) | Reads the open window and prints a draft without sending. |
| Reply automatically | [Check the sending rules](#automatic-replies) | Polls WeChat and can send text to eligible chats. |
| Improve the model | [Example selection](https://github.com/wq19901103wq/digital-human/tree/main/src/generator/fewshot) · [Review prompts](https://github.com/wq19901103wq/digital-human/tree/main/prompts/review) · [Experiments](https://github.com/wq19901103wq/digital-human/tree/main/scripts/experiments) | Run offline comparisons in DH without operating WeChat. |

## Quick start

Install Git and Python on macOS 12 or later. The commands below use Python 3.10 to match CI. Start in an empty directory.

```sh
git clone --recurse-submodules https://github.com/wq19901103wq/wechat-mac-rpa.git
cd wechat-mac-rpa
python3.10 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_bot.py --versions status
```

The last command only shows status. On a new installation, `Bot PID 未运行 · 已选版本 工作区` means the bot is stopped and will use the working tree on its next launch. If you cloned without submodules, run `git submodule update --init --recursive` in the new checkout.

### Permissions

Sign in to WeChat for Mac and keep the desktop session active. In System Settings → Privacy & Security, grant Screen Recording to **the app running the command**. Switching chats and sending messages also require Accessibility and the relevant Automation permissions. The [default click handler](src/action/system_automation.py) expects `/opt/homebrew/bin/cliclick`. On Apple Silicon, install it with `brew install cliclick`.

### Configure the reader and DH

1. Run `cp -n .env.example .env` from the RPA root. Set `DASHSCOPE_API_KEY` for screenshot recognition using the [example](.env.example). For collection alone, continue to the [reader commands](docs/wechat-reader.md#独立采集).
2. For drafts and automatic replies, follow the [DH quick start](https://github.com/wq19901103wq/digital-human#快速开始). Install DH in its own environment, configure a model and prepare an instance with a production generator. The example uses a sibling checkout at `../digital-human`. The pinned submodule supplies shared tools. Your instance data stays separate.
3. Run `cp -n config/digital_human.json.example config/digital_human.json`. Replace `YOUR_INSTANCE` and check the repository, instance root and DH environment file paths. Relative paths start at the RPA root. See the [configuration guide](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#本机配置).

### Preview a draft

Open a conversation in WeChat and run the following command. It uses the working tree configuration and prints JSON. It skips both pre-send reviews and never sends a message.

```sh
.venv/bin/python scripts/digital_human_draft.py --screenshot
```

You can also use [typed text or structured inputs](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#草稿与自动回复). Recognition, generation and reviews may incur API charges.

### Automatic replies

**Running `.venv/bin/python run_bot.py` can send messages to real contacts.** Check the [selected version, silent mode and exclusions](docs/03-guides/AUTO_BOT_GUIDE.md#启动前核对发送范围) first. Group replies are off by default. That setting does not restrict direct messages.

To observe polling with sending disabled, start a foreground session with an empty silent-mode allowlist. Press `Ctrl+C` to stop it.

```sh
WECHAT_SILENT_MODE=1 SILENT_WHITELIST="" .venv/bin/python run_bot.py
```

Silent mode still reads the screen and marks skipped messages as handled. The bot will not reply to them later. Entries on a nonempty allowlist can still receive replies. Use the draft command above to preview text.

## How a reply reaches WeChat

1. [wechat-reader](https://github.com/wq19901103wq/wechat-reader) detects visual changes, recognizes messages and deduplicates stored history. The default cloud OCR model is `qwen3.7-flash`. See [refresh rules and costs](docs/wechat-reader.md#静止画面与云端识别用量).
2. [RPA](src/bot/wechat_bot.py) selects eligible messages and removes system notices from the context. It holds the UI lock during generation and review.
3. [DH](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#review-stages) drafts the reply and checks supporting information when online lookup is enabled. Both send reviews must pass. Judge scoring is for offline evaluation.
4. RPA checks the chat title before submitting approved replies. A matching new outgoing bubble on a later poll confirms the send. See [pending or missing replies](docs/04-troubleshooting/TROUBLESHOOTING.md#no-send).

## Operations

- **Versions.** `./切换微信版本.command status` only reads state. Selecting a version or running `previous` starts the bot, even when paused. A saved bundle retains its code, generator, prompts and runtime options. See [saving and rolling back](docs/03-guides/AUTO_BOT_GUIDE.md#保存和回退版本).
- [Background services](docs/03-guides/AUTO_BOT_GUIDE.md#管理常驻进程) · [Local admin](docs/03-guides/AUTO_BOT_GUIDE.md#管理后台) · [Logs](docs/04-troubleshooting/INDEX.md#logs)
- [Export chat history](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#导出微信历史到-dh) · [Offline replay](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop) · [Retrieve the old generator and skills](docs/archive/README.md#rpa-c0)
- [Development and tests](CONTRIBUTING.md#development-setup) · [Module index](docs/02-architecture/MODULE_INDEX.md) · [Contributing](CONTRIBUTING.md)

## Privacy and usage

Keep conversations, screenshots, traces, credentials and saved bundles in private local storage. Configured providers may receive screenshots, prompts and conversation context. Check their data policies and pricing. Use synthetic examples in public reports.

Released under the [MIT License](LICENSE) for personal learning and research. WeChat automation may violate WeChat's terms. Assess the risks before use.

## Star History

[![Star History](docs/assets/star-history.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/stargazers)
