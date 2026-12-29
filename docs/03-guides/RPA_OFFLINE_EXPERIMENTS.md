# RPA 离线实验与测速

新一轮 Judge 或 Gen 迭代从[现行 SOP 入口](#iteration-sop)开始。RPA 批跑和测速从[配置与入口](#config-sources)开始。已有 RPA 对照从原检查点续跑，旧发送审核导致的草稿缺分可用原入口补分。

[项目文档索引](../INDEX.md) · [查历史迭代记录](../INDEX.md#iteration-history)

<a id="iteration-sop"></a>
## 现行 SOP 入口

涉及 JEV 时按本机 `reply-quality/USER_REQUIREMENTS.md#u23` 的命名约定写明 `fsjev` 或 `judgejev`。选稿实验分别记录排序模型和评价依据。

下表链接指向 [Digital Human（DH）](https://github.com/wq19901103wq/digital-human) 主分支。复现时从本机 `config/digital_human.json` 的 `repository` 定位 DH 工作区，使用当轮冻结版本。文中的个人材料、实例与回放记录仅在[本机私有目录](../INDEX.md#local-materials)可用。

先查[历史迭代记录](../INDEX.md#iteration-history)，再从[实例指针和 Data 清单](#current-experiment-data)读取本轮版本和题集。依据本机仓库根目录的 `AGENTS.md`，在任务范围内可直接进行测试、回放、复核或评测。

数字人代码和对应的测试统一在 DH 维护，包括离线试验中的选稿、检索、示例排序、场景规则、训练与评审。RPA 负责微信输入、调用适配、发送和本机案例回放记录。先查 [DH 实验入口](https://github.com/wq19901103wq/digital-human/blob/main/scripts/experiments/README.md) 和既有实现。小样保留、DH 代码合入、冻结候选、正式对照和生产采用分别记录。公开提交前分别按两仓的[隐私检查](DIGITAL_HUMAN_DRAFT.md#隐私检查)复核。

每轮迭代按四阶段拆分（获取 idea → 实现 idea → 实验流程 → 复盘）：

1. **获取 idea**。按[自主选题](#research-discovery)交叉核对外部实现、用户意见、历史试验、数据分析和实际对话。先查同条件记录，写明旧结论、本次差异和反例。
   Gen 选题时主动考虑生成模型和思考深度。换模型与调思考档分别立项，后一种固定模型。用现用草稿和真人回复的差异写明预期改善的行为。
2. **实现 idea**：按 [Gen SOP](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-GEN.md) / [Judge SOP](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-JUDGE.md) 做单变量改动，冻结版本、配方与学习证据绑定
3. **实验流程**：配对生成并用冻结 Judge 评分（或按对应 SOP 评测）。开发试点按[试点验收](#pilot-acceptance)事先写清判据，运行中按[逐题对账](#stage-audit)定位第一处分歧。
4. **复盘**：开发试点先核对策略是否生效，再逐题解释双向胜负翻转。按[试点验收](#pilot-acceptance)和[记录规则](#iteration-records)留档结果、证据缺项及是否进入下一阶段的决定。

| 要做什么 | 所属文档 |
| --- | --- |
| <a id="judge-sop"></a>迭代 Judge、定位错判、比较同一批回复、记录与采用 | [Judge SOP](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-JUDGE.md) |
| <a id="gen-sop"></a>迭代 Gen（C0）、配对生成、用冻结 Judge 评分 | [Gen SOP](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-GEN.md) |
| <a id="performance-sop"></a>查性能预算、profile 与续跑 | [性能 SOP](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP-PERFORMANCE.md) |
| 查通用实验流程、冒烟和评测授权、采用的停止边界 | [共同 SOP](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP.md) · [授权边界](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP.md#verification-authorization) · [仅评测时如何停止](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP.md#evaluation-only) |
| Digital Human 任务并发、独立 worker 限流后续接 | [调度操作](https://github.com/wq19901103wq/digital-human/blob/main/docs/ASYNC-ITERATION.md#提交和启用) · [暂停与恢复](https://github.com/wq19901103wq/digital-human/blob/main/docs/ASYNC-ITERATION.md#暂停与恢复) |
| 查新旧 Data 的用途与隔离规则 | [共同 SOP 的版本与题集来源](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP.md#version-sources) · [本轮数据入口](#current-experiment-data) |

<a id="stage-audit"></a>
### 从一次改动追到一条回复

把下面的记录放进原实验说明、逐题日志和账单。沿用原题号和看板卡片。记录只读核对过程，不参与选稿、审核或发送。

| 时点 | 记录和检查 | 应能回答 |
| --- | --- | --- |
| 选题 | 先查同条件历史和反例。把待解释的现象定位到最早可见的异常步骤。写下另一种可能原因。 | 旧实验为什么没解决？用哪个观察区分两种解释？ |
| 开跑前 | 冻结两侧代码和实际运行版本、模型与采样、提示词、数据及时间边界、评审与阈值、预算和停止条件。写明只改哪一处、适用题、预期中间变化、整稿指标、推翻假设的条件。 | 哪些步骤必须重算？哪些输入相同，可共用结果？ |
| 首批完成 | 从首页进入案例，抽看群聊、私聊、触发与未触发题。以实验、题号、方案、步骤、尝试序号关联请求、返回、解析结果、下一步实收。逐项核对下表。 | 策略真的送达了吗？首次结果为何被改写、丢弃或重试？ |
| 运行中 | 对全量做可自动化的比对。按原因汇总异常、空结果和未知，追到原始响应和影响范围。发现输入串题、答案泄漏或版本漂移时，分开标记受影响的题，保留原始记录。 | 哪些题可比？哪些需要补证？看板上能找到失败的那次尝试吗？ |
| 收尾 | 分开报告定位集和未参与调参的核验集、群私、线上来源和开发来源。核对每个改稿、双向翻转、异常及不变的关键反例。留存原票，再写采用与否、剩余疑问、重试要改变的条件。 | 哪一步改变了回复？有没有同样通顺的其他接法？哪些仍无法归因？ |

调试用例和核验用例分开。按源事件和消息检查训练、历史示例及评测重合，另列会话重合。同一会话的新上文只能说明该上文未见。候选提示先做泄漏检查。本人原回复和后续事实留到事后复核。

| 交接 | 核对双方的实物 | 常见误判 |
| --- | --- | --- |
| 原始输入 → 选题 | 对齐裁剪前后的消息、发言人、引用和时间。保留首次选择、校验失败理由、重试和最终行号。 | 两段输入的第 3 行可能指向不同消息。校验触发的改选不能全归给新提示。 |
| 选题 → 检索及示例 | 对照目标、关联句、实际查询和候选池。分别数有资格、召回、入选、送达。先查同群、同人及近期的可用量，按可靠标识绑定。 | 池中没有、没有召回、排序落后和适配淘汰要分开。群名相同不能证明同群。 |
| 材料 → 写稿 | 按[检索验收](REPLY_QUALITY_SOP.md#retrieval-check)查请求、命中、筛选理由和网页正文。用入选编号及内容核对实际写稿请求中的目标原话、材料片段和示例全文。 | 返回非空仍可能全无关。送达不能证明模型采纳。 |
| 写稿 → 改稿及审核 | 对照原始返回、解析后各气泡、实际追加意见、改稿结果及审核输入。注明清洗、截断、单稿分、阈值及调用的模型。 | 区分原稿已错、改稿改反、选稿丢失、审核误判。像本人和接得通是两个判断。 |
| 审核 → 实际结果 | 核对选定稿、审核决定、RPA 触发条件和最终发送回执。离线仅记录实际运行到的步骤。 | 评分通过、草稿接口返回与微信实发分别计数。 |

**自动核对的入口。** 回放沿用 DH 本机 `private/reply-pilots/mobile-board/run_replay.py`，先登记并读回首页。对保留选题事件和写稿请求的双臂回放，可在离线汇总时调用同目录的 `stage_audit.check(case, arm)`。用 `retrieval_log.py` 展示原始步骤和每次尝试。适配器将检查结果连同题号、方案、原件位置及复用关系写回私有报告。检查异常时保留原稿和异常原因。旧记录缺字段写未知，复用写明来源。真实内容只在私有看板查看。

**读数与归因。** 从计划题数逐项核对完成、失败、暂停、未执行。再列有效配对、双方有分、改选、变稿、空稿、未触发、复用和补分，各写分母。状态可能重叠。逐题比较第一处分歧是否传到下游、终稿有何具体得失、还有什么解释。只测试选中哪句话时，可以对同目标共用下游，但要数清被固定的其他变化。此时无法推断整套提示上线后的效果。判据和分母保持开跑时的定义。

可复用的结论格式为「假设与反证条件 → 首次分歧及证据链接 → 下游实际变化 → 两组回复得失 → 未知与替代解释 → 本轮决定及再试条件」。中断后先查原件、在跑任务和最后完成步骤，按[续跑规则](#resume)处理。复现另记，原轮记录不覆盖。

流程参考 [OpenTelemetry 的跨步骤追踪](https://opentelemetry.io/docs/concepts/signals/traces/)、[DVC 的参数与指标对照](https://doc.dvc.org/user-guide/experiment-management/comparing-experiments)、[Langfuse 的逐题与整轮评测](https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk)和 [autoresearch 的定额实验及取舍记录](https://github.com/karpathy/autoresearch)。复用本机记录和看板，不向外部平台上传对话。

<a id="auto-trials"></a>
### 自动化试验怎么运行和查看

手机实验看板首页选「自动化实验」，同一轮也保留在「回放」。首页显示当前节点、各步完成量、产出和停止原因。点逐题对照可核对原始输入、各次返回及判断依据。看板每分钟同步，更新时间属于最近一次进度写入。状态不明时先核对进程和落盘记录。

1. 开放任务先走[自主选题](#research-discovery)。确定实验方向后，在共享回放入口登记变量、最大轮数、开发集和独立核验集的划分、决胜规则与停止条件。先读回首页再调用模型。
2. 用开发结果检验假设。结合总体分布、过程证据与反例，决定继续、换方向或收尾。保存分支依据、所有候选和失败尝试。在查看核验结果前锁定一个候选。核验只做一次，结果不再用于本轮选择。
3. 每个节点记录完成量、时间、异常和产出。分别列出首答、重试、最终有效结果及复用来源，缺失和未执行单列。只观察行为的无标签样本独立汇报。
4. 结论写清主指标能说明什么、哪些步骤没有测试。自动筛选结束后保留原版和证据。进入正式评测或生产采用仍按相应实验范围和准入条件执行。

本机 DH 入口为 `private/reply-pilots/mobile-board/run_replay.py`。进度状态由 `auto_panel.py` 维护，具体试验配方和逐题证据留在本机。自动化卡片复用首页、签名链接和逐题组件。

<a id="research-discovery"></a>
#### 自主选题

**先找方向，再选实验。** 主 Agent 给出要改善的结果、为什么值得做、已知限制和可用预算。开放选题先读跨轮经验，包括负结果、未执行和待验证的线索。把研究者能用的证据和工具交给他们，保留自主选题与转向空间。只在用户已指定时限定具体机制。案例用于发现现象、解释原因和检验反例，现成的案例表、预测接口或旧指标不能圈定研究范围。

用共享入口 `run_replay.py auto-lab discover` 登记调研。先比较不同成因和解决路径，明确主选、备选及暂缓理由。可以研究模型能力、训练目标和数据覆盖，也可以从检索、推理成本、评测偏差或外部新方法切入。举例不构成固定分工。模型迭代说明现用模型在哪个环节受限、替换或训练是否可行、怎样隔离变量以及如何衡量真实收益。不能仅凭某个代理分数变动推断成稿变好。

**何时换方向。** 汇总同一机制的有效试验，区分没有触发、没有收益、发生退步、证据不足和执行失败。局部改动反复无收益或原假设已被反例推翻，停止沿用该思路，主动查公开论文、开源实现和其他系统的做法，找不同机制。记录原始出处、可借鉴部分、迁移缺口与最小验证办法。旧方向只有出现能改变判断的新证据或条件才重试。明确限定的任务按原范围收尾，另记备选。

首轮分开取材，共享目标和必要的版本信息。研究者自行决定假设、备选方向和验证方法。研究者不能联网时，主 Agent 负责检索并交付已核对的来源与方法摘要。只用公开问题检索，私人材料留在本机。看板区分文献线索、项目观察、实测和未测，保留缺项和适用范围。

- **外部研究与实现**。查论文、开源项目和实际评测方法，说明能借用什么、迁移到本项目缺哪些条件。
- **用户目标和历史记录**。回查后续纠正、未采用和未触发的改动、同条件结果与原先的停止理由。区分用户选择、评测分数和使用效果。
- **数据和运行过程**。看样本与独立会话分布、模型与训练覆盖、特征贡献、耗时、失败和下游实收。分开统计群聊、私聊和未覆盖人群。检查不同阶段是否在优化同一件事。
- **实际对话**。回看上文、本人回复、草稿和过程证据，同时找合理反例。避免从少数错例直接推断普遍原因。

收齐后先检查共用数据和共同假设。多名研究者引用同一批材料只算一个证据来源。按问题影响、证据强弱、能否区分其他解释和验证成本决定优先级。对照触发条件、例外、实际动作和预期观察后再合并，留下未验证的差异。记录主选、备选和暂缓理由。进入已授权的实验阶段后再选执行器、冻结指标和单变量。

#### 按研究方向分工

主 Agent 先查旧轮，确定研究目标、可改范围、预算、比较规则与停止条件。每个研究方向自己找问题、提出假设、提交可执行改动和设计反例。主 Agent 负责分配资源、查证、防止泄题和总结跨方向经验。调度通过 MAC，保留任务名、回执、失败与分歧。

1. **分发材料。** 候选作者只拿对应方向的开发证据。文本任务关闭文件与命令工具。固定执行器只接收声明过的可变参数。题单、核验答案、评测代码与取舍规则由主流程持有。分开记录输入隔离和文件权限的实际边界。
2. **保留不同优势。** 在同一份冻结开发题上逐项比较预先指定的指标。只有另一方案每项都不差且至少一项更好时，才按优势淘汰该方案。失败和缺题保留在全量记录内。记录候选来源、父版本和去留依据，等分保留来源。探索池与独立核验的唯一入选方案分开。
3. **独立复核。** 复核者拿明确标注版本的必要材料，核对诊断、反例和过度限制。主 Agent 回查原始证据，记录争议与修订。新提案不能继承父版本成绩。需要新题验证的方案标记为未测，旧记录只用于复盘。
4. **停止并归档。** 核验后不回调参数。程序到预算、无新方向或核验结束时停下。中断后核对每个已完成节点的产物，重启仍按项目约定。手机看板展示方向、节点、候选取舍、异常和下一步。

<a id="autonomous-research"></a>
#### 自主研究如何接续

从共享入口 `run_replay.py auto-lab` 查看可用样本和运行研究。先区分未用过的题、未见过的会话和本轮开发组以外的会话。缺少独立会话时明确标记，探索复查不得计入正式晋级。

1. 每个方向有独立的研究记录。记录起始证据、可改变的变量、每次假设和反证条件、实际版本、逐题差异及异常。后续任务读取本方向的记录和开发反馈，自己判断是否继续、换思路、保留或结束。换了执行会话仍保留来源。主 Agent 不代写下一轮方案。
2. 固定执行器按预先的题单和指标跑对照。先保存真实请求与返回，复算命中、退步和无效项，再把结果反馈给对应方向。实际执行与研究建议分开显示。记录没有分到预算、重复、执行失败和主动结束的原因。
3. 并行试验后，按登记规则把剩余预算分给有新假设且有证据支持的方向。保留原始分数，关注分组退化和验证成本。样本少时只把排名用于分配试验机会。复查前锁定唯一方案，没达到条件就记录跳过，不补做更有利的对比。
4. 从「Agent 进度」查看当前任务和每个方向的历史，从「自动化实验」核对假设、反馈、去留原因与逐题过程。验收自主性时核对后续任务收到的实测证据和据此做出的决定。仅提交一次提案的方向标明实际进度。按次启动的研究在授权轮次结束时停止。

#### 方向、预算与经验

在「Agent 进度」里，当前任务按实际会话显示。研究方向按实验记录显示，跨任务保留假设、实际改动、逐轮成绩、未执行原因和最终决定。展开方向可追到各次回执和逐题记录。名额按新选题次数计，复用、重试和留给复查的额度分列。任务交回、实验成功和上线采用分别记录。

- **独立执行与核对。** 主流程固定题单、基线、评测器、可改范围和调用上限。作者提交假设和可执行改动。独立审查对照两者，指出重合的机制和实现偏差。保存判断依据。先处理重复和偏差，再分配名额。评分由固定执行器根据原始返回计算。假设偏离、没有改善和调用失败分别记录。
- **把预算用在不同问题上。** 先保留复查额度，再按完整开发对照的净收益、改对与改错、分组表现及重试情况安排追加。只在登记范围内分配，未用完的额度可退回。相同改动不重复计分。开发阶段的探索机会与进入复查的条件分别冻结。旧研究仍按登记时的规则复算。
- **跨批接续。** 研究记录保留原始任务和失败。开放选题时汇集单人实验、多方向试验和公开方法调研的可复用摘要，核对实际发给研究者的内容。摘要写清证据、局限、未测部分和再试条件。核验题目、答案和核验结果不进入研究者材料。研究按已授权批次进行，主 Agent 负责按回执推进和解释分歧。

机制参考 [Outerloop](https://outerloop.science/) 的独立测量、[AIM](https://imhgchoi.github.io/agentic-idea-manager/) 的想法管理和预算分配、[EvoScientist](https://github.com/EvoScientist/EvoScientist) 的经验复用。使用既有调度和本机评测入口。

早期设计参考 [RD-Agent 的研究循环](https://github.com/microsoft/RD-Agent/blob/main/rdagent/components/workflow/rd_loop.py)、[GEPA 的分场景候选选择](https://github.com/gepa-ai/gepa)、[autoresearch 的固定评测](https://github.com/karpathy/autoresearch/blob/master/program.md)和 [Anthropic 的按需分工](https://www.anthropic.com/research/multi-agent-research-system)。

<a id="pilot-acceptance"></a>
### 开发试点验收

群聊回复的单项改动按 [U26](../INDEX.md#local-materials) 筛选一次。冻结 20 条，包含普通来话。每个候选只改一项，独立方向可共用原稿。未触发照计，同文记平。按预定主指标胜多于负就直接进完整开发对照，无需再扩一轮小样。叠加时用组合直接对原稿，不累加净胜。

用户已授权从开发到推全时，逐分支提交 `--stage fixed_test --no-smoke --auto-adopt`，用 `run --branch` 限定本次候选。开发微正保留开发版，直接对生产达到冻结准入门槛后进入固定验收，通过后推全。未达标就停在对应阶段。同条件缺题续跑，已有结果复用。仅交办评测时沿用[共同 SOP 的停止点](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP.md#evaluation-only)。

Luna 隐去版本、参考答案和另一方分数后盲评整稿。记录 judgejev 版本、同题两份单稿分及分差方向；正式链路若已含 Luna 特征，另取独立 judgejev 做双评并说明区别。所有不一致（含平、难）由主审回看上文、实发提示和示例，对照当时本人回复，逐条记取舍再揭盲。本人后续消息只供回看。保留原票，分开报告训练材料重合、适用题动作和整稿改善。[DH 实验目录](https://github.com/wq19901103wq/digital-human/tree/main/scripts/experiments)

1. **开跑前定义预期。** 在本轮说明写清哪些题适用、策略在什么条件下应触发、正确执行时应出现什么可观察动作、用什么证据区分命中与误触发，以及什么结果会推翻假设。例如，群聊引用策略须锚定原本要回应的消息或人，引用标记出现只能作为找证据的线索。
2. **运行时保留证据。** 逐题保留或引用已有产物，分别记录输入是否满足适用条件、策略是否实际进入请求或触发、输出动作是否正确。用上下文、请求记录、工具追踪或实际回复支持相应判断；基线动作可观察时一并记录。复用历史草稿时，两侧模型和温度按实际生成请求记录。清单与请求不一致的轮次单列，多个变量同时变化时不将净胜归因于单项策略。
3. **收尾先核对策略是否生效。** 报告适用题数／试点题数、策略送达或触发题数／适用题数、正确执行题数／适用题数，并列出适用性、触发或执行无法判定的题数与缺项。只有可判定题有证据时，另报其分母；未知项保留为未知，动作标记也不能代替正确执行。
4. **逐题解释两个方向的翻转。** 每一胜和每一负各列一行，写题号、上下文或追踪链接、两版输出与原冻结判定、预期动作是否正确发生、翻转方向是否符合假设和归因依据。区分目标机制、非目标行为变化、同文或无可辨差异的判定噪声、证据不足。例如，同文翻转归为判定噪声，改成直接回答但未执行引用的胜例归为非目标行为，正确引用却反向翻转须记录为与预期不符。
5. **给出阶段决定。** 原识别率、胜负平和净胜照常报告，另写哪些翻转可归因于策略、缺项如何影响结论，以及是否进入正式对照、保留现用版或采用。执行证据不足或翻转不支持假设时，正净胜不足以证明策略有效。使用已有开发产物，缺证据如实记录；按任务需要补做复核、回放或评分，固定验收沿用共同 SOP。

<a id="pilot-preview"></a>
#### 小范围预览时，哪些问题和本轮改动有关

先把同题原稿和新稿放在一起，分开写**这条回复好不好**和**本轮改动影响了什么**。一条新稿可以补充有用信息，同时接错对象。两点都写，保留原始判定。

| 看到的现象 | 预览中怎么记 |
| --- | --- |
| 两版都有同一处错误 | 记为原有问题。若新版说得更肯定、影响更大，另记加重的部分。 |
| 仅新版出现错误，或旧错消失 | 先记新增或修复，再检查改动是否触发、什么内容实际送达、回复用了哪一处。找不到联系时注明归因未定。 |
| 评分下降、接法不同或没用上某段材料 | 对照完整上下文，说清有无具体损失。新事实、新角度和自然的不同接法可以加分。错过的机会与错误分列。 |

有分歧时核对谁在问谁、说的是哪个人和哪个时点，并注明评审实际看到了哪些消息。参考回复和后续对话仅供事后复核。区分当时不可知、检索未命中、筛选未送达和送达后未采用。

若提示词和资料一起变化，优先复用已有对照。需要定位时，固定模型、采样、上文、示例和新版提示，只去掉新增资料，检查**同一处问题**是否仍出现。多段资料可拆开核对。单次差异只作线索，补查结果另列，不回填原稿或改写原轮统计。

预览页逐题附上两版回复、具体得失、与本轮的关系和证据缺口。汇总时区分有问题的题数、本轮新出现的题数和有证据支持归因的题数。

### MLX LoRA 重新训练与测速

监督数据来源或评测隔离有误时，先在一次更新结束后保存旧任务的适配器、优化器和随机状态，核对哈希与退出状态。从同一原始底座独立初始化，训练与历史示例共用清洗后的池。按当前 Data 的来源、整聊留出、消息 ID 和时间窗口排除重合，跨版本再核对同聊同秒同文。示例须早于题目上文，验证题及相邻事件不得参与训练或选例。

[clean_sft](https://github.com/wq19901103wq/digital-human/blob/main/scripts/experiments/clean_sft.py) 按 Data 的会话间隔筛选回复，仅剥离与结构化引用逐字相符的尾注。逐条用末轮解析器核对目标，屏蔽缺少真人依据的分析正文，分别记录格式和回复的权重。分群私记录训练和固定验证集 loss。更换监督范围或权重后，不跨配方直接比较 loss。实际回复效果用冻结输入从头生成核验。

共享缓存限制在冻结层、同模式相同输入前缀以内。测速时先预热，再在同一批数据上交替执行，等待 GPU 完成，单列冷启动和稳定耗时。启用前核对目标、权重、隐藏状态、loss、梯度和实际更新，超过预设误差就保留原路径。启动后验证断点重载及各秩维度的参数变化。[回归测试](https://github.com/wq19901103wq/digital-human/blob/main/tests/experiments/test_clean_sft.py)覆盖会话、引用、监督掩码和缓存边界。

### MLX LoRA 扩容续训

固定缩放系数时，用 [expand_lora](https://github.com/wq19901103wq/digital-human/blob/main/scripts/experiments/expand_lora.py) 扩展 `x @ A @ B`。新增 A 列按输入维度随机初始化，新增 B 行置零。两侧都补零会让新增维度的梯度一直为零。保留原有权重、优化器状态、步数和随机状态，只给新增部分的 Adam 一阶和二阶矩补零。

恢复前核对各投影的 `A @ B` 与原断点一致。至少两次真实更新后，逐投影核对新增的 A 列、B 行相对初始化有变化，且对应的 Adam 状态已有非零值。检查失败时保留现场，从扩容前的断点修复，单独归档失效区间。[回归测试](https://github.com/wq19901103wq/digital-human/blob/main/tests/experiments/test_expand_lora.py)覆盖初始等价和新增维度的梯度。

<a id="digital-human-iteration-history"></a>
### Digital Human 迭代记录

- 从下面的本机配置定位实例。在实例 `experiments/<实验 ID>/` 读 `spec.json`、`state.json` 和 `bill.md`，需要解释错判时再读已有逐题记录和 `traces/`。
- 通过实验定义找到 `judge_eval/` 下的冻结评测包。复用时依据包内 Data、Gen、材料和回复绑定。查采用决定用 `pointers.json` 里的指针与采用记录。

<a id="iteration-records"></a>
### 每轮记录规则

1. Gen、Judge、Data 或 RPA 流程开一轮，就在对应实验账单、Data 清单或现有项目记录里写日期或轮次、要解决的问题、具体改动和适用范围。引用两版版本、输入和配置的原件。暂停或交接时补当前进度与续接位置。
2. 用户提出意见、纠正或选择时，追加到[私有意见账本（本机）](../INDEX.md#local-materials)。写原话或选项、来源、涉及的轮次或规则、适用范围和处理状态。可定位历史消息时保留原始引用。后来变更的意见保留原条目，并链接到接替它的决定。
3. 收尾时在原记录写已有结果、缺项、是否采用及原因，链接本轮相关用户意见和产物。开发试点一并链接[策略执行统计和双向翻转逐题表](#pilot-acceptance)，真实对话和逐题证据留在本机实验记录。未采用、暂停、未完成、无有效对照或没有观察到变化的轮次同样留档。已有结果和配置由原件维护，索引只提供入口。群聊 Gen 按[问题索引](../INDEX.md#local-materials)（`#e13`）登记，其他方向从[历史迭代索引](../INDEX.md#iteration-history)进入。
4. **每个调研方向都要有结论。** 按问题查旧结论，包括只调研、没有出稿的方向。收尾时在同一索引更新证据入口、结论和重试条件。证据不足时写清缺哪一项。重试保留旧轮入口，注明本次改变了什么。主动接话沿用[方向与结论](../INDEX.md#local-materials)（`#initiative-decisions`）。[用户要求](../INDEX.md#local-materials)（`#u25`）

<a id="judge-self-continuation"></a>
### Judge 旧轮次：本人话题延续

四版内部留出对照依次尝试同命题且角色一致、高连续性、独占字对占比，以及从已有资料取回复承接对象。各版新增特征用于树分裂的次数为 0，逐题判定没有翻转。前三版未达到当轮预先冻结的条件，第四版只记录观察。这四版内部对照均未新增模型请求，正式千题对照与采用均未执行。[提案与四版报告](#judge-files) · [用户关于 Judge 训练的意见](../INDEX.md#local-materials)（`#c37`）

<a id="current-experiment-data"></a>
## 当前实验数据与版本

1. 在 RPA 的本机 `config/digital_human.json` 读取 `repository`、`instances_root` 和 `instance`，找到对应 Digital Human 工作区及实例。[配置示例](../../config/digital_human.json.example)
2. 从该实例的 `pointers.json` 读取 `data` 和版本指针。`production_gen`、`production_judge` 是已采用版本。Digital Human 的常规开发对照从所迭代组件的 `iteration_gen` 或 `iteration_judge` 起步，对照生产时用对应的 `production_*`。迭代 Judge 时固定生产 Gen，迭代 Gen 时固定生产 Judge。
3. 打开实例的 `data/<data>/purposes.json`，在 `roles` 里按用途查题。Judge 训练用 `judge_training`，Judge 开发对照用完整的 `judge_development`，Gen（C0）开发对照用 `development`，独立正式评测用 `fixed_test`。题集文件、总题数、群聊与私聊分布、指纹都从对应条目读取。

已经冻结的实验从本轮清单和检查点恢复。共同 SOP 开头的日期修订记录当时的版本。历史 RPA C0 开发和正式对照各有冻结题集，当前 Judge 开发题数只查 `judge_development`。已有 RPA C0 对照的版本、题集和材料见[基线清单](#baseline-files)与 [A/B 实验定义](#ab-files)。旧 RPA 生成器、Skill 路由、训练与配套评测脚本已归档。依赖旧配置的任务按[历史源码与复现方法](../archive/README.md#rpa-c0)在独立目录恢复。DH 回放读取该轮清单的 `binding` 和版本材料。

<a id="group_b-data-history"></a>
目标群乙 的 v3 开发补充包已按用户反馈扩到 30 题，其中 27 道日常群聊、3 道安排边界题，明确等本人确认安排的正例为 0。补充包独立统计，冻结的 Data 题集仍从上面的用途清单读取。[补充包清单](#arrangement-files) · [用户补题意见](../INDEX.md#local-materials)（`#c34`）

<a id="benchmark"></a>
## 从生成到评分的测速

测速用 `run <结果目录名>`，读取离线运行配置。两版各自写入逐题结果，成功评分吞吐按两版的新增成功评分总数计算。[测速脚本](../../scripts/run_rpa_speed_benchmark.sh)

<a id="config-sources"></a>
## 配置来源与改动联动表

正式连续 A/B 和新建共享测速共用一份运行配置。改默认并发只改 `workers_per_arm`，单位是每版路数，两版总并发是该值的两倍。缓存也在同一文件中维护。确需单独配置的入口在下表记录修改位置。[离线运行配置](../../config/rpa_offline.json)

正式每次启动都从配置生成一份 `shared-index/<session>/start.json`，两版子进程读取同一份快照。正式 summary 的 `runtime_settings` 指向该文件。旧正式命令里的 `--workers-per-arm` 和旧测速脚本末尾的并发数字只作兼容。测速续跑直接从原结果目录的 `start.json` 读取并发、样本和缓存设置。[正式连续 A/B](#ab-files) · [测速脚本](../../scripts/run_rpa_speed_benchmark.sh)

配置通过共同来源传递，入口无需再比对重复选项。按本机 `AGENTS.md` 和任务需要设置前置校验。

| 要改什么 | 当前来源与需要联动的入口 |
| --- | --- |
| 默认并发 | 改 `workers_per_arm` 即可供正式连续 A/B 和新建共享测速共用。测速续跑从原快照取并发。底层测速运行器的 `shared2`、`shared16` 是可显式调用的历史诊断档位，数字为两版合计。[离线运行配置](../../config/rpa_offline.json) · [测速运行器](../../scripts/rpa_speed/benchmark.py) |
| 公共索引、Judge / Wiki 缓存 | 两个入口都通过同一共享实现为两版提供一份公共索引。改缓存看 `reuse_judge`、`reuse_judge_seal`、`reuse_knowledge`、`reuse_delivery`。测速续跑从原快照取缓存开关。[离线运行配置](../../config/rpa_offline.json) · [共享 worker](../../scripts/rpa_speed/shared_workers.py) |
| 审核与直评 | 正式 A/B 和新建共享测速共用[直评实现](../../scripts/rpa_speed/direct_score.py)，两版非空草稿直接进 Judge。共享测速可使用自己的生成内信息核对提示词副本。 |
| Digital Human 分支与独立 worker 并发 | 按 [Digital Human 调度操作](https://github.com/wq19901103wq/digital-human/blob/main/docs/ASYNC-ITERATION.md#提交和启用) 设置每个任务的题目并发。RPA 的 `workers_per_arm` 供 RPA 正式连续 A/B 和共享测速读取。 |
| C0、Judge、题集 | 按 [当前实验数据与版本](#current-experiment-data) 找来源。 |
| 历史分批入口和单补基线 | 本机 `compare.py run` 的旧分批模式每版一路，也调用直评。[历史单补基线脚本](../../scripts/resume_formal_rpa_baseline.sh)传两路，走[历史基线脚本](#baseline-files)的生成、发送审核和评分路径，使用原磁盘索引缓存。当前正式 A/B 续跑和补分使用 `compare.py` 的连续入口。 |

<a id="shared-materials"></a>
## 公共索引和 Judge / Wiki 缓存

[共享 worker](../../scripts/rpa_speed/shared_workers.py) 为两版复用一份冻结的回复示例检索索引，并把 Judge 资料快照、Wiki 扫描解析结果和交付材料缓存放在同一个共享进程。每题仍按自己的上下文检索、生成并由 Judge 评分。缓存随共享进程存在，重新拉起进程会重建内存缓存，逐题产物继续从磁盘复用。

<a id="review"></a>
## 审核与评分的调用边界

[固定草稿审核回放](../../scripts/evaluate_reply_guard.py)与微信调用同一 DH 仓库的 `src.review` 和 `prompts/review/`。回放快照记录实际使用的源码和提示词摘要。历史任务的显式提示词覆盖继续生效，旧存档用原版本回放。

[正式 A/B](#ab-files) 和[新建共享测速](../../scripts/rpa_speed/benchmark.py) 都在基线和实验两侧启用直评。非空草稿直接交给 Judge，跳过发送初审和复审。历史测速任务续跑从原目录的 `start.json` 读取 `direct_score`。

| 日志字段或配置 | 作用与当前路径 |
| --- | --- |
| `review.primary`、`review.verify` | DH 的 `review_replies` 负责发送初审和复审，用于决定草稿能否发送。历史离线日志里的 `blocked` 可能出自这两个步骤，已有非空草稿可走正式补分入口。 |
| `information_review` | [生成适配器](../../src/reply/online_lookup.py) 调用 DH 的 `review_information` 判断草稿是否误用了已知信息、重复追问或只复述了上文，可以让生成器纠正草稿。适用的题目在生成阶段保留此步骤。审核按[用户确认的边界](../INDEX.md#local-materials)（`#b01`）处理，缺记录或来源本身应放行。 |
| `worker.score` | Judge 为最终草稿产出真人／AI 判定。脚本核对 Judge 版本、配置和返回值，只把有有效判定的题记为 `scored`。 |
| `start.json`、`binding.json` | 续跑用样本、版本和原运行设置对应已保存结果，防止两版或不同评分路径的结果混用。 |

旧 16 路批次里，发送初审和复审各调用 15 次，单次耗时中位数分别约 18.6 和 24.0 秒。生成内核对发生了 18 次，单次中位约 21.2 秒，其中 15 次通过、2 次要求改稿、1 次因返回格式无效而重试。两次改稿分别涉及重复求证和换词复述。各阶段耗时按单次调用统计，批次吞吐按整段实际经过时间计算。[旧 16 路批次记录](#speed-files)

历史固定草稿另有信息核对放行、发送审核拦截的例子。两者对重复提问和复述的判据有重叠，生成内核对还会触发改稿，影响交给 Judge 的内容。[固定草稿记录](../INDEX.md#local-materials)（`#e03`）

<a id="resume"></a>
## 断点续跑与批次等待

| 场景 | 现有入口与行为 |
| --- | --- |
| 已保存的离线测速中断 | [测速脚本](../../scripts/run_rpa_speed_benchmark.sh) 的 `resume <原结果目录名>` 恢复原任务的并发、样本、缓存和直评设置。保留 `scored`、`blocked`、`silence` 结果，补缺失和失败。全量已保存时直接返回。 |
| 正式 A/B 续跑 | 本机 [compare.py](#ab-files) 的 `run --continuous` 模式。[调度实现](#ab-files)按题读取已保存的基线，有有效基线的题按候选触发条件执行或复用基线。正式进度看分段 checkpoint 和 summary。 |
| 旧发送审核导致正式配对缺分 | `compare.py run --backfill-scores` 只处理有效配对中被旧审核拦下的非空草稿。按同题、同 Judge 配置和完整有序回复复用已有评分，其余草稿直接送 Judge。评分逐条落盘，中断后用同一命令接着补。 |

<a id="coverage"></a>
## 正式对照的覆盖率与缺口

先看 `summary-*.json` 的 `status`、`totals` 和 `by_chat_type`，再通过汇总列出的 `checkpoints` 找对应分段。逐题状态在 `checkpoint-*.json` 的 `rows`，其中 `base` 和 `candidate` 记录两版结果。[正式对照产物](#results)

| 汇总字段 | 统计口径 |
| --- | --- |
| `scheduled` | 原定题数，包含已有结果、待处理和材料缺失的题。 |
| `valid_pairs` | 两版按原条件可比较的题数，包含候选独立运行的 `paired` 和按规则复用基线的 `reused`。单侧和双侧静默也算配对。 |
| `both_scored` | 两版均有 Judge 判定的配对数，是原真人／AI 指标的共同分母。各版回复或静默的组合见 `paired_outcomes`。 |

`awaiting_baseline`、`awaiting_candidate` 表示待跑，对应的 `*_error` 表示运行失败。`silence` 表示该版没有输出回复，原 Judge 无草稿可评。历史网页缺档逐题先看基线，基线可用后才记录实验版的缺档。补这类题需要恢复对话当时的网页工具结果。用当前网页会改变冻结输入。

2026-12-02 的 C0 正式对照记录共有 1000 道，运行状态为 `finished_with_gaps`。916 道有效配对，其中 677 道两版独立运行、239 道复用基线。825 道两版均有 Judge 判定，91 道至少一侧静默，其余 84 道缺历史网页结果。[千题汇总（本机）](#ab-files)

<a id="results"></a>
## 已有结果、profile 与逐题追踪

测速产物在本机 [测速目录](#speed-files)。在具体结果目录或它的 `resume-*/` 中，按问题读以下文件：

| 要看什么 | 产物 |
| --- | --- |
| 两版成功评分数、端到端耗时、每小时成功评分、每阶段耗时 | `summary.json`。续跑汇总的吞吐按本段新增成功评分计算。 |
| 生效的并发、缓存选项、索引启动和耗时 | `start.json`、`shared-index.json`、`shared-index.log`。正式连续 A/B 见 `shared-index/<session>/`。 |
| Judge 材料和 Wiki 扫描、缓存准备与复用耗时 | `judge-preparation-profile.json`。字段按当轮启用的路径记录。 |
| 单题卡在哪里、失败后重试了几次 | `base.log`、`candidate.log`，以及原目录各版的 `attempts.jsonl`、`results/` 和尝试记录中的 trace 路径。 |
| 正式千题进度及同题配对 | [本机正式对照目录](#ab-files) 的 `checkpoint-*.json` 与对应题数的 `summary-*.json`（存在时）。 |
| 旧发送审核补分 | 同目录的 `direct-scores/` 保存补分、复用评分和对应评分追踪。`pre-direct-score/` 保存补分前的 checkpoint 和汇总，逐题 checkpoint 中的 `supplemental_score` 指向补分记录。 |

<a id="arrangement-ab"></a>
2026-12-03 群聊安排漏答开发对照。候选只增加一条回复规则，优先答复正在等本人确认的时间、地点或是否参加。复用两版原草稿补齐 6 道题的评分，基线被识别为 AI 6 道，候选 5 道。第 94 题从识别翻为未识别，反向翻转 0 道。候选留在开发阶段，6 道题不足以判断稳定收益。[冻结设置](#arrangement-files) · [六题汇总](#arrangement-files) · [目标群乙 开发补充集](#arrangement-files)

已保存的 [共享 16 路端到端结果](#speed-files) 走旧审核路径，约 14 分 52 秒成功评分 15 次，即每小时约 60.5 次。草稿直评和 Wiki 交付缓存是在这批之后加入的。对应的 [两路记录](#speed-files) 无成功评分，目前没有同口径的有效提速倍率。[评分资料准备记录](#speed-files)显示，共享后 Wiki 扫描从 16 次降到 1 次，整段资料准备约从 1.47 秒降到 0.73 秒。

这些本机目录与依赖受 Git 忽略。正式评测、补跑和验证的执行规则见本机 `AGENTS.md`。

## 历史批次的本机文件

以下路径相对 RPA 根目录，只有保存了原实验材料的工作区可以读取。其余个人资料见[本机资料路径](../INDEX.md#local-materials)。

| 批次 | 目录和文件 |
| --- | --- |
| <a id="baseline-files"></a>正式基线 | `data/reply-quality-20261124/formal-rpa-baseline/` 下的 `manifest.json` 和 `run.py` |
| <a id="ab-files"></a>正式 A/B | `data/reply-quality-20261124/` 下的 `rpa-g0245-ab/spec.json` 定义实验。`rpa-g0245-formal/` 保存 `compare.py`、`continuous.py`、检查点和 `summary-1000.json` |
| <a id="speed-files"></a>共享测速 | `data/reply-quality-20261124/rpa-speed-20261201/` 下的 `dev-shared16-wiki/summary.json`、`dev-shared2-wiki/summary.json` 和 `judge-preparation-shared-records.json` |
| <a id="arrangement-files"></a>群聊安排 | `data/reply-quality-20261202/` 下的 `arrangement-ab/start.json`、`arrangement-ab/summary.json` 和 `arrangement-group_b-v3/manifest.json` |
| <a id="judge-files"></a>本人话题延续 | 提案在 `data/judge-iteration-20261204/proposal.md`。报告在 `../digital-human/instances/INSTANCE/analysis/judge-self-continuation-20261204/` 的 `training-report`、`training-report-v2`、`training-report-v3` 和 `training-report-v4` 目录中，文件名均为 `report.md` |
