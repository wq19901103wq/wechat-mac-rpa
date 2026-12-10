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

WeChat Mac RPA reads the WeChat interface through screenshots and OCR, generates group and direct-message replies through Digital Human, and interacts with the interface through macOS automation.

Use the [documentation index](docs/INDEX.md) to find guides, source files, and logs by task or symptom.

---

## Why This Project?

If you've worked on WeChat automation, you know the pain:

- **Protocol reverse engineering** (itchat, iPad protocol, PC Hook): High ban risk. WeChat updates break everything. Maintenance nightmare.
- **Commercial RPA tools** (UiPath, 影刀/WinAutomation, etc.): Cost $800-$30,000+/year. Most don't support macOS at all. Even the ones that do have incomplete Mac support.
- **This project**: Uses multimodal AI to visually perceive the WeChat interface. No protocol, no ban risk. macOS native. API costs literally pennies per day.

---

## Key Features

### 1. Visual RPA — AI Sees the Screen

The bot takes screenshots of the WeChat window and uses a multimodal LLM (qwen3.6-flash) to extract message content, sender info, and unread counts. A pixel-diff pre-check skips unchanged screenshots entirely — zero API calls when nothing changes.

### 2. Digital Twin — Replicates Your Personality

Import your WeChat chat history to build a personal memory system. The bot learns your communication style — your favorite particles (哈, 吧, 啊), your short-burst messaging pattern, your relationships with different contacts. It doesn't reply like a chatbot; it replies like **you**.

In a real-world Turing test, the bot ran in a WeChat group chat for half a day before anyone noticed it wasn't the real person.

### 3. Reply Generation

The Bot applies its reply policy, passes eligible messages to the Digital Human runtime, and handles delivery. See the [runtime integration guide](docs/03-guides/DIGITAL_HUMAN_DRAFT.md) for context, tools, and trace records.

### 4. Local Chat History

The [shared WeChat reader](docs/wechat-reader.md) provides raw message access and storage. The RPA session store tracks reply state. See the [memory search guide](docs/03-guides/MEMORY_SEARCH_SPEC.md) for local retrieval.

Persistent chat history and memory indexes are stored locally. Configured inference providers receive the input required for their calls.

### 5. Offline Judge and Generator Iteration

Use the [current SOP](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop) for offline experiments and adoption decisions. The [iteration history](docs/INDEX.md#iteration-history) links to saved evaluation packages and results.

See the [archive](docs/archive/README.md#historical-benchmarks) for the early benchmark scores.

---

## Quick Start

- **Environment**: macOS 12+, Python 3.10+, WeChat Mac
- **Install**: `pip install -r requirements.txt`
- **Config**: Copy `.env.example` to `.env` for API keys. Configure the repository and instance using [digital-human setup](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#本机配置).
- **Privacy**: `.env` and `data/` are excluded from Git by default; never commit API keys, chat history, or a real persona
- **Permissions**: Enable Screen Recording and Accessibility for your terminal (System Settings → Privacy & Security)
- **Run**: `python3 run_bot.py`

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

## Comparison

| | Protocol Reverse | Commercial RPA | This Project |
|---|---|---|---|
| **Ban Risk** | High | Low | Low |
| **macOS Support** | N/A | Most don't support Mac | Native |
| **Cost** | Low (but ban cost) | $800-$30,000+/year | API cost, pennies/day |
| **WeChat Updates** | Breaks everything | Medium (re-record flows) | Low (AI re-reads screen) |
| **Memory** | None | None | Local history and configured memory retrieval |
| **Reply Style** | Depends on your code | RPA doesn't handle replies | Digital twin, mimics your tone |

---

## Project Structure

```
wechat-mac-rpa/
├── src/
│   ├── bot/               # Main loop orchestration
│   ├── perception/        # SmartPipeline / VisionPipeline
│   ├── memory/            # Local memory retrieval
│   ├── reply/             # Reply policy and Digital Human bridge
│   ├── tools/             # Tool registry + built-in tools
│   ├── action/            # UI interaction / message sending
│   └── tests/             # 9 benchmark suites + unit tests
├── docs/                  # Full documentation
├── prompts/               # System prompt templates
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
