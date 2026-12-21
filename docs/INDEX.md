# 项目文档索引

按问题直达 [离线实验与性能](#experiments)、[回复生成与质量](#reply)、[运行故障与代码定位](#runtime) 或 [历史资料](#history)。运行状态以已有日志和产物为准。任务范围内的修改和验证可直接执行，见本机 `AGENTS.md`。

<a id="maintenance"></a>
## 文档分工与维护位置

| 内容 | 放在哪里 |
| --- | --- |
| RPA 执行规则 | 本机 [AGENTS.md](../AGENTS.md)。 |
| 贡献、修改文档与更新 SOP | [贡献指南](../CONTRIBUTING.md) · [SOP 更新规则](../AGENTS.md#修改流程) |
| Judge、Gen 的迭代与晋级规则 | [现行 SOP 入口](03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop)。数据、版本和参数由相应入口的清单及配置维护。 |
| 离线运行设置 | [配置来源与改动联动表](03-guides/RPA_OFFLINE_EXPERIMENTS.md#config-sources) 索引并发、缓存和续跑配置。文档链接实际读取的配置，确需分别维护时才列出联动位置。 |
| 已确认可固化的提速与续跑行为 | 写进实际运行的代码或脚本。专题手册记录入口、适用条件，以及需要人工操作的步骤。 |
| 运行结论、逐题状态、日志与案例 | 专题手册索引本机产物。离线评测从[结果与日志](03-guides/RPA_OFFLINE_EXPERIMENTS.md#results)进入，回复案例从[案例与实验索引](03-guides/reply-quality/EVIDENCE_INDEX.md)进入。个人回复专题、逐题账本、历史流程及固定回放脚本仅在原工作区保留。公开仓库可查[通用流程和隐私检查](03-guides/DIGITAL_HUMAN_DRAFT.md#隐私检查)。 |
| 旧流程与历次决定 | 通过[历史资料](#history)找历史账单和归档。 |

新增主题时在对应专题索引加入口。移动入口或变更流程口径时，同步更新指向它的链接。

<a id="experiments"></a>
## 离线实验与性能

| 遇到的问题 | 直接入口 |
| --- | --- |
| 实验跑得慢、能否开到 16 路、测速脚本在哪 | [离线测速与并发](03-guides/RPA_OFFLINE_EXPERIMENTS.md#benchmark) |
| 改并发、改缓存、续跑用哪份配置、旧入口还要改哪里 | [共享配置与旧入口联动表](03-guides/RPA_OFFLINE_EXPERIMENTS.md#config-sources) |
| 每路都建回复示例索引、Judge 反复准备、Wiki 有没有缓存 | [公共索引与评分资料缓存](03-guides/RPA_OFFLINE_EXPERIMENTS.md#shared-materials) |
| 为什么生成后还有审核、`information_review`、发送初审和复审、`direct_score` | [离线审核调用与耗时](03-guides/RPA_OFFLINE_EXPERIMENTS.md#review) |
| 缺依据是否该退回草稿、什么情况该拦 | [回复审核边界](03-guides/reply-quality/REVIEW_BOUNDARIES.md#b01) |
| RPA 中断了怎么续跑、候选如何接上基线、旧审核拦下的草稿怎么补分 | [断点续跑、批次调度与补分](03-guides/RPA_OFFLINE_EXPERIMENTS.md#resume) · [已有正式对照的覆盖率](03-guides/RPA_OFFLINE_EXPERIMENTS.md#coverage) |
| Digital Human 任务如何续跑、冒烟是否已授权、仅评测如何防止自动采用 | [现行 SOP 入口](03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop) |
| 千题已结束但双评分不足，怎么判断是静默、缺历史网页还是待跑 | [正式对照的覆盖率与缺口](03-guides/RPA_OFFLINE_EXPERIMENTS.md#coverage) |
| 某题慢、如何查 profile、成功评分多少、提速多少 | [结果与日志](03-guides/RPA_OFFLINE_EXPERIMENTS.md#results) |
| Judge 开发题数与群私分布，训练、开发和正式题集，Gen / Judge 版本 | [实例指针与 Data 用途清单](03-guides/RPA_OFFLINE_EXPERIMENTS.md#current-experiment-data) |
| 新一轮选题前，查以前做过什么、结果如何、为何采用或淘汰 | [查历史迭代记录](#iteration-history) |
| Judge 怎样定位错判、做同批回复对照、记结论和采用决定 | [Judge SOP](03-guides/RPA_OFFLINE_EXPERIMENTS.md#judge-sop) |
| C0 怎样冻结 Judge、做生成 A/B、记录结果 | [Gen SOP](03-guides/RPA_OFFLINE_EXPERIMENTS.md#gen-sop) |
| Judge 或 Gen 整轮变慢，怎么按 profile 找瓶颈 | [性能 SOP](03-guides/RPA_OFFLINE_EXPERIMENTS.md#performance-sop) |

<a id="reply"></a>
## 回复生成与质量

| 遇到的问题 | 直接入口 |
| --- | --- |
| 不像本人、复读、旧梗、无增量、few-shot 跑偏 | [回复质量关键词索引](03-guides/reply-quality/README.md#关键词索引) |
| 缺依据、人物错位、与上文矛盾、正常回复被拦 | [审核边界](03-guides/reply-quality/REVIEW_BOUNDARIES.md) |
| 查一次生成的完整提示词、选例、信息核对、发送结果 | [私有调用记录](03-guides/DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录) · [追踪实现](../src/reply/pipeline_log.py) |
| 草稿与发消息的入口、模型实例或 DH 配置 | [草稿与自动回复](03-guides/DIGITAL_HUMAN_DRAFT.md#草稿与自动回复) · [本机配置](03-guides/DIGITAL_HUMAN_DRAFT.md#本机配置) · [生成桥接代码](02-architecture/MODULE_INDEX.md#reply-runtime) |
| 要改提示词或找实际加载入口 | [回复提示词入口](03-guides/PROMPT_SPEC.md) |
| 找用户原话、历史错例、上一轮实验证据 | [案例与实验索引](03-guides/reply-quality/EVIDENCE_INDEX.md) · [私有材料入口](03-guides/reply-quality/README.md#按任务找文档) |

<a id="runtime"></a>
## 运行故障与代码定位

| 遇到的问题 | 直接入口 |
| --- | --- |
| 微信窗口没抓到、黑屏、OCR 为空、昵称识别错、切错聊天或未发送 | [按症状排查](04-troubleshooting/INDEX.md#symptoms) |
| Bot 启动失败、崩溃、卡住，或不知道先读哪个日志 | [运行日志入口](04-troubleshooting/INDEX.md#logs) |
| 维护 OCR 用例、查有哪些现成的测试和故障处理入口 | [排查资料与测试入口](04-troubleshooting/INDEX.md#testing-references) |
| 记忆检索为空、只返回本人、召回错误人物、关系查不到 | [记忆检索症状](04-troubleshooting/MEMORY_SEARCH_TROUBLESHOOTING.md#2-症状速查表) · [检索实现与参数入口](03-guides/MEMORY_SEARCH_SPEC.md) |
| 微信原始历史读取、采集、安装依赖 | [共用微信读取](wechat-reader.md) |
| 第一次接手、环境和配置、首次启动 | [根 README 快速开始](../README.md#快速开始) · [AI 快速上手](01-quickstart/AI_QUICKSTART.md) |
| Bot 入口、管理后台、LaunchAgent 与后台日志 | [Bot 入口](../run_bot.py) · [Bot 常驻安装脚本](../scripts/install_bot_launchagent.sh) · [后台入口](../scripts/admin.py) · [管理后台运行说明](../README.md#admin-service) |
| 配置自动回复、看日常开发和运行入口 | [自动回复指南](03-guides/AUTO_BOT_GUIDE.md) · [项目工作流](03-guides/WORKFLOW.md) |
| 调整管理后台页面、找代码审计记录 | [后台页面约定](../.claude/rules/frontend.md) · [代码审计后台](03-guides/CODE_AUDIT_WORKFLOW.md) |
| 需要找到负责的模块、接口与架构约束 | [模块索引](02-architecture/MODULE_INDEX.md) · [接口参考](02-architecture/API_SURFACE.md) · [架构设计](02-architecture/ARCHITECTURE.md) · [编码原则](02-architecture/CODING_PRINCIPLES.md) |
| 改文档、查代码约定、协作或维护项目 | [贡献指南](../CONTRIBUTING.md) · [文档维护](05-meta/standards/STANDARDS_DOCUMENTATION.md) · [代码守则](05-meta/standards/STANDARDS_CODING.md) · [协作守则](05-meta/CODE_OF_CONDUCT.md) · [产物与待办入口](05-meta/TODO.md) |

<a id="history"></a>
## 历史资料

| 要找什么 | 入口 |
| --- | --- |
| 已处理的故障及经验 | [踩坑记录](04-troubleshooting/LESSONS_LEARNED.md) · [历史解决方案](04-troubleshooting/SOLUTIONS.md) |
| 后台早期故障、旧测试说明、README 原 Benchmark 成绩 | [测试和性能归档](archive/README.md#historical-benchmarks) |
| 旧数据模型、已退役方案、测试与性能资料、状态和审计快照 | [归档索引](archive/README.md) |
| OCR 噪声进入提示词 | [OCR 事故复盘](04-troubleshooting/FIX_PROTOCOL.md) |

<a id="iteration-history"></a>
### 查历史迭代记录

按问题、假设或版本找相关轮次。记录新轮次、用户反馈和决定时沿用[每轮记录规则](03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-records)。

- 查用户原话、选择卡决定和适用范围。[私有意见账本（本机）](../data/reply-quality-knowledge/USER_SOURCES.md) · [现行回复要求](03-guides/reply-quality/USER_REQUIREMENTS.md)
- 查 Digital Human 的评测包、实验记录和采用决定。[实例迭代记录入口](03-guides/RPA_OFFLINE_EXPERIMENTS.md#digital-human-iteration-history)
- 查 Judge 的训练指标、特征使用情况与历次内部对照。[本人话题延续迭代](03-guides/RPA_OFFLINE_EXPERIMENTS.md#judge-self-continuation)
- 查 Data 的版本和题集用途、目标群乙补充题及其适用范围。[现行 Data 入口](03-guides/RPA_OFFLINE_EXPERIMENTS.md#current-experiment-data) · [目标群乙补充题记录](03-guides/RPA_OFFLINE_EXPERIMENTS.md#group_b-data-history)
- 查 RPA 每轮的改动、评测口径与结论。[历史实验账单](03-guides/JUDGE_C0_CANONICAL_WORKFLOW.md#experiment-ledger) · [早期 RPA 实验记录](05-meta/EXPERIMENTS.md)
- 查 RPA 正式对照、逐题产物和测速。[结果与日志](03-guides/RPA_OFFLINE_EXPERIMENTS.md#results)
- 按回复问题找过去的案例和实验证据。[案例与实验索引](03-guides/reply-quality/EVIDENCE_INDEX.md)
- 查主动接话、历史检索、联网查询、Wiki、示例和 Skill 哪些已经试过、哪些值得继续。[方向与结论](03-guides/reply-quality/EVIDENCE_INDEX.md#initiative-decisions)
- 按漏答、复述、自谦、选例和转述查 Gen 改过什么、是否采用，再找原题和两版回复。[群聊 Gen 迭代与错例](03-guides/reply-quality/EVIDENCE_INDEX.md#e13)
