# Experiments

This directory contains manual experiments and one-off validation scripts. They are not part of the bot's production startup path.

Older experiments are kept under `legacy/` for reference. Review their dependencies and environment variables before running them.

<a id="scenario-replay"></a>
## 微信历史接话校订

仅在离线草稿上使用。先用 [incoming_turn](scenario_replay.py) 在截断的上下文中找本人最后发言后的来话。保留原有时间顺序，以同一批来话生成两侧共用的原稿。没有客户端已读标志时，这只是估计。群内别名须按该聊天核对，昵称相似不等于同一人。事后补的别名单列补测。

[revision_messages 与 revised_draft](scenario_revision.py) 负责构造校订请求和读取输出。传入截点前的消息（`sender`、`text`、`is_self`、`timestamp`）、原稿字符串列表和群聊标志。`self_names` 只给已核实的本人称呼。`behavior` 仅取原路由命中的[场景候选](../../docs/03-guides/reply-quality/skill-candidates)的 `behavior_delta` 内容，无对应候选时留空。`examples` 用原稿当时已拿到的历史示例。禁止加入同题真人答复或后续内容。

试点使用同一模型额外校订一次，温度 0、最多 320 tokens。保留原稿、原始响应和失败项。解析失败不算主动沉默。配对评审先隐藏版本、真人答复与分数，按上下文判断后再揭盲。分开统计实际改写、无需介入、仍待本人、普通回复误删及单稿合适数。[记录](../../docs/03-guides/reply-quality/EVIDENCE_INDEX.md#scenario-skills-edit)
