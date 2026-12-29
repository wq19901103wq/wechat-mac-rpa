# 项目文档索引

第一次运行先看[快速开始](../README.md#快速开始)和[发送范围](03-guides/AUTO_BOT_GUIDE.md#启动前核对发送范围)。排查已有运行从[运行故障](#runtime)进入。回复问题查[生成与审核](#reply)，评测查[离线实验](#experiments)，旧版本查[历史资料](#history)。

| 常见问题 | 直接入口 |
| --- | --- |
| 想单独试用数字人，研究选例、训练或评测 | [Digital Human 开源项目](https://github.com/wq19901103wq/digital-human) · [合成对话演示](03-guides/DIGITAL_HUMAN_DRAFT.md#dh-demo) · [DH 实验目录](https://github.com/wq19901103wq/digital-human/tree/main/scripts/experiments) |
| Bot 是否在运行，改了配置为何没生效 | [查看状态和配置来源](03-guides/AUTO_BOT_GUIDE.md) · [版本切换与回退](../README.md#切换微信-bot-版本) |
| 微信没有新消息，为什么还有识别费用 | [画面刷新条件](wechat-reader.md#静止画面与云端识别用量) · [独立采集器空闲条件](wechat-reader.md#独立采集) |
| 要改信息核对、初审或复审，去哪找 | [提示词与源码](03-guides/PROMPT_SPEC.md) · [审核阶段及日志字段](03-guides/DIGITAL_HUMAN_DRAFT.md#review-stages) |
| 审核通过了，怎么知道有没有发出 | [会话核对和气泡确认](04-troubleshooting/TROUBLESHOOTING.md#no-send) |

<a id="maintenance"></a>
## 文档分工与维护位置

| 内容 | 放在哪里 |
| --- | --- |
| RPA 执行规则与 SOP 更新时机 | 本机仓库根目录 `AGENTS.md` 的「修改流程」。 |
| 贡献与文档维护 | [贡献指南](../CONTRIBUTING.md) · [文档守则](05-meta/standards/STANDARDS_DOCUMENTATION.md) |
| Judge、Gen 的迭代与晋级规则 | [现行 SOP 入口](03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop)。数据、版本和参数由相应入口的清单及配置维护。 |
| 离线运行设置 | [配置来源与改动联动表](03-guides/RPA_OFFLINE_EXPERIMENTS.md#config-sources) 索引并发、缓存和续跑配置。文档链接实际读取的配置，确需分别维护时才列出联动位置。 |
| 已确认可固化的提速与续跑行为 | 写进实际运行的代码或脚本。专题手册记录入口、适用条件，以及需要人工操作的步骤。 |
| 运行结论、逐题状态、日志与案例 | 离线评测查[结果与日志](03-guides/RPA_OFFLINE_EXPERIMENTS.md#results)，个人材料查[本机资料路径](#local-materials)。公开仓库只保留通用流程和[隐私检查](03-guides/DIGITAL_HUMAN_DRAFT.md#隐私检查)。 |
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
| 缺依据是否该退回草稿、什么情况该拦 | [审核与评分边界](03-guides/RPA_OFFLINE_EXPERIMENTS.md#review) · [本机审核口径](#local-materials) |
| RPA 中断了怎么续跑、候选如何接上基线、旧审核拦下的草稿怎么补分 | [断点续跑、批次调度与补分](03-guides/RPA_OFFLINE_EXPERIMENTS.md#resume) · [已有正式对照的覆盖率](03-guides/RPA_OFFLINE_EXPERIMENTS.md#coverage) |
| Digital Human 任务如何续跑、冒烟是否已授权、仅评测如何防止自动采用 | [现行 SOP 入口](03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop) |
| 千题已结束但双评分不足，怎么判断是静默、缺历史网页还是待跑 | [正式对照的覆盖率与缺口](03-guides/RPA_OFFLINE_EXPERIMENTS.md#coverage) |
| 某题慢、如何查 profile、成功评分多少、提速多少 | [结果与日志](03-guides/RPA_OFFLINE_EXPERIMENTS.md#results) |
| Judge 开发题数与群私分布，训练、开发和正式题集，Gen / Judge 版本 | [实例指针与 Data 用途清单](03-guides/RPA_OFFLINE_EXPERIMENTS.md#current-experiment-data) |
| 新一轮选题前，查以前做过什么、结果如何、为何采用或淘汰 | [查历史迭代记录](#iteration-history) |
| Agent 如何自主选题、根据反馈迭代、分配预算和查看进度 | [自主研究流程](03-guides/RPA_OFFLINE_EXPERIMENTS.md#autonomous-research) |
| 怎样排查中间日志、复现异常、解释回复为什么变化 | [逐题对账与迭代记录](03-guides/RPA_OFFLINE_EXPERIMENTS.md#stage-audit) |
| Judge 怎样定位错判、做同批回复对照、记结论和采用决定 | [Judge SOP](03-guides/RPA_OFFLINE_EXPERIMENTS.md#judge-sop) |
| C0 怎样冻结 Judge、做生成 A/B、记录结果 | [Gen SOP](03-guides/RPA_OFFLINE_EXPERIMENTS.md#gen-sop) |
| 小范围预览发现错误，如何判断与本轮改动的关系 | [逐题对照与归因](03-guides/RPA_OFFLINE_EXPERIMENTS.md#pilot-preview) |
| Judge 或 Gen 整轮变慢，怎么按 profile 找瓶颈 | [性能 SOP](03-guides/RPA_OFFLINE_EXPERIMENTS.md#performance-sop) |

<a id="reply"></a>
## 回复生成与质量

| 遇到的问题 | 直接入口 |
| --- | --- |
| 不像本人、复读、旧梗、无增量、few-shot 跑偏 | [核对实际输入](03-guides/PROMPT_SPEC.md) · [本机回复质量资料](#local-materials) |
| 缺依据、人物错位、与上文矛盾、正常回复被拦 | [核对审核阶段](03-guides/DIGITAL_HUMAN_DRAFT.md#review-stages) · [未发送排查](04-troubleshooting/TROUBLESHOOTING.md#no-send) |
| 查一次生成的完整提示词、选例、信息核对、发送结果 | [私有调用记录](03-guides/DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录) · [追踪实现](../src/reply/pipeline_log.py) |
| 草稿与发消息的入口、模型实例或 DH 配置 | [草稿与自动回复](03-guides/DIGITAL_HUMAN_DRAFT.md#草稿与自动回复) · [本机配置](03-guides/DIGITAL_HUMAN_DRAFT.md#本机配置) · [生成桥接代码](02-architecture/MODULE_INDEX.md#reply-runtime) |
| 要改提示词或找实际加载入口 | [回复提示词入口](03-guides/PROMPT_SPEC.md) |
| 找用户原话、历史错例、上一轮实验证据 | [本机资料路径](#local-materials) · [查历史迭代记录](#iteration-history) |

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
| Bot 入口、管理后台、LaunchAgent 与后台日志 | [Bot 入口](../run_bot.py) · [Bot 常驻安装脚本](../scripts/install_bot_launchagent.sh) · [后台入口](../scripts/admin.py) · [管理后台运行说明](03-guides/AUTO_BOT_GUIDE.md#管理后台) |
| 配置自动回复、看日常开发和运行入口 | [自动回复指南](03-guides/AUTO_BOT_GUIDE.md) · [项目工作流](03-guides/WORKFLOW.md) |
| 调整管理后台页面、找代码审计记录 | 本机 `.claude/rules/frontend.md` · [代码审计后台](03-guides/CODE_AUDIT_WORKFLOW.md) |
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

- 查用户原话、选择卡决定和适用范围。见[本机资料路径](#local-materials)。
- 查 Digital Human 的评测包、实验记录和采用决定。[实例迭代记录入口](03-guides/RPA_OFFLINE_EXPERIMENTS.md#digital-human-iteration-history)
- 查 Judge 的训练指标、特征使用情况与历次内部对照。[本人话题延续迭代](03-guides/RPA_OFFLINE_EXPERIMENTS.md#judge-self-continuation)
- 查 Data 的版本和题集用途、目标群乙补充题及其适用范围。[现行 Data 入口](03-guides/RPA_OFFLINE_EXPERIMENTS.md#current-experiment-data) · [目标群乙补充题记录](03-guides/RPA_OFFLINE_EXPERIMENTS.md#group_b-data-history)
- 取回旧生成器、Skill、工具和冻结配置。见[历史源码与复现方法](archive/README.md#rpa-c0)。
- 查 RPA 每轮的改动、评测口径与结论。见[本机历史实验账单](#local-materials)。
- 查 RPA 正式对照、逐题产物和测速。[结果与日志](03-guides/RPA_OFFLINE_EXPERIMENTS.md#results)
- 按回复问题找过去的案例和实验证据。见[本机案例索引](#local-materials)。
- 查主动接话、历史检索、联网查询、Wiki、示例和 Skill 的历次结论，见本机案例索引的 `#initiative-decisions`。
- 查群聊 Gen 漏答、复述、自谦、选例和转述的历次改动、原题和两版回复，见本机案例索引的 `#e13`。

<a id="local-materials"></a>
### 本机资料路径

下列路径相对 RPA 仓库根目录。个人材料仅保存在原工作区，公开仓库不包含这些文件。

| 查找内容 | 文件 |
| --- | --- |
| 回复质量关键词、用户要求 | `docs/03-guides/reply-quality/README.md`、`docs/03-guides/reply-quality/USER_REQUIREMENTS.md` |
| 审核边界、案例索引和踩坑记录 | `docs/03-guides/reply-quality/REVIEW_BOUNDARIES.md`、`docs/03-guides/reply-quality/EVIDENCE_INDEX.md`、`docs/03-guides/reply-quality/PITFALLS.md` |
| 原话和选择卡记录 | `data/reply-quality-knowledge/USER_SOURCES.md` |
| 历史实验账单和早期记录 | `docs/03-guides/JUDGE_C0_CANONICAL_WORKFLOW.md` 的 `#experiment-ledger`、`docs/05-meta/EXPERIMENTS.md` |
