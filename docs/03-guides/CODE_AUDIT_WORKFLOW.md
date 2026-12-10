# 代码审计后台与历史记录

从[管理后台](../../README.md#admin-service)进入 `/code-audit`。修复与授权规则统一见 [AGENTS.md](../../AGENTS.md)。

## 字段说明

| 字段 | 用途 |
|------|------|
| `status` | 当前流转状态 |
| `notes` | 人工点评/给 AI 的要求/反馈（人机对话中"人"的话）|
| `ai_proposal` | AI 回复的修复方案（人机对话中"机器"的话）|

## 早期审计发现（7 条）

| ID | 级别 | 标题 | 文件 |
|----|------|------|------|
| api_timestamp_missing | P0 | API 时间戳系统性缺失 | smart_pipeline.py |
| layout_timestamp_bug | P0 | 布局引擎时间戳 100% fallback | layout_analyzer.py |
| judge_weight_mismatch | P0 | 消息判断与过滤逻辑权重不匹配 | message_router.py |
| weflow_mode_check | P1 | weflow_mode 检查应在解析后 | message_router.py |
| timestamp_extract_inconsistent | P1 | 时间戳提取与解析逻辑不一致 | smart_pipeline.py |
| bot_self_msg_no_create_time | P1 | 机器人消息无 create_time | message_router.py |
| already_handled_mislabel | P2 | 已处理消息误判为 error | message_router.py |
