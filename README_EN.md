# WeChat Mac RPA

![CI](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/ci.yml/badge.svg)
![Quality](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/quality.yml/badge.svg)
![CodeQL](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/codeql.yml/badge.svg)
![License](https://img.shields.io/badge/License-MIT-blue.svg)
![GitHub stars](https://img.shields.io/github/stars/wq19901103wq/wechat-mac-rpa?style=social)
![GitHub forks](https://img.shields.io/github/forks/wq19901103wq/wechat-mac-rpa?style=social)
![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)
![macOS](https://img.shields.io/badge/macOS-12+-000000?logo=apple)

[中文文档](README.md) | **English**

WeChat Mac RPA reads the WeChat interface through screenshots and OCR. It selects messages, checks the active conversation and confirms outgoing messages through macOS automation.

## Build a digital human

**[Digital Human (DH)](https://github.com/wq19901103wq/digital-human)** drafts and reviews replies for this bot. It finds examples of how you responded in similar situations and uses them to draft a reply for the current conversation. You can also compare versions on the same set of chats to see which one sounds more like you.

**[Run the offline demo](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#dh-demo)** · [Connect your own model](https://github.com/wq19901103wq/digital-human#快速开始) · [Explore example selection](https://github.com/wq19901103wq/digital-human/tree/main/src/generator/fewshot) · [Read the review prompts](https://github.com/wq19901103wq/digital-human/tree/main/prompts/review)

The [demo script](https://github.com/wq19901103wq/digital-human/blob/main/scripts/offline_demo.py) runs training and evaluation on synthetic group chats and direct messages with simulated model responses. No WeChat account, personal chat history or API key is required.

Use the [documentation index](docs/INDEX.md) to find guides, source files, and logs by task or symptom.

---

## How a reply reaches WeChat

### 1. Screen reading

The [shared WeChat reader](docs/wechat-reader.md) checks for visual changes. When recognition is needed, the bot runs local layout detection and cloud OCR on the same screenshot. The current default OCR model is `qwen3.7-flash`. A quiet screen can still trigger periodic refreshes. The standalone collector has a separate idle mode when no chat is open.

### 2. Drafting and review

RPA selects eligible messages and excludes system notices from the conversation sent to Digital Human. DH generates a draft and checks its evidence when online lookup is enabled. A nonempty draft must pass both send reviews. The [review guide](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#review-stages) explains how these checks differ from offline Judge scoring.

### 3. Delivery

RPA checks the active chat title and submits each approved message. A later screenshot must show a matching new outgoing bubble before the bot records a confirmed send. See the [troubleshooting guide](docs/04-troubleshooting/TROUBLESHOOTING.md#no-send) for pending or failed sends.

### 4. Local Chat History

The [shared WeChat reader](docs/wechat-reader.md) provides raw message access and storage. The RPA session store tracks reply state. See the [memory search guide](docs/03-guides/MEMORY_SEARCH_SPEC.md) for local retrieval.

Persistent chat history and memory indexes are stored locally. Configured inference providers receive the input required for their calls.

### 5. Offline Judge and Generator Iteration

See the [DH generator workflow](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-GEN.md) and [Judge workflow](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-JUDGE.md) to compare versions. The [RPA replay guide](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop) covers WeChat integration and local experiment records.

The archive contains [early benchmark scores](docs/archive/README.md#historical-benchmarks) and [instructions for retrieving the old RPA generator, skills and tools](docs/archive/README.md#rpa-c0).

---

## Quick Start

Use macOS 12 or later, Python 3.10 or later, and WeChat for Mac. Grant Screen Recording and Accessibility permissions to the application that runs the bot.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_bot.py --versions status
```

Create `.env` and `config/digital_human.json` from their example files. Configure the [DH checkout and instance](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#本机配置), including `src/review/` and `prompts/review/`. Keep secrets, chat history and local bundles out of Git.

| Command | Effect |
| --- | --- |
| `.venv/bin/python run_bot.py --versions status` | Shows the selected version and whether the bot is running. |
| `.venv/bin/python scripts/digital_human_draft.py --screenshot` | Generates a draft using the workspace configuration. It skips the two send reviews and never sends. OCR and generation can incur charges. |
| `.venv/bin/python run_bot.py` | Starts polling and can send messages automatically. In silent mode, chats on `SILENT_WHITELIST` can still receive replies. |

A [saved bundle](README.md#切换微信-bot-版本) includes its own reader, DH code, prompts, generator and runtime options. Restarting keeps the selected bundle. Selecting another version starts the bot. See the [operating guide](docs/03-guides/AUTO_BOT_GUIDE.md) before switching.


For code orientation, see the [AI quickstart](docs/01-quickstart/AI_QUICKSTART.md).

---

## Required Permissions

| Permission | Purpose | Location |
|-----------|---------|----------|
| Screen Recording | `screencapture` to capture WeChat window | System Settings → Privacy & Security → Screen Recording |
| Accessibility | AppleScript to control WeChat window (click, type, activate) | System Settings → Privacy & Security → Accessibility |
| Automation | System Events inter-process communication | Granted on first run via popup |

> Grant permissions to the application that **actually launches the Bot**. Use a regular terminal or LaunchAgent for production. If capture or UI interaction fails, see [troubleshooting by symptom](docs/04-troubleshooting/INDEX.md#symptoms).

---

## Privacy and costs

Chat history and reply traces can contain private messages. The configured providers may receive screenshots, prompts and conversation context. Check their usage reports for costs. The number of new messages alone cannot tell you how many recognition, generation or review calls ran.

---

## Project Structure

```
wechat-mac-rpa/
├── src/
│   ├── bot/               # Main loop orchestration
│   ├── perception/        # BotPerceptionPipeline and shared reader integration
│   ├── memory/            # Local memory retrieval
│   ├── reply/             # Reply policy, DH review bridge and send confirmation
│   ├── tools/             # Tool registry + built-in tools
│   ├── action/            # UI interaction / message sending
│   └── tests/             # Unit and integration tests
├── docs/                  # Full documentation
├── prompts/               # RPA lookup and information preparation templates
└── run_bot.py             # Production entry point
```

---

## License

[MIT License](LICENSE)

---

## Disclaimer

This project is for personal learning and research purposes only. Using automation tools to operate WeChat may violate WeChat's Terms of Service. Please assess the risks yourself. The author is not responsible for any consequences of use.

---

## Star History

[![Star History](docs/assets/star-history.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/stargazers)

---

If this project inspires you, please consider giving it a ⭐ — it's the best encouragement for open source.
