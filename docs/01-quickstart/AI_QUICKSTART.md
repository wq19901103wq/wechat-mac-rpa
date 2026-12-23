# AI Quickstart: 微信 Mac RPA

> 在原工作区先读本机 `AGENTS.md`。按问题查[项目文档索引](../INDEX.md)，安装、权限和首次启动见[快速开始](../../README.md#快速开始)。

---

## 30 秒看懂项目

1. **读取**　微信读取库识别截图并保存原始消息。RPA 的 `GlobalStore` 跟踪未回复消息。
2. **选择**　Bot 根据群聊开关、静默名单和免回复列表选择目标。本人消息、系统通知不作为回复目标。
3. **生成和审核**　DH 生成草稿。启用在线检索时对非空草稿核对信息，Bot 要求初审和复审都通过。
4. **发送和确认**　RPA 核对当前聊天，逐条提交文本，后续轮询通过本人新气泡确认发送。

先用 `.venv/bin/python run_bot.py --versions status` 查进程和版本。只想查看草稿时，使用[草稿入口](../03-guides/DIGITAL_HUMAN_DRAFT.md#草稿与自动回复)。启动 Bot 或切换版本可能实际发送消息。


**Bot 入口**：[run_bot.py](../../run_bot.py) · [主循环](../../src/bot/wechat_bot.py) · [生成桥接](../03-guides/DIGITAL_HUMAN_DRAFT.md)

**架构文档**: [`../02-architecture/ARCHITECTURE.md`](../02-architecture/ARCHITECTURE.md)

---

## 5 分钟上手

### 1. 按任务加载文档

- 改代码时看对应的 [模块与接口](../INDEX.md#runtime)。
- 查异常时按 [症状与日志入口](../04-troubleshooting/INDEX.md) 读取已有记录。
- 改回复生成、定位审核误拦或查离线结果时看 [回复质量](../INDEX.md#reply) 和 [离线实验](../INDEX.md#experiments)。

### 2. 修改代码前必读

- **所有布局边界值**都在 `LayoutProfile` 里，不要硬编码
- 原始消息去重在 `wechat_reader.store.RawMessageStore`，回复状态在 RPA `GlobalStore`。
- **发送消息**只能用 `pbcopy + Command+V`，**严禁**用 `keystroke "a"`

---

## 模块速查表

| 如果你要改... | 修改文件 |
|--------------|---------|
| 窗口截图、Vision OCR、布局解析、画面刷新 | [微信读取库](../wechat-reader.md) 的 `capture/`、`ocr/`、`layout/` 和 `perception/` |
| Bot 同帧并行识别 | [bot_pipeline.py](../../src/perception/bot_pipeline.py) |
| 会话回复状态 | [global_store.py](../../src/session/global_store.py) |
| 回复条件与发送范围 | [policy.py](../../src/reply/policy.py) · [Bot 的 `_reply_targets`](../../src/bot/wechat_bot.py) |
| DH 版本、草稿与审核调用 | [digital_human.py](../../src/reply/digital_human.py) · [dh_runtime.py](../../src/reply/dh_runtime.py) · [dh_worker.py](../../src/reply/dh_worker.py) |
| 审核规则、信息核对和复审提示词 | DH 的 `src/review/`、`prompts/review/`，见[提示词定位](../03-guides/PROMPT_SPEC.md) |
| 确认发出 | [send_confirmation.py](../../src/reply/send_confirmation.py) |
| 发送动作 | `src/action/message_sender.py` ✅ |
| 主循环 | `src/bot/wechat_bot.py` ✅ |
| 运行日志 | `src/logging/bot_logger.py` ✅ |
| 微信历史读取 | [共用微信历史](../03-guides/DIGITAL_HUMAN_DRAFT.md#共用微信历史) · [chat_history.py](../../src/reply/chat_history.py) |

---

## 一次回复查三处

[运行流水](../04-troubleshooting/INDEX.md#logs)查是否进入生成，[私有调用记录](../03-guides/DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录)查审核决定，[发送账本](../04-troubleshooting/TROUBLESHOOTING.md#no-send)查是否确认发出。用同一 `session_id` 和 `tick_id` 关联。

---

## 关键禁忌（会直接导致 bug）

❌ **不要用 `keystroke "a" using command down`**  
原因：中文输入法下会产生拼音碎片（如 `laayaua5aapangaaaaa~`）  
✅ 正确做法：`pbcopy` + `keystroke "v" using command down`

❌ **不要把边界值写死在不同模块里**  
原因：`input_y_min` 一旦改漏就会让输入框内容混入消息  
✅ 正确做法：全部引用 `LayoutProfile`

❌ **不要用简单字符串包含判断去重**  
原因：无法区分"同一位置的消息残留"和"不同的人发同样的话"  
✅ 先核对[读取库原始去重](../wechat-reader.md)和[回复状态](../../src/session/global_store.py)，再检查[发送确认](../../src/reply/send_confirmation.py)。

---

## FAQ

**Q: 为什么旧版本是 monolithic 的？**  
A: 旧版为了快速迭代集中在单个脚本，后来按 [架构设计](../02-architecture/ARCHITECTURE.md) 拆分。现在由 [run_bot.py](../../run_bot.py) 启动 Bot。

**Q: 出了问题怎么排查？**
A: 先按 [症状](../04-troubleshooting/INDEX.md#symptoms) 找对应章节，再看 [已有运行记录](../04-troubleshooting/INDEX.md#logs)。

**Q: 新功能加在哪里？**  
A: 先看它属于哪一层：
- 改截图识别和布局 → `wechat-reader`
- 改回复资格 → RPA 的 `src/bot/` 与 `src/reply/policy.py`
- 改生成或审核规则 → DH 的 `src/generator/` 与 `src/review/`
- 改发送方式 → `action/`
- 改主循环流程 → `bot/`
