# AI Quickstart: 微信 Mac RPA

> 先读 [项目规则](../../AGENTS.md)。有具体问题时，直接打开 [项目文档索引](../INDEX.md) 对应条目。安装、权限和首次启动见 [项目 README](../../README.md#快速开始)。

---

## 30 秒看懂项目

这是一个 **macOS 微信自动化回复机器人**。

- **输入**: 定时截图微信窗口 → OCR 识别文字
- **处理**: 解析聊天布局 → 提取最新消息 → 判断是否需要回复
- **输出**: 调用 LLM 生成回复 → 用 AppleScript 粘贴发送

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
- **去重逻辑**在 `ChatSession` 里，不要在 Bot 里写 `last_reply_content in text`
- **发送消息**只能用 `pbcopy + Command+V`，**严禁**用 `keystroke "a"`

---

## 模块速查表

| 如果你要改... | 修改文件 |
|--------------|---------|
| 截图逻辑 | `src/capture/window_capture.py` ✅ |
| OCR 识别 | `src/ocr/vision_ocr.py` ✅ |
| 布局解析 | `src/layout/layout_parser.py` ✅ |
| 消息提取 | `src/message/extractor.py` ✅ |
| 感知管道（智能预判/API兜底切换） | `src/perception/smart_pipeline.py` ✅ |
| 纯本地 OCR 管道 | `src/perception/vision_pipeline.py` ✅ |
| 布局配置（边界值、阈值） | `src/layout/profile.py` ✅ |
| 会话/去重 | `src/session/chat_session.py` ✅ |
| 回复策略 | `src/reply/policy.py` ✅ |
| digital-human 回复生成桥接 | [dh_runtime.py](../../src/reply/dh_runtime.py) · [dh_worker.py](../../src/reply/dh_worker.py) |
| 发送动作 | `src/action/message_sender.py` ✅ |
| 主循环 | `src/bot/wechat_bot.py` ✅ |
| 运行日志 | `src/logging/bot_logger.py` ✅ |
| 微信历史读取 | [共用微信历史](../03-guides/DIGITAL_HUMAN_DRAFT.md#共用微信历史) · [chat_history.py](../../src/reply/chat_history.py) |

---

## 数据流速记

```
截图 → OCR → Parser解析 → 存储去重 → 回复生成/决策 → 
Action发送 → 记录状态
```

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
✅ 正确做法：用 `MessageIdentity`（chat_name + sender + hash + y坐标）去重，并且回声检测以**时间窗口**（如 10 秒内）为首要条件，y 坐标仅作辅助

---

## FAQ

**Q: 为什么旧版本是 monolithic 的？**  
A: 旧版为了快速迭代集中在单个脚本，后来按 [架构设计](../02-architecture/ARCHITECTURE.md) 拆分。现在由 [run_bot.py](../../run_bot.py) 启动 Bot。

**Q: 出了问题怎么排查？**
A: 先按 [症状](../04-troubleshooting/INDEX.md#symptoms) 找对应章节，再看 [已有运行记录](../04-troubleshooting/INDEX.md#logs)。

**Q: 新功能加在哪里？**  
A: 先看它属于哪一层：
- 改识别逻辑 → `layout/` 或 `message/`
- 改回复策略 → `reply/`
- 改发送方式 → `action/`
- 改主循环流程 → `bot/`
