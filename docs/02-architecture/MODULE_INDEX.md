# 模块索引 (Module Index)

> 按问题和文件找负责模块。运行故障从 [症状和日志](../04-troubleshooting/INDEX.md) 进入，默认回复生成见 [digital-human 桥接](#reply-runtime)。其他主题见 [项目文档索引](../INDEX.md)。

---

## 按问题类型索引

### "消息识别错了"
| 现象 | 可能原因 | 修改文件 |
|------|---------|---------|
| 聊天名识别错 | title_y_max / title_x_max_ratio 不准 | `src/layout/profile.py` |
| 输入框内容混入消息 | input_y_min 太松 | `src/layout/profile.py` |
| 时间戳被当成消息 | TIMESTAMP_PATTERNS 不完整 | `src/layout/layout_parser.py` |
| 自己消息被当成对方 | 绿色气泡检测失败 | `src/layout/layout_parser.py` |
| 消息顺序错乱 | 提取时未按 y 排序 | `src/message/extractor.py` |
| 昵称识别错 | nickname 区域边界不对 | `src/layout/profile.py` |

### "回复时机错了"
| 现象 | 可能原因 | 修改文件 |
|------|---------|---------|
| 自己发的话又回复 | 发送者识别或未回复列表 | [消息提取](../../src/message/extractor.py) · [回复状态](#session-store) |
| 对同一句话反复回复 | 原始消息重复入库，或已回复状态未记录 | [共用微信组件](../wechat-reader.md) · [回复状态](#session-store) |
| 群聊没 @ 也回复、回复过于频繁 | 群聊触发条件、回复冷却、生成决策 | [触发策略](../../src/reply/policy.py) · [Bot 编排](../../src/bot/wechat_bot.py) |

### "发送内容错了"
| 现象 | 可能原因 | 修改文件 |
|------|---------|---------|
| 回复太长、不像本人、与上文不相关 | 生成提示词、上下文或 few-shot | [回复质量关键词索引](../03-guides/reply-quality/README.md#关键词索引) · [digital-human 桥接](#reply-runtime) |
| 草稿正常但被拦、线上信息补充异常 | 审核决策或信息补充 | [审核边界](../03-guides/reply-quality/REVIEW_BOUNDARIES.md) · [调用记录](../03-guides/DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录) |

### "发送动作异常"
| 现象 | 可能原因 | 修改文件 |
|------|---------|---------|
| 发出去是乱码 | 用了 keystroke 输入中文 | `src/action/message_sender.py` |
| 没发出去 | AppleScript 失败 | `src/action/message_sender.py` |
| 切换聊天失败 | 坐标点击未命中或聊天列表未识别 | `src/action/ui_interactor.py` / `src/layout/layout_parser.py` |
| 截图失败 | 找不到微信窗口 | `src/capture/window_capture.py` |

### "排查问题找不到信息"
| 现象 | 可能原因 | 修改文件 |
|------|---------|---------|
| 不知道 Bot 为什么没回复 | execution.jsonl 缺少 decision 日志 | `src/logging/bot_logger.py` |
| 原始历史找不到、生成没读到近期消息 | SQLite 路径、消息采集、近期上下文查询 | [共用微信组件](../wechat-reader.md) · [近期查询](../../src/reply/chat_history.py) |
| 回复状态或未回复列表异常 | SQLite 中的消息和回复状态 | [回复状态](#session-store) |

### "Benchmark 回归失败"
| 现象 | 可能原因 | 修改文件 |
|------|---------|---------|
| C0 / Judge 分数回落或运行慢 | 生成、样本、资料准备或评分 | [离线实验指南](../03-guides/RPA_OFFLINE_EXPERIMENTS.md) |
| OCR Quality 失败 | 感知层 prompt/API 变更 | `src/perception/smart_pipeline.py` |
| Memory Search 失败 | Wiki 别名缺失或 BM25 参数变更 | `src/memory/engine.py` |
| Chat List Unread 失败 | 未读角标识别逻辑变更 | `src/perception/smart_pipeline.py` |

---

## 按文件索引

### `src/models/base.py`
- **定位**: L1 领域模型
- **改什么**: 基础数据结构变更
- **不改什么**: 业务逻辑
- [模型入口](../../src/models/base.py) · [共用微信数据模型](../wechat-reader.md)

### `src/capture/window_capture.py`
- **定位**: L2 截图
- **改什么**: 窗口查找逻辑、截图方式、Retina 适配
- **不改什么**: OCR、消息解析
- **Spec**: [specs/CAPTURE_SPEC.md](specs/CAPTURE_SPEC.md)

### `src/ocr/vision_ocr.py`
- **定位**: L2 OCR
- **改什么**: 改用其他 OCR 引擎（如 EasyOCR）、坐标转换
- **不改什么**: 过滤、布局解析
- **Spec**: [specs/OCR_SPEC.md](specs/OCR_SPEC.md)

### `src/layout/profile.py`
- **定位**: L2 配置
- **改什么**: 所有边界值、颜色阈值
- **不改什么**: 解析逻辑本身

### `src/layout/layout_parser.py`
- **定位**: L3 布局分组
- **改什么**: 区域分组算法、时间戳检测、气泡检测
- **不改什么**: 消息去重、发送逻辑
- **Spec**: [specs/LAYOUT_SPEC.md](specs/LAYOUT_SPEC.md)

### `src/message/extractor.py`
- **定位**: L3 消息提取
- **改什么**: 消息合并规则、昵称匹配、sender_type 判定
- **不改什么**: OCR、截图

### `src/perception/smart_pipeline.py`
- **定位**: L3.5 智能感知管道（主力）
- **改什么**: 本地预判与 API 兜底的切换逻辑、像素差异阈值、多模态 API 调用
- **不改什么**: 去重策略、回复生成
- **Spec**: [specs/PERCEPTION_SPEC.md](specs/PERCEPTION_SPEC.md)

### `src/perception/vision_pipeline.py`
- **定位**: L3.5 纯本地 OCR 管道（备用回退）
- **改什么**: 聚合视觉链路、错误处理、聊天切换预留接口
- **不改什么**: 去重策略、回复生成

<a id="session-store"></a>
### `src/session/global_store.py`

[GlobalStore](../../src/session/global_store.py) 提供 RPA 的回复状态、未回复列表与发送标记。去重、原始消息模型和 SQLite 由[共用微信组件](../wechat-reader.md)负责。

### `src/reply/policy.py`
- **定位**: L4 决策
- **改什么**: 回复触发条件、@检测、私聊/群聊区分
- **不改什么**: 发送执行
- [触发策略](../../src/reply/policy.py) · [未回复与未发送排查](../04-troubleshooting/TROUBLESHOOTING.md#no-send)

<a id="reply-runtime"></a>
### digital-human 回复生成桥接

- [digital_human.py](../../src/reply/digital_human.py) 组装输入并处理草稿与审核结果。[dh_runtime.py](../../src/reply/dh_runtime.py) 管理子进程，[dh_worker.py](../../src/reply/dh_worker.py) 适配 DH。默认配置和 DH 侧入口见 [RPA 与 DH 的调用边界](../03-guides/DIGITAL_HUMAN_DRAFT.md#rpa-与-dh-的调用边界)。
- 生成、审核、发送和耗时的记录入口见 [私有数据库调用记录](../03-guides/DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录)。

### `src/reply/generator.py`
- 旧 C0 生成器仍供[离线实验](../../scripts/run_experiment.py)和历史对比脚本使用。微信自动回复不会调用它，DH 失败时也不会切换到该生成器。
- [旧生成器设计](specs/REPLY_SPEC.md)

### `src/reply/session_memory.py`
- **定位**: L4 会话缓存
- **改什么**: 工具缓存 TTL、缓存 key 生成规则
- **不改什么**: 工具实现本身

### `src/action/message_sender.py`
- **定位**: L4 执行
- **改什么**: 发送方式、剪贴板处理、快捷键
- **不改什么**: 回复内容决策
- **Spec**: [specs/ACTION_SPEC.md](specs/ACTION_SPEC.md)

### `src/action/ui_interactor.py`
- **定位**: L4 坐标/UI 操作
- **改什么**: 聊天列表点击、输入框聚焦、坐标点击逻辑
- **不改什么**: 回复内容决策
- **依赖**: 由 `VisionPipeline` / `LayoutParser` 提供 `ChatListItem` 坐标

### `src/llm/openclaw_client.py`
- **定位**: L4 LLM 客户端
- **改什么**: Kimi 本地代理连接配置
- **不改什么**: 业务逻辑

### `src/utils/qwen_client.py`
- **定位**: L4 LLM 客户端
- **改什么**: DashScope API 调用参数
- **不改什么**: 业务逻辑

### `src/bot/wechat_bot.py`
- **定位**: L5 编排
- **改什么**: 主循环流程、错误处理、多会话管理
- **原则**: 保持薄（thin），只负责调用各层，不包业务逻辑
- [现行主循环](../../src/bot/wechat_bot.py) · [Bot 编排设计](ARCHITECTURE.md#211-bot-orchestrator-l5)

### `src/bot/reply_log.py`

[生成与发送记录](../../src/bot/reply_log.py)负责写入 `tick_log`、逐条更新发送进度和回写确认结果。新气泡的匹配规则在 [send_confirmation.py](../../src/reply/send_confirmation.py)，已确认发送的读取规则在 [sent_ledger.py](../../src/reply/sent_ledger.py)。

### `src/badcase/case_generator.py`
- **定位**: L5 辅助工具
- **改什么**: benchmark case 生成逻辑
- **不改什么**: 生产运行逻辑

### `src/badcase/judge_worker.py`
- **定位**: L5 辅助工具
- **改什么**: Judge LLM 评估逻辑
- **不改什么**: 生产运行逻辑

### `src/badcase/review_server.py`
- **定位**: L5 辅助工具
- **改什么**: 人工审核 Web 服务

### `src/memory/engine.py`
- **定位**: L4 长期记忆
- **改什么**: Wiki 更新 prompt、BM25 搜索参数、别名发现规则、外挂 overrides 格式
- **不改什么**: 消息去重、回复生成
- [记忆检索实现与参数入口](../03-guides/MEMORY_SEARCH_SPEC.md) · [记忆模块设计](specs/MEMORY_SPEC.md)

### `src/tools/tool_registry.py`
- **定位**: L4 工具注册
- **改什么**: 新增工具、工具参数 schema、内置工具实现
- **不改什么**: LLM 调用逻辑
- **Spec**: [specs/TOOLS_SPEC.md](specs/TOOLS_SPEC.md)

### `src/utils/`
- **定位**: L1-L5 共享工具
- **改什么**: 群聊检测正则、名称归一化规则、XML 解析逻辑、文本压缩策略
- **不改什么**: 业务逻辑
- **核心约束**: 被 2 个及以上模块使用的规则必须放在此处，禁止分散实现
- **Spec**: [specs/UTILS_SPEC.md](specs/UTILS_SPEC.md)

### `src/utils/chat_utils.py`
- **定位**: L1-L5 共享工具
- **改什么**: 群聊检测正则、名称归一化

### `src/utils/text_utils.py`
- **定位**: L1-L5 共享工具
- **改什么**: 文本压缩、格式化

### `src/utils/xml_utils.py`
- **定位**: L1-L5 共享工具
- **改什么**: XML 解析、转义

### `src/utils/debug_logger.py`
- **定位**: L4 调试工具
- **改什么**: 日志字段、序列化格式

### `src/utils/llm_client.py`
- **定位**: L4 LLM 抽象
- **改什么**: 通用 LLM 调用封装

### `src/logging/bot_logger.py`
- **定位**: L4 可观测性
- **改什么**: 日志级别、execution.jsonl 事件类型、埋点位置
- **不改什么**: 业务决策逻辑
- [运行日志入口](../04-troubleshooting/INDEX.md#logs)

### Benchmark 测试文件
- `src/benchmarks/ocr_quality.py` — 私有 OCR 质量评估核心（代表性/回归分层）
- `src/benchmarks/private_runner.py` — 私有 benchmark 编排、版本留痕和机器候选筛选
- `scripts/run_private_benchmarks.py` — 缓存优先的统一命令入口与报告
- `src/tests/test_reply_quality_benchmark.py` — 回复质量评估（24 cases）
- `src/tests/test_reply_quality_benchmark_v2.py` — 回复质量多维度评估
- `src/tests/test_reply_stability_benchmark.py` — 回复稳定性一致性
- `src/tests/test_tool_decision_benchmark.py` — 工具决策评估（27 cases）
- `src/tests/test_memory_search_benchmark.py` — 记忆搜索评估（29 cases）
- `src/tests/test_chat_list_unread_benchmark.py` — 未读角标评估（23 cases）
- `src/tests/test_judge_quality_benchmark_v2.py` — 私有固定 GT + 数据库新增标签的 Judge 质量评估（多轮多数投票）

---

## 依赖图

```
models/base.py
    ↑
    ├── capture/window_capture.py
    ├── ocr/vision_ocr.py
    ├── layout/profile.py
    │       ↑
    │   layout/layout_parser.py
    │
    ├── message/extractor.py
    │       ↑
    │   perception/vision_pipeline.py  ← 纯本地 OCR 管道
    │       ↑
    │   perception/smart_pipeline.py  ← 主力：本地预判 + API 兜底
    │       ↑
│   session/global_store.py    ← 回复状态，继承共用微信组件的原始消息存储
    │   reply/policy.py
    │   reply/digital_human.py    ← 默认回复生成，经 dh_runtime / dh_worker 调用 Digital Human
    │   action/message_sender.py
    │   action/ui_interactor.py
    │       ↑
    │   bot/wechat_bot.py
    │
    ├── utils/                      ← L1-L5 共享
    │
    ├── badcase/                    ← L5 辅助，独立不进入生产链
    │
    └── logging/bot_logger.py
```

**注意**: 箭头方向表示 "被依赖"。没有循环依赖。

**新增依赖规则**: `logging` 和 `session/global_store` 可被 Bot (L5) 直接依赖，但不可被 L1-L3 依赖。
