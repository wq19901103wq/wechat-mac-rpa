# Experiments

This directory contains manual experiments and one-off validation scripts. They are not part of the bot's production startup path.

Older experiments are kept under `legacy/` for reference. Review their dependencies and environment variables before running them.

## 根据当前话头选稿和检索

[context_choice.py](context_choice.py) 供 [C182、C183](../../docs/03-guides/reply-quality/EVIDENCE_INDEX.md#initiative-c182) 离线对照。模块不访问聊天库、不发请求。输入为脱敏后的发言人和正文序列。先冻结顺序和编号映射，传入去重并打乱的整稿列表时，`request(turns, candidates)` 要求从 1 开始选编号。用 `parse(obj, len(candidates))` 读取选择，按原映射取稿，不改文案。

`request(turns)` 只生成查询请求，不传历史候选。用 `parse(obj)` 读取关键词，空串表示放弃，返回 `None` 表示格式错误。调用方先按同群、本人手发、可见时间、撤回状态、隐私与题目隔离筛选。再将同一列表分别交给 `retrieve(query, eligible)`，按不同词项的交集数、时间从新到旧取一条。只把原话和时点交给起草，不传查询、选稿理由或评审资料。对照与试验请求相同则复用。

## 本人纠正与表达习惯

[personal_hints.py](personal_hints.py) 是 [C177–C180](../../docs/03-guides/reply-quality/EVIDENCE_INDEX.md#initiative-c177) 的离线回放。用 `correction(turns)` 取用户要求编号与单条提示，调用 `inject(combined(messages), hint)` 复现三项开发组合。`combined` 来自下文的两项版本。输入 `turns` 为最近至多五句的脱敏（发言人，文本）序列，本人标为“我”。身份标记区分点我、点别人和全体。

另两项没有纳入。`rhythm` 只接收调用方已经按时间、手发身份及题目隔离筛过的回复统计，每个回合为各条长度列表和末条结尾标点，没标点传空串。`recipient` 检查最后发言人的连续消息。提示为空时复用对照稿。模块不读聊天库，不发请求。

## 单项筛选与组合回放

[feature_stack.py](feature_stack.py) 供[群聊开发筛选](../../docs/03-guides/reply-quality/EVIDENCE_INDEX.md#initiative-c172)使用。输入为两条消息的冻结简化请求。用 `extend` 在当前保留请求上只加一个提示，改示例则用下文的 `replace_third`。用 `combined` 从原始请求回放本轮保留的提示，顺序见 `RETAINED`。

盲排整稿后，把 Luna 的左右票、独立 judgejev 的左右原始分传给 `resolve`，分歧题还需传入逐题复核票。另存上下文、分数、依据和左右映射。揭盲后将以题号为键的胜负平难交给 `retain`。只决定开发组合，正式评测及生产配置另行管理。

## 同一批群聊的两项开发对照

[initiative_pilot.py](initiative_pilot.py) 保留 [C170 和 C171](../../docs/03-guides/reply-quality/EVIDENCE_INDEX.md#initiative-c170) 的两个提示和请求改动。仅供离线回放。调用方先核定同群、本人账号、可见时间、撤回和使用范围，剔除与题目或资料重合的示例。模块不取数、不发请求。

1. 固定群聊上文、较早原话和示例。将当时上文和原话交给 `PURPOSE_PROMPT`，从返回中取动作和逐字引文。用 `add_usage` 从原稿请求构造用途稿请求。
2. 有用途且已有三例时，将同一材料、动作、原三例和合格备选交给 `THIRD_PROMPT`。只允许选择已有编号。用 `replace_third` 和同序的第三例文本块构造换例稿请求。未换例时直接复用用途稿。
3. 用两次改动重建实际请求，要求除该处外逐字相同。对照用相同的题目分母，另列新增题、主动补充机会、实际换例和退步。两项结果不支持启用线上策略。

<a id="scenario-replay"></a>
## 微信历史接话校订

仅在离线草稿上使用。先用 [incoming_turn](scenario_replay.py) 在截断的上下文中找本人最后发言后的来话。保留原有时间顺序，以同一批来话生成两侧共用的原稿。没有客户端已读标志时，这只是估计。群内别名须按该聊天核对，昵称相似不等于同一人。事后补的别名单列补测。

[revision_messages 与 revised_draft](scenario_revision.py) 负责构造校订请求和读取输出。传入截点前的消息（`sender`、`text`、`is_self`、`timestamp`）、原稿字符串列表和群聊标志。`self_names` 只给已核实的本人称呼。`behavior` 仅取原路由命中的[场景候选](../../docs/03-guides/reply-quality/skill-candidates)的 `behavior_delta` 内容，无对应候选时留空。`examples` 用原稿当时已拿到的历史示例。禁止加入同题真人答复或后续内容。

试点使用同一模型额外校订一次，温度 0、最多 320 tokens。保留原稿、原始响应和失败项。解析失败不算主动沉默。配对评审先隐藏版本、真人答复与分数，按上下文判断后再揭盲。分开统计实际改写、无需介入、仍待本人、普通回复误删及单稿合适数。[记录](../../docs/03-guides/reply-quality/EVIDENCE_INDEX.md#scenario-skills-edit)

<a id="scenario-routing"></a>
## 线上来话的离线路由回放

用 [scenario_routing.py](scenario_routing.py) 对比上轮的单选与话题、互动方式分别选择。两侧使用同一清单、聊天类型、来话末句和至多三条文字上文。当前输入为空时沿用当时已有的图片描述。把脱敏后的本人发言人标为“我”，不能替换正文里的普通代词。

1. 按线上生成请求的聊天和来话序列（首次观察时间、发送者、内容、类型）合并重试。保留静默和失败批次。未进入生成的错误单列，不能按重试次数折算成来话。
2. 将单选的技能清单和输入交给 `routing_messages(manifest, text, history, group=...)`。一轮返回的话题和互动经 `parse_route(raw, manifest)` 校验。每批最多选一个具体话题和一个熟人打趣，统计 11 类时取并集。普通方式、旧技能及 AI 身份静默均不计。解析失败单列。
3. `revision_behavior(route, rules)` 接收 11 个名称到各自 `behavior_delta` 正文的映射。返回 `None` 表示身份静默，跳过校订并保留空稿。其他返回值原样传给 `revision_messages` 的 `behavior`。这一路只供离线对照。
4. 先隐藏路由标注适用性，再查两侧增减。多选中只要有一项不适用就不算完全正确。报告群私分布、覆盖、误选、未知、双方均未选中的漏例和实际改稿。历史数据的回放覆盖率与生产加载、回复率分别记录。见[试点](../../docs/03-guides/reply-quality/EVIDENCE_INDEX.md#scenario-skills-routing)。
