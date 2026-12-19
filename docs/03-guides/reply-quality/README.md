# 回复质量知识库

更新：2026-11-20。记录用户要求、生成经验、审核边界和失败教训；真实聊天与人物资料另存本机私有目录。

[项目文档索引](../../INDEX.md) · [离线实验与测速](../RPA_OFFLINE_EXPERIMENTS.md)

## 按任务找文档

| 要做什么 | 入口 |
| --- | --- |
| 确认用户到底要求什么 | [用户明确要求](USER_REQUIREMENTS.md) |
| 改善生成、选例和上下文使用 | [生成质量经验](GENERATION.md) |
| 按熟人互动情境选本人 few-shot | [场景选例 skill](../../../skills/personal-chat-scenes/SKILL.md) |
| 判断该放还是该拦，防止擅加标准 | [审核边界与已废止误解](REVIEW_BOUNDARIES.md) |
| 避免重复踩坑、重复试失败方案 | [踩坑记录](PITFALLS.md) |
| 查案例、实验结果及其证据范围 | [案例与实验索引](EVIDENCE_INDEX.md) |
| 查群聊 Gen 的历史改动、采用决定和已有错例 | [群聊 Gen 迭代与错例](EVIDENCE_INDEX.md#e13) |
| 查 16 路并发、公共索引、评分缓存、审核调用与断点续跑 | [离线实验入口](../../INDEX.md#experiments) |
| 查用户原话与历史定位 | [私有来源索引](../../../data/reply-quality-knowledge/USER_SOURCES.md) |
| 查人物背景、称呼和梗 | [私有人物背景](../../../data/reply-quality-knowledge/PERSON_BACKGROUND.md) |
| 看旧案例的生成差距与正常正例 | [私有案例回顾](../../../data/reply-quality-knowledge/HISTORICAL_CASES.md) |

## 关键词索引

| 搜索词 | 稳定条目 |
| --- | --- |
| 缺依据、未知、矛盾、身份错位、像本人 | [U01](USER_REQUIREMENTS.md#u01)、[B01](REVIEW_BOUNDARIES.md#b01) |
| 夸张、发挥、判断、感受、状态 | [U02](USER_REQUIREMENTS.md#u02)、[U07](USER_REQUIREMENTS.md#u07) |
| 复读、复制、队形、复读机 | [U03](USER_REQUIREMENTS.md#u03)、[B03](REVIEW_BOUNDARIES.md#b03) |
| 互捧、自谦、拆台、挤兑 | [U04](USER_REQUIREMENTS.md#u04)、[G02](GENERATION.md#g02) |
| 群聊答错人、多话题漏答、追问、转述、自谦和无效复述的历史实验 | [E13](EVIDENCE_INDEX.md#e13) |
| 硬玩梗、反转、包袱、套话 | [U05](USER_REQUIREMENTS.md#u05)、[P02](PITFALLS.md#p02)、[E06](EVIDENCE_INDEX.md#e06) |
| 反复续梗、模仿语气、AI 示例过滤 | [E10](EVIDENCE_INDEX.md#e10) |
| 旧回复带偏、本人语气、角色标记、不强求幽默 | [U05](USER_REQUIREMENTS.md#u05)、[E11](EVIDENCE_INDEX.md#e11) |
| 聊天搜索来源、旧自动回复、完整原文匹配、来源漏标 | [E12](EVIDENCE_INDEX.md#e12) |
| 增量、复述、解释、总结、常识、显摆看过视频 | [U06](USER_REQUIREMENTS.md#u06)、[G01](GENERATION.md#g01) |
| 无谓追问、搜索、聊天记录、跨聊天 | [U08](USER_REQUIREMENTS.md#u08)、[G04](GENERATION.md#g04)、[E05](EVIDENCE_INDEX.md#e05) |
| 工具结果、跨轮、上一句知道下一句不知道 | [U09](USER_REQUIREMENTS.md#u09)、[P05](PITFALLS.md#p05) |
| few-shot、本人示例、同一朋友、情境错配 | [U10](USER_REQUIREMENTS.md#u10)、[G03](GENERATION.md#g03)、[P03](PITFALLS.md#p03)、[E06](EVIDENCE_INDEX.md#e06) |
| fsjev、judgejev、选例与判别模型命名 | [U23](USER_REQUIREMENTS.md#u23) |
| 多策略生成、主动接话与选稿 | [U24](USER_REQUIREMENTS.md#u24)、[多策略开发试点](EVIDENCE_INDEX.md#c140) |
| 完整提示、新旧规则、冲突、合并 | [E08](EVIDENCE_INDEX.md#e08)、[P10](PITFALLS.md#p10) |
| 正常追问、提议、情绪回应、误拦 | [B02](REVIEW_BOUNDARIES.md#b02)、[E01](EVIDENCE_INDEX.md#e01) |
| 本人手发、机器人代发、答案泄漏 | [G05](GENERATION.md#g05)、[P04](PITFALLS.md#p04) |
| 本人资料、当前工作、来源错用、示例补试 | [G05](GENERATION.md#g05)、[E09](EVIDENCE_INDEX.md#e09) |
| 过拟合、重采样、无效样本、模型比较 | [P06](PITFALLS.md#p06)、[E02](EVIDENCE_INDEX.md#e02) |
| 推全、反复校验、线上是否生效、速度 | [U18](USER_REQUIREMENTS.md#u18)、[U19](USER_REQUIREMENTS.md#u19)、[P08](PITFALLS.md#p08) |
| 离线直评、发送初审复审、`information_review` 耗时 | [离线审核调用与耗时](../RPA_OFFLINE_EXPERIMENTS.md#review) |
| 不自作主张、记录要求、文档分拆 | [U21](USER_REQUIREMENTS.md#u21)、[B04](REVIEW_BOUNDARIES.md#b04) |

## 怎么使用和维护

1. 回复相关任务先查本索引，再按关键词加载相关小节；无需每次全量塞入所有历史。
2. **用户要求 U、生成经验 G、审核边界 B、踩坑 P、证据 E 分开记录。** 经验与假设不能改写成用户授权。
3. 用户最新原话覆盖被纠正的旧归纳。改口径时更新对应 U/B 条目，在废止表保留误解与纠正来源。
4. 新案例记录当时输入、回复来源、输出、具体差距和发送状态；实验记录变量、改善与退步、采用决定。原始结果不回写，另附按新口径的解释。
5. ID 保持稳定；新增条目追加 ID。原话来源可用 S/C 编号检索，完整上下文在私有 JSON 中。
6. 纯文档整理不等于提示词已加载、生成质量已改善或服务已恢复。线上状态须查实际运行记录。

公开文档只放通用规范和归纳；真实姓名、群名、聊天原文、原始请求及人物细节放被 Git 忽略的 `data/reply-quality-knowledge/`。克隆公开仓库后私有链接可能不可用。

相关入口：[处理 SOP](../REPLY_QUALITY_SOP.md) · [问题清单 Q01–Q11](../REPLY_QUALITY_ISSUES.md) · [DH 接入与实现边界](../DIGITAL_HUMAN_DRAFT.md) · [工程踩坑](../../04-troubleshooting/LESSONS_LEARNED.md)。
