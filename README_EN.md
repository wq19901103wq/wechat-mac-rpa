# WeChat Mac RPA

[![CI](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/ci.yml/badge.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/ci.yml)
[![CodeQL](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/codeql.yml/badge.svg)](https://github.com/wq19901103wq/wechat-mac-rpa/actions/workflows/codeql.yml)
[![MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[中文](README.md) · **English** · [Quick start](#quick-start) · [Architecture](#system-architecture) · [Guides](docs/INDEX.md) · [Troubleshooting](docs/04-troubleshooting/INDEX.md#symptoms)

Read WeChat conversations on macOS, preview a draft, or let the bot reply to selected chats. The bot checks the chat title before sending and looks for a new outgoing message bubble afterward to confirm the send in the WeChat window.

**How does the bot remember a friend and sound like you?** [Digital Human (DH)](https://github.com/wq19901103wq/digital-human) can look up names, relationships and past events, then use your replies in similar situations as examples. Read the [memory example](#dh-memory) or try the [offline demo](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#dh-demo) with synthetic chats and simulated responses. No WeChat account, private data or API keys are needed.

## Four-layer architecture

**RPA handles perception and action. DH manages the digital human’s memory.** They share the reasoning step. RPA selects messages that need a response. DH uses the conversation, memory and historical examples to draft and review a reply. RPA checks the destination, submits the text and confirms the result.

```mermaid
flowchart LR
    P["Perception · RPA<br/>Screenshot, OCR and layout"] -->|Messages and chat| R["Reasoning<br/>RPA selects, DH drafts and reviews"]
    M["Memory · DH<br/>Profiles, Wiki and chat history"] -->|Background as needed| R
    R -->|Approved draft| A["Action · RPA<br/>Check chat, paste and submit"]
    A -->|Observe the result on a later poll| P
```

Suppose the bot presses Return but WeChat takes a few seconds to show the outgoing bubble. The reply stays pending until a later poll finds a matching outgoing message. The screenshot, draft, reviews and submission log for that poll help trace where a reply stalled.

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
2. For drafts and automatic replies, [install DH dependencies](https://github.com/wq19901103wq/digital-human/blob/main/docs/OPERATIONS.md#先验证框架) in a sibling checkout at `../digital-human`, then [configure a model and connect an instance](https://github.com/wq19901103wq/digital-human/blob/main/docs/OPERATIONS.md#连接一个实例) with a production generator. The pinned submodule supplies shared tools. Your instance data stays separate.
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

## System architecture

Each [tick](src/bot/wechat_bot.py) starts with [wechat-reader](https://github.com/wq19901103wq/wechat-reader) reading the window. RPA merges messages and checks for the result of earlier sends before choosing which messages to pass to DH for drafting and review.

### How a reply reaches WeChat

```mermaid
flowchart TD
    A[WeChat window] --> B[Screenshot recognition and message deduplication]
    B --> C{Eligible message?}
    C -->|No| Z[Continue polling]
    C -->|Yes| D[DH drafts a reply]
    D -->|Empty| Z
    D -->|Nonempty| E{Fact check needed?}
    E -->|No| F{Both DH send reviews pass?}
    E -->|Yes| J{Fact check passes?}
    J -->|Pass| F
    J -->|First rejection| K[Revise once and check again]
    K --> J
    J -->|Rejected again| Z
    F -->|No| Z
    F -->|Yes| G{RPA confirms active chat?}
    G -->|No| Z
    G -->|Yes| H[Submit each text]
    H --> I[Confirm outgoing bubble on a later poll]
```

The diagram shows the release conditions. With parallel and early review enabled, both send reviews can start alongside fact checking. Any revision must be reviewed again. An intentional empty reply or an explicit rejection closes the pending item. A failed request leaves it pending. See the [DH review stages](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#review-stages).

### Screenshot recognition

[BotPerceptionPipeline](src/perception/bot_pipeline.py) uses the shared reader to detect screen changes. When cloud recognition is needed, local layout parsing and `qwen3.7-flash` process the same screenshot in parallel. A cloud failure stops actions for that poll. The next poll retries. Screenshot messages use the first observation time, which may be later than the original WeChat send time.

```mermaid
flowchart TD
    C[Screenshot] --> H[Compare image hashes and pixel changes in messages and the chat list]
    H --> Q{First read, significant change or refresh due?}
    Q -->|No| L[Reuse chat and list without reporting messages again]
    Q -->|Yes| V[Local OCR and layout]
    Q -->|Yes| W[Cloud recognition of chats and messages]
    V --> B[Match results by chat name within the same frame]
    W -->|Success| B
    W -->|Failure| F[Keep the last successful frame and retry next poll]
    B --> O[PerceptionResult · Messages, unread badges and coordinates]
```

The bot and standalone collector keep separate caches. The local wait for an unopened chat applies only to the collector. See [refresh rules and recognition costs](docs/wechat-reader.md#静止画面与云端识别用量).

Cloud results can list chats in a different order from the screen. The bot takes click coordinates from the local layout, matches full names before names truncated with an ellipsis, and combines rows only when each side has a unique match. If cloud recognition misses an unread count, the bot keeps the badge from the current frame. It checks the full size of a red region to distinguish a small dot from a red avatar.

### Drafting and review

Group and direct messages use the shared [DH bridge](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#rpa-与-dh-的调用边界). RPA retains raw records and sends eligible messages and context to DH after removing system notices. [DH Review](https://github.com/wq19901103wq/digital-human/tree/main/src/review) handles fact checking and the two send reviews. See [prompt call sources](docs/03-guides/PROMPT_SPEC.md) to identify the prompts actually loaded. The offline Judge scores candidates and does not decide whether WeChat sends them.

<a id="memory-and-chat-history"></a>
<a id="dh-memory"></a>
### How DH remembers people and past conversations

Imagine a friend asks, “What was that noodle place we went to last time?” An earlier message saying “Just got to Qinghe Noodles” gives DH a source for the name. Your past replies to similar questions can guide the phrasing of “Oh, Qinghe Noodles!”

| Question | What DH uses |
| --- | --- |
| What are we talking about? | The [RPA bridge](src/reply/digital_human.py) filters system notices from the latest 200 records in this chat. Context before the first pending message goes back at most 24 hours. |
| Who is this person? What have we done together? | DH [Wiki](https://github.com/wq19901103wq/digital-human/tree/main/src/share/wiki) organizes names, relationships and events with their sources. [Memory](https://github.com/wq19901103wq/digital-human/tree/main/src/share/memory) filters read-only queries by account, source and time. With [`online_lookup`](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#本机配置) enabled, the bot can also search recent local messages. |
| How would I usually respond? | DH [few-shot selection](https://github.com/wq19901103wq/digital-human#一道题如何选出历史示例) retrieves eligible conversations from before the current turn. These examples guide wording. A detail from someone else’s conversation cannot establish what happened here. |

RPA separately tracks [pending replies](src/session/global_store.py) and sends awaiting confirmation. The [WeChat reader](docs/wechat-reader.md) stores and deduplicates raw messages. When [exporting history to DH](docs/03-guides/DIGITAL_HUMAN_DRAFT.md#导出微信历史到-dh), map chat IDs explicitly to keep conversations with identical display names separate. A configured send ledger can exclude reliably matched bot replies from personal examples.

### Action layer: turning text into UI operations

Windows can be obscured, focus can move and another app can overwrite the clipboard. [UIInteractor](src/action/ui_interactor.py) handles clicks and focus. [SystemAutomation](src/action/system_automation.py) wraps macOS calls. The bot checks the destination, the input text and the result separately.

- **Chat switching** uses the coordinates of the detected chat list item. The bot holds the UI lock during drafting and review to keep the active chat in place.
- **Text delivery** uses `pbcopy` and AppleScript to paste text, then reads it back from the input box. Before submitting, the bot checks the chat title and verifies that WeChat is still in front.
- **File delivery** has a separate interface. DH auto-replies send text only.
- **Login recovery** can click the login button and waits for the user if a QR scan or phone confirmation is required.

```mermaid
graph LR
    Draft["Approved draft"] --> Chat["Check chat"]
    Chat --> Paste["Paste and read back"]
    Paste --> Focus["Check foreground app"]
    Focus --> Submit["Submit text"]
    Submit --> Pending["Pending confirmation"]
    Pending -->|New outgoing bubble matches| Sent["Record as sent"]
```

A network delay or a change in the window can keep the new bubble from appearing after [MessageSender](src/action/message_sender.py) submits the text. Use the [confirmation log](docs/04-troubleshooting/TROUBLESHOOTING.md#no-send) to tell whether submission took place.

## Engineering infrastructure

- **Benchmark dashboard:** summarizes benchmark history and current status.
- **Admin site:** the FastAPI developer interface in `scripts/admin.py` provides the dashboard, tick inspection, human annotation, screenshot OCR, benchmark reports and experiment management.
- **End-to-end profiling:** shared performance instrumentation covers screenshots, OCR, layout, generation, memory and sending.

<a id="dh-development-and-evaluation"></a>
## Offline evaluation

RPA provides [replay records](docs/INDEX.md#iteration-history). Run generation and scoring experiments in DH. Hold Judge fixed when comparing [generators](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-GEN.md). Reuse the same generator and saved replies when comparing [judges](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-JUDGE.md).

See the [current experiment SOP](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop) for process and data definitions, and [results and logs](docs/03-guides/RPA_OFFLINE_EXPERIMENTS.md#results) for saved runs. Early benchmark results are in the [archive](docs/archive/README.md#historical-benchmarks).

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
