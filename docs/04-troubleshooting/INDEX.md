# 微信运行排查索引

从故障发生的时间、聊天或 `tick_id` 定位已有记录，再跳到对应症状和代码。其他主题见 [项目文档索引](../INDEX.md)。

<a id="logs"></a>
## 先看哪份日志

| 要找什么 | 本机记录或入口 |
| --- | --- |
| 启动失败、崩溃、卡住、报错栈 | `data/logs/runtime_YYYYMMDD.log`，按故障日期和时段查。 |
| 截图、识别、决策与发送执行到哪一步 | `data/logs/execution.jsonl`，按时间和 `tick_id` 查。 |
| 对应 tick 已保存的 OCR、布局、消息和截图 | `data/debug/tick_*.json`（如已采集），用其中的 `screenshot_path` 找对应截图。[字段与症状](TROUBLESHOOTING.md#2-症状速查表) |
| 生成决策、实际是否发送、生成输入输出 | `data/cases.db` 的 `tick_log` 记录决策和发送结果。完整调用按 [私有数据库调用记录](../03-guides/DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录) 查。 |
| 实验进度、并发、Judge 耗时或缓存 | [离线实验产物与 profile](../03-guides/RPA_OFFLINE_EXPERIMENTS.md#results) |

日志目录可由 `WECHAT_BOT_LOGS_DIR` 覆盖，见 [BotLogger](../../src/logging/bot_logger.py)。测试、截图采集、回放和重启按 [项目授权规则](../../AGENTS.md) 执行。

<a id="symptoms"></a>
## 按症状直达

| 症状关键词 | 对应章节 | 相关代码 |
| --- | --- | --- |
| 微信窗口找不到、黑屏、隐藏、提示禁止捕获 | [窗口捕获失败](TROUBLESHOOTING.md#capture-window) | [窗口捕获](../../src/capture/window_capture.py) |
| 截图找不到、`screenshot_path` 指向 `/tmp` | [截图路径](TROUBLESHOOTING.md#screenshot-path) | [感知流水线](../../src/perception/smart_pipeline.py) |
| OCR 为空、残留旧 `clusters` | [OCR 空结果](TROUBLESHOOTING.md#empty-ocr) | [感知流水线](../../src/perception/smart_pipeline.py) · [OCR 实现](../../src/ocr/vision_ocr.py) |
| `chat_name` 为空、消息缺失、昵称或 `sender` 识别错 | [聊天名](TROUBLESHOOTING.md#chat-title) · [消息缺失](TROUBLESHOOTING.md#missing-messages) · [昵称误判](TROUBLESHOOTING.md#wrong-sender) | [布局配置](../../src/layout/profile.py) · [消息提取](../../src/message/extractor.py) |
| 未切聊、未读候选没选中、切错聊天 | [切聊决策](TROUBLESHOOTING.md#no-switch) | [Bot 主循环](../../src/bot/wechat_bot.py) · [界面动作](../../src/action/ui_interactor.py) |
| 明明有人说话却没回复、有草稿却没发 | [回复决策](TROUBLESHOOTING.md#no-send) · [完整调用记录](../03-guides/DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录) | [Bot 主循环](../../src/bot/wechat_bot.py) · [发送动作](../../src/action/message_sender.py) |
| `search_memory` 搜不到、只返回本人、人物错、截断、关系缺失 | [无召回](MEMORY_SEARCH_TROUBLESHOOTING.md#empty-results) · [只返回本人](MEMORY_SEARCH_TROUBLESHOOTING.md#self-only) · [错人物](MEMORY_SEARCH_TROUBLESHOOTING.md#wrong-person) · [截断](MEMORY_SEARCH_TROUBLESHOOTING.md#truncated-results) · [关系缺失](MEMORY_SEARCH_TROUBLESHOOTING.md#missing-relations) | [记忆引擎](../../src/memory/engine.py) |
| 微信原始历史缺失、读取依赖或数据源异常 | [共用微信读取](../wechat-reader.md) | [历史读取桥接](../../src/reply/chat_history.py) |
| 回复正常生成但不像本人、复读或被误拦 | [回复质量关键词索引](../03-guides/reply-quality/README.md#关键词索引) | [生成与选例入口](../03-guides/DIGITAL_HUMAN_DRAFT.md#rpa-与-dh-的调用边界) |

<a id="testing-references"></a>
## 排查资料与测试入口

[故障处理约定](../05-meta/standards/STANDARDS_TESTING_BUGS.md) · [测试数据维护](../05-meta/TEST_ETHICS.md) · [OCR 测试入口](../../tests_integration/README.md) · [早期测试与成绩归档](../archive/README.md#historical-benchmarks)

## 历史排查记录

[启动与日志调查案例](RUNTIME_INVESTIGATION.md) · [旧版 Tick 调查案例](TICK_INVESTIGATION_GUIDE.md) · [踩坑记录](LESSONS_LEARNED.md) · [历史解决方案](SOLUTIONS.md) · [OCR 噪声混入提示词复盘](FIX_PROTOCOL.md)
