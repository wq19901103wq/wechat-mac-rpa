# 案例与实验索引

更新：2026-11-20。[返回索引](README.md)。按批次区分历史材料、固定草稿测试与实际生成回放；均不等于线上已发送。私有文件仅本机可读。

<a id="e01"></a>
## E01 有本人回复的旧案例

来源：[review.json](../../../data/reply_quality/human-reply20-20261110/review.json)、[冻结对照材料](../../../data/reply_quality/human-reply20-20261110/comparison-data.json)、[本人参考及核实信息](../../../data/reply_quality/human-reply20-20261110/human-references.json)。

| 案例 ID | 观察到的差距或正常正例 | 对应条目 |
| --- | --- | --- |
| S03 操作求助 | 草稿解释生成图为何不同，本人给局部擦除再填充的方法；问题在没有解决操作 | G01 |
| S12 贷款用途 | 草稿跟末句猜杠杆，本人回应前面的用途问题；不以今天政策裁定历史事实 | G01、G02 |
| S16 优惠券不同价 | 草稿主要改述上文，本人补具体平台例子 | U06、G01 |
| S23 商量订酒店 | 草稿确认合理，但本人另给订房比价渠道；少帮助不等于应拦 | G01、B01 |
| S07 被谁怼 | 草稿追问与本人作用相近，是必要澄清正例 | U08、B02 |
| S22 聚餐提议 | 草稿合理推进安排，和本人玩笑不同也可成立；提议不是代替所有人确认 | U16、B02 |

这批共有 20 个旧案例，本轮专题展开以上 6 个；[私有回顾](../../../data/reply-quality-knowledge/HISTORICAL_CASES.md) 保留必要原话、消息 ID、旧草稿及新口径解释。已看本人答案，属于回顾诊断；旧草稿未发送，不能冒充当前线上回复或独立盲测。

<a id="e02"></a>
## E02 选例与模型比较的失败结果

以下路径均在本机 `data/reply-tone-20261117/`。摘要来自保存的评审；其中旧依据门槛被 [B04](REVIEW_BOUNDARIES.md#b04) 修正，原文件不重写。没有采用的候选不能作正式基线。

| 实验及原始评审 | 变化与结果 | 采用状态 |
| --- | --- | --- |
| [response-scale](../../../data/reply-tone-20261117/response-scale/review.json) | Top6 到 response_scale Top3；6例：0改善、4平、1退、1无效 | 拒绝 |
| [recalled-fit-live](../../../data/reply-tone-20261117/recalled-fit-live/review.json) | 原始召回、完整示例加 context_fit；6例：0改善、1平、4退、1无效 | 拒绝 |
| [recalled-wording](../../../data/reply-tone-20261117/recalled-wording/review.json) | 规范化选择器身份与说明；6例：1明确改善、1可能改善、3无明显收益、1无效 | 未采用 |
| [recalled-tail12-live](../../../data/reply-tone-20261117/recalled-tail12-live/review.json) | 选择器只看末12条，生成仍看完整上下文；6例：0改善、1退、4平或无收益、1无效 | 未采用 |
| [recalled-grouped-live](../../../data/reply-tone-20261117/recalled-grouped-live/review.json) | 完整示例分组后合并 Top3，未解互动错配 | 拒绝 |
| [recalled-thinking-live](../../../data/reply-tone-20261117/recalled-thinking-live/review.json) | 6次选择器调用全部 provider 失败，使用空示例回退 | 无有效选择结果 |
| [incoming-learned](../../../data/reply-tone-20261117/incoming-learned/review.json) | 改来话词法召回，沿用排序；7例2轻微改善、4平、1可能轻退，7条信息审查放行，示例仍错配 | 拒绝 |
| [generation-models-live](../../../data/reply-tone-20261117/generation-models-live/quality_review.json) | 同材料比较：11个有效输入，另1缺冻结输入跳过；候选各有胜负，未稳定解决互捧挤兑 | 保留原生成器 |

模型比较原记录：doubao 对原生成器 2胜、2负、6平、1同沉默；deepseek-v4 为 2胜、1负、5平、1同沉默、2不可比。调用与格式失败不能计作质量收益。

这些是小样本诊断，不是独立泛化证明。召回池和排序的贡献未被唯一分离；“旧反转目标”“缺本人身份”等仍是原因假设，不是已经证明的共同根因。重复这些同类变体没有新的证据收益。

<a id="e03"></a>
## E03 最新审核边界的固定草稿测试

来源：[known-material-guard/summary.json](../../../data/reply-tone-20261117/known-material-guard/summary.json)，顶层是列表，每项分别记录阶段、决定、耗时与发送状态。

| 测试名 | 已记录结果 | 能说明什么 |
| --- | --- | --- |
| praise-good | 信息与发送审核均放行 | 可保留顺氛围互捧 |
| praise-bad | 两级均拦 | 已知拆台例被拦 |
| media-observer | 两级均拦 | 已知旁观式点评例被拦 |
| definition-repeat | 信息审核放行，发送审核拦 | 两个阶段结论不同，不能合写 |
| unknown-operation | 旧版两级拦，新版两级放 | 不再因缺记录拦操作草稿 |
| unknown-arrangement | 新版两级放 | 不再额外要求安排逐句举证 |

该文件另有原样复读、主观追问及明确冲突的边界项。具体固定文本与出处见 [私有回顾](../../../data/reply-quality-knowledge/HISTORICAL_CASES.md#guard)。

固定草稿输入不是模型新生成。这些结果能展示审核边界，不能证明生成质量提高，也不能证明线上已实际发出。

<a id="e04"></a>
## E04 判断证据够不够

- 用户要求：有原话和定位；用户纠正优先于旧归纳。
- 本人风格：核实为手发，并对齐对象与互动；同题答案事后使用。
- 生成差距：有当时实际输入和输出；如果只见 RPA 输入，不假称看过完整 DH 请求。
- 审核结论：分别列信息核对、初审、复审；缺记录就写未确认。
- 采用与生效：采用记录、启动绑定、真实发送分别核对。当前服务状态不从历史文档推定。
- 耗时：初始化、生成、工具、审核与消息等待分开；单调用耗时不能代替全链路。

每轮新增证据按此索引追加，保留原记录、结论日期与适用范围。稳定流程见 [SOP](../REPLY_QUALITY_SOP.md)，失败教训见 [P01–P10](PITFALLS.md)。

<a id="e05"></a>
## E05 必要背景检索遗漏的历史回放

材料位于本机 `data/reply-tone-20261117/background-replay/`：冻结原始输入与原时点，保留当时可见的跨聊天原话，禁用今天的网页信息；沿用现用生成器和信息审核，只生成草稿，不发送。

- 原链路实际回放两例：一例多词查询零命中后仍回复不知道，但更早私聊已有答案；另一例查到旧讨论后不再追问人物是谁，正常承接当前吃瓜话题。
- 已确认遗漏来自名称与当前话题的字面共同匹配，原话使用不同表述；模型没有执行提示中已有的缩词重查。修复限定为零命中后的名称范围补查，不改变正常命中结果或未知主观问题的处理。
- 候选实际草稿已使用查到的跨聊天答案，回答原问题并保留原话中的计划条件；原本合理的一例复用结果。最小修复保留在工作区，相关 198 项测试通过。
- 原结果在 `current/`，检索前后原文在 `fallback-retrieval.json`；候选草稿、来源快照及绑定在 `candidate/`。具体回复、验证和采用状态见 [私有报告](../../../data/reply-tone-20261117/background-replay/REPORT.md)。

这是已知旧例的针对性诊断，不是独立泛化评测或 C0/Judge 正式晋级。未改变模型及生产指针，线上加载状态须另查。

<a id="e06"></a>
## E06 场景参考传入生成与连续套话修正

材料位于本机 `data/reply-quality-20261119/completion/`，见 [补齐交付报告](../../../data/reply-quality-20261119/completion/REPORT.md)。本人场景示例共 22 类、37 组，历史手发和用户示范分开标注；历史原话限定对应群及可用时间。

- 连续套话的实际日志中已有本人上句，原审核仍将同话题的新消息当成复用旧句式的理由。修正信息准备、生成及审核中的同一判断：只换动词或对象且没有新交流作用时应改写。不是关键词禁令，也不因缺依据拦截。
- 固定草稿 4 例、两个阶段共 8 项符合预期：重复套话退回，已有原样接龙、新的直接提问和夸张自谦保留。发送检查使用已核实风格材料，原事故完整生成输入未保存，不能称完整历史重放。
- 两条构造的群聊输入，均选中对应互动场景，实际完整生成输入包含匹配的本人示例并产出合理草稿。原 DH Top-3 仍有弱相关或错配内容；场景库作为额外参考接入，未修改原排序器。
- 线上查询和场景集成相关测试 104 项通过。本机配置已开启场景库；后续新进程于 14:19:24 初始化完成，但截图阶段失败，未进入生成，随后已停止，未形成新版线上生成样本。必要背景的实际使用复用 [E05](#e05)，不重复跑已完成案例。

初次两条新草稿没有配对基线，后续已复用候选补齐对照，详见 [E07](#e07)。局部套话修正的边界和场景参考实际传入均有记录，不能直接推出总体语气提升。没有变更生成模型或生产版本指针。

<a id="e07"></a>
## E07 场景覆盖、实际传入与配对质量

材料位于本机 `data/reply-quality-20261119/completion/`：[覆盖快照](../../../data/reply-quality-20261119/completion/scene-coverage.json)、[配对报告](../../../data/reply-quality-20261119/completion/paired-generation/REPORT.md)、[配对计数与来源哈希](../../../data/reply-quality-20261119/completion/paired-generation/summary.json)。私人原文及逐例评审仅保留在被 Git 忽略的数据目录。

- 覆盖：同一群半天 65 轮处理中，17 轮（26.2%）明确属于库内类别，15 轮边界、33 轮无明确匹配；其中 3 轮的具体示例仍偏远。轮次不是独立对话，类别适用不是示例匹配。
- 线上：全部 66 轮历史生成使用旧配置，没有加载场景库。新进程未进入生成，新版线上触发率及真实回复效果未知，不能记作“传入后 0/66 命中”。
- 离线：10 条定向历史群聊及 2 条构造群聊，12/12 选中场景且完整生成消息含具体示例，共涉及 9/22 类。另 1 条私聊未匹配，复用原输出，不计作收益。这不是线上触发率。
- 配对仅增减生成中的场景参考，固定其他生成消息与参数；信息准备和已得到的工具结果也冻结。比较初次生成，候选信息审核另列；没有基线完整发送审核或真实发送。
- 人工回顾的 12 条群聊：1 条相对改善、2 条轻微退步、6 条大致持平、1 条有得有失、1 条同沉默、1 条难判断。改善来自更贴合认真语境，退步包括重复前话和回避直接问题；少字、沉默、审核放行都不自动算提升。
- 原 Top-3 与额外场景示例都仍存在互动错配；宽泛接梗类别反复提供同一条不同互动的示例，同一朋友参考也未稳定落实。仅有类别标签不足以证明选例正确。

这批是已知材料的定向、非盲诊断，整体净收益尚未证实，不是正式 C0/Judge 晋级或上线效果证明。原始结果保留，收尾只增加派生报告与索引，没有重采样、修改模型或操作服务。已有背景补查及连续套话修正的独立证据继续按 E05/E06 使用。

<a id="e08"></a>
## E08 完整提示冲突修正与新旧规则结合

材料位于本机 `data/reply-quality-20261119/rule-merge/`：[逐例报告](../../../data/reply-quality-20261119/rule-merge/REPORT.md)、[机读评审](../../../data/reply-quality-20261119/rule-merge/review.json)、[运行快照](../../../data/reply-quality-20261119/rule-merge/manifest.json)、[请求审计](../../../data/reply-quality-20261119/rule-merge/audit.json)、[静态核验](../../../data/reply-quality-20261119/rule-merge/verification.json)。真实原文、示例和请求仅存本机私有目录。

- 完整提示仍残留缺记录即禁拟写状态、经历与安排，以及绝对禁止新笑点、借用贴题示例笑点的旧限制。线上合并在指令分区内消除这些冲突，保留人物、身份、时间、条件及合理互动规则；聊天和具体示例逐字保留。
- 比较复用已有场景参考的旧臂，固定输入、普通 few-shot、场景、信息准备和工具结果，只调整线上指令。11条历史输入的旧新真实 builder 请求均与冻结材料一致；另2条构造输入只核对结构。不是再次比较有无场景库。
- 13条有效初次草稿：3条改善、2条轻微退步、3条大致持平、1条有得有失、4条难判断。其中历史11条为3改善、2轻退、1平、1有得有失、4难判断；构造2条均持平。部分输入属于同一连续话题，不能当13个独立对话。
- 普通参考12条有3例、1条只有2例；12条群聊带场景，1条私聊未带。宽泛接梗类别仍反复提供不同互动的例子；也有贴题追问示例已传入，最终生成却只给泛泛感叹。“传入、贴题、参考、最终更好”应分别判断。
- 可以结合新旧规则，但本批未证明整体净质量提升。保留用户要求的纠错，不恢复缺依据门槛；正常发挥、判断、短句和合理追问不因缺来源判退。

这是定向、非盲的历史诊断，旧输出复用且 provider 可能漂移，没有完整发送审核或实际发送。此前相关232项测试已通过，本次静态证据核验通过；本次只补派生报告与索引，没有重采样、重启服务、切模型或改变生产指针，不能声称线上已加载。对应教训见 [P10](PITFALLS.md#p10)。

<a id="e09"></a>
## E09 具体选例对照与本人资料错用修复

两部分独立记录，不能混算收益：

- [选例对照报告](../../../data/reply-quality-20261119/example-selection/REPORT.md)：13条输入中1条输入未变复用，11条产生新草稿，1条结构错误没有新结果，原运行记录仍为 `completed=false`。固定原 Top-3、模型、生成指令、准备摘要及工具，只调整额外场景的具体示例；没有证明整体稳定改善。对“示例更贴切但初稿退步”的一例按用户要求补试两次，分别继续改写和恢复原样复读，属于输出波动，不包装成稳定收益。
- [资料修复报告](../../../data/reply-quality-20261120/self-profile/REPORT.md)：两臂共用的准备摘要把旧机器人否认当作本人资料；本人明确补充未进入相应背景，不能归因于示例好坏。新增可选私有本人资料，按本人身份、原始聊天、类型及补入时间隔离，准备、生成与审核保留来源和时效；未恢复缺依据门槛。相关240项测试通过。

资料修后只做了一次当前时点的冻结上下文草稿诊断：准备识别了旧消息的机器人来源，草稿直接回答正确单位，信息核对引用了本人补充；附带接梗仍未证明更像本人。诊断沿用原 Top-3 和旧工具结果，显式更新来话时点并加入资料及当前提示；不是原时点历史重放、完整 worker 端到端验证或单变量 few-shot 比较，没有发送审核或真实发送。本次未重启，活跃旧 worker 尚未加载资料修复，不能声称线上已生效。

后续已授权在线加载，但截至2026-11-20 02:05仍未完成：工具无法控制原终端，独立启动宿主虽通过权限预检和微信自动化检查，实际两种截图均失败，根因未知。为保留现有运行未停旧进程，需在原终端重启后核对新 worker 的资料绑定；详见私有[部署记录](../../../data/reply-quality-20261120/self-profile/deployment-status.json)。这不改变示例比较“尚未证明稳定改善”的结论。

<a id="e10"></a>
## E10 反复续梗诊断与示例来源过滤边界

材料位于本机 `data/reply-quality-20261120/old-joke/`：[私有报告](../../../data/reply-quality-20261120/old-joke/REPORT.md)、[运行绑定](../../../data/reply-quality-20261120/old-joke/manifest.json)。聊天原文、完整请求和逐例输出只保留在被 Git 忽略的私有目录。

- 5 条定向历史输入，通过当前路径重建信息准备和 Top-3，冻结首次生成请求；两臂只增减一条不自动接续本人旧梗的生成指令，共用普通示例、场景参考和已得到的工具结果。
- 目标坏例未复现；原样复读与朋友主动续梗正常保留，候选仍有套话，未证明明确净改善，因此未采用候选提示。不追加重采样，不声称已修复或线上改善。
- 主示例库会按确认发送记录匹配机器人消息，并排除关联示例；额外场景库仅核验来源标签、聊天范围和可用时间，尚无同样的动态发送记录比对。过滤存在边界，但没有证明具体场景示例受 AI 污染。
- 本次重建请求中的目标旧梗只出现在已标注机器人代发的聊天上文，三个普通示例都没有；原事故缺完整生成请求，首次来源仍未知。聊天上文可用于理解互动，不能将机器人旧话当成本人手写风格。
- 冻结的实际生成请求明确要求参考本人示例的措辞、语气、停顿和接法，并要求简单接话不扩写成另一笑点；不能将问题归为没有模仿指令。原事故的信息核对与发送审核均明确认可了回扣旧机器人用语，说明审核放过了这种续写；这不证明审核诱导了首次用词，也不证明新增限制已有收益。详细指令与逐层记录见私有报告。

这批是非盲小样本诊断，不是原事故精确重放、完整审核或正式晋级。本轮没有修改生产代码、实际提示或版本指针，没有操作服务和发送消息。

<a id="e11"></a>
## E11 旧机器人历史角色标记的对照边界

材料位于本机 `data/reply-quality-20261120/bot-role/`：[私有报告](../../../data/reply-quality-20261120/bot-role/REPORT.md)、[机读评审](../../../data/reply-quality-20261120/bot-role/review.json)、[运行绑定](../../../data/reply-quality-20261120/bot-role/manifest.json)、[静态核验](../../../data/reply-quality-20261120/bot-role/verification.json)。原文和完整请求只保留在私有目录。

- 复用 E10 的五例冻结基线，只将聊天结构中已确认机器人消息的“本人”角色改标为历史自动回复。原文、顺序、Top-3、场景参考、工具结果和其他提示均不变，反向恢复与原请求全量相等。
- 4 例无明确改善，1 例缺少回复字段，构成输出结构退步。候选仍主动补收尾或另造笑点；没有证明更像本人，因此不采用、不追加重采样。
- 朋友主动接梗、虚构玩笑和互捧按用户允许范围评审，不因缺依据判错；短回复不自动算收益。角色来源分清不等于语气学会，提示中已有模仿要求也不等于实际效果达标。
- 首次资源锁失败发生在 HTTP 前，已保留失败记录；经正常审批执行的五例均成功完成。逻辑调用数与底层 HTTP attempt 数分开，不将前者冒充后者。

这批是定向、非盲的小样本诊断，基线复用较早调用，无固定 seed；不是原事故精确重放、发送审核、线上效果或正式晋级。本次没有修改生产代码、提示、配置或服务，机器人保持停机。自然接话、不强求幽默的要求见 [U05](USER_REQUIREMENTS.md#u05)。

后续用户明确否定其中一例：将默认常识写成总结式笑点、再加点评，不像本人。另附[用户反馈评审](../../../data/reply-quality-20261120/bot-role/user-feedback-review.json)，保留原始结果；减少总结、常识复述和反复续梗的要求见 [U06](USER_REQUIREMENTS.md#u06)。这不是新生成或新增独立样本。

<a id="e12"></a>
## E12 聊天搜索中的旧机器人回复来源遗漏

材料位于本机 `data/reply-quality-20261120/history-source/`：[私有报告](../../../data/reply-quality-20261120/history-source/REPORT.md)、[真实匹配器核验](../../../data/reply-quality-20261120/history-source/verification.json)、[生成质量评审](../../../data/reply-quality-20261120/history-source/generation-review.json)、[生成材料核验](../../../data/reply-quality-20261120/history-source/generation-verification.json)。原文、发送证据和冻结查询只保留在私有目录。

- 主聊天上下文已有机器人来源标记，但聊天搜索支路未接发送来源索引。修复从 worker 传入既有索引及聊天映射，搜索按完整原文标注后再截断；重叠片段共享标记，无索引时兼容原结果。
- 冻结查询和原时点，直接使用 DH 真实匹配器及实际发送台账：两条漏标旧自动回复得到来源标记，另三条未标。去掉新增来源字段后，与冻结基线全量一致。
- 同文异人、异聊天、超时、一条发送只匹配一条消息、重叠片段、长文截断及索引原地更新可见等边界核验通过；相关 297 项测试通过。匹配仍沿用现有聊天、同文和时间窗策略，不能据此宣称绝无误标，也不能将未标记历史自动视作本人手发。
- 原结构核验零模型调用。后续复用五例冻结基线，只给最后信息准备中的搜索结果补来源字段；系统提示、Top-3、场景参考、准备摘要、聊天原文和其他工具结果不变。两例输入变化后真实生成，三例输入未变完整复用，不计收益。
- 两例新生成中，一例正常原样复读保留、持平；一例直接接住当前问题、少续一段套话，属于局部表达改善，未证明稳定像本人。部分准备摘要仍将旧自动回复称作本人，Top-3 也未更新；此次只测生成阶段，不宣称完整链路来源混淆已消除。
- 两次首次资源锁失败均在 HTTP 前，保留失败记录；成功生成共两次逻辑调用、两次 HTTP adapter entry，后者不等同于服务端接收证明。静态核验通过且未新增请求；旧基线无固定 seed，单次变化不能唯一归因或证明稳定收益。
- [E10](#e10) 的追加提示与 [E11](#e11) 的角色标签方向均结束，不采用、不补请求；两方向共用同五例。没有修改模型、生产指针或语气提示，没有发送消息或启动机器人。

修复保留在工作区，未上线，机器人保持停机。不能将来源接线的测试通过当作自然接话已经达标。

### 后续：准备摘要再次混淆来源

复用同一批保存请求，确认聊天原文已带机器人来源标记，信息准备的自由摘要仍将其中旧话归为本人表达。该摘要随后进入生成、信息核对，并通过生成请求传到发送审核；搜索补标没有封住这个入口。

- 继续信息准备阶段的查询和场景选例，但自由摘要只保留在适配器状态供排查，不再注入生成和信息核对，因而也不再随生成请求传给发送审核。原始聊天及来源、工具结果、跨轮查询承接、本人及人物资料和场景参考继续保留。
- 三个新增回归例分别覆盖当前聊天、当轮搜索和跨轮查询中的旧机器人原话；修复前三例均因错误摘要进入生成而失败。修复后相关 **300 项测试通过**，覆盖摘要不再注入、原始材料及来源保留、原样复读不增减字。
- [修复记录](../../../data/reply-quality-20261120/history-source/preparation-attribution-fix.json) 与 [测试结果](../../../data/reply-quality-20261120/history-source/preparation-attribution-tests.xml) 保留输入与实现哈希。本次新增模型请求为零，只证明输入传递边界修正，未证明实际语气稳定改善；此前两例生成不计作这次摘要修复的收益。

修复仍仅在离线工作区，本次未启动机器人或发送消息。

### 后续五例生成与实际提示审计

上述输入边界测试后已补做五例生成，详见[逐例评审](../../../data/reply-quality-20261120/history-source/preparation-free/review.json)、[提示审计](../../../data/reply-quality-20261120/history-source/preparation-free/prompt-audit.json)与[材料核验](../../../data/reply-quality-20261120/history-source/preparation-free/verification.json)。基线为本节前阶段同名生成的候选，仅移除自由准备摘要并替换配套说明，其他输入与调用参数固定。

- 1 例局部改善、2 例退步、2 例无明显改善，未证明整体更像本人或稳定减少总结、常识复述和反复续梗。允许发挥、互捧及正常原样复读，不恢复依据门槛。
- 实际提示已有模仿本人、接住就停、少总结要求；仍观察到机器人旧话被误当作本人手发，以及规则写对却未遵守。账号身份与风格来源的说明范围是待验证疑点，不宣称唯一根因。
- 部分 Top-3 与当前互动错配；另有场景参考确实传入。示例数量、场景命中均不能代替逐题相关性与最终回复检查。本轮未改示例，不将退步归因为示例变更。
- 原模板与线上替换后的实际请求不同；诊断须查拼装结果。删除摘要同时丢失部分正确互动判断，输入边界修正不等于生成净收益。
- 五次成功逻辑调用及五次 HTTP adapter entry，另有一次 HTTP 前资源锁失败；静态核验通过且未新增请求。五例非盲、旧基线无固定 seed，仅生成阶段，不作完整链路或线上改善证明。

本次效果判断收尾，未见效的追加提示和角色标签尝试结束。没有上线、发送或启动机器人，保持停机。

<a id="e13"></a>
## E13 群聊 Gen 迭代与错例

<a id="scenario-skills-effect"></a>
2026-12-20 接话场景 skill v2 覆盖率与回复效果（本机）。9 个按互动类型拆分的候选 skill（收入互捧/盈亏降温/陪跌/买卖点/求职/下班/买房/关心/生活开销）通过内存 manifest 叠加到现行 C0。覆盖率：线上 500 抽样首位路由命中 105（21.0%，v0 21.6%、v2 18.6%）；237 题人工标注路由集目标命中原 156/206（75.7%，v1 56.8%）；d-0018 dev_pool 1,000 题命中 149（14.9%）。回复效果：同模型两臂配对出稿，dev 策略触发题抽 120 题，两臂均出稿 61 题，候选胜 33、基线胜 28（54.1%，净 +5，符号检验 p=0.61）；实际注入候选 skill 94/120，空稿 59 题中 56 题为模型合法不回复、3 题为 private 超时；真人 > 基线 68/70（校准通过）。未达预注册 E1 保留门槛（路由同输入不稳定、空稿口径含合法不回复），证据不足以证明回复更像本人；候选规则留在未合入分支，不改现用 `skills/`。[预注册](../../../data/skills/reply-scenario-skills/effect_plan.md) · [复盘（本机）](../../../data/skills/reply-scenario-skills/effect_review.md)

<a id="scenario-skills-expansion"></a>
2026-12-20 接话场景扩展：线上场景调研与 4 个新 skill 路由评估（本机）。对线上 500 抽样中未命中 9 个候选的 395 条做场景分类：roast_banter 96、life_daily_chat 77、market_move_banter 67、ai_bot_persona 36、share_news_opinion 35、personal_gossip 20、red_packet_treat 17 等（reply_worthy True 341）。对无基线承接的四类新写 market_move_banter、ai_bot_persona、personal_gossip、red_packet_treat 候选 skill；全部为候选规则，真实样例留在本机 `data/`。13 skill 路由覆盖率 184/500（36.8%，9 skill 105/500=21.0%）；新 skill 命中 100 条中 82 条来自原非候选（75 条与场景标注一致），18 条由原 9 skill 改道；原 9 skill 命中 105→84（15 条落回基线/空路由）。grade3 237 题人工标注路由集两次运行 153/206（74.3%）、159/206（77.2%），对比 9 skill 156/206（75.7%），差异在路由器同输入不稳定噪声内。4 个新 skill 各 2 题真实生成器注入烟测：8/8 出现 `<active_skill>`，7/8 出稿、1 条显式不回复（未做配对回复效果评估）。新规则加入未合入分支 `feat/scenario-reply-skills`；未做回复效果实验，不合并生产 `skills/`。[复盘（本机）](../../../data/skills/reply-scenario-skills/expansion_review.md)

<a id="scenario-skills-effect-new"></a>
2026-12-20 4 个新接话场景 skill 回复效果配对实验（本机）。预注册 [new_skills_plan.md](../../../data/skills/reply-scenario-skills/new_skills_plan.md)（含看到任何质量分前登记的扩展题池修订）。两臂同用 `deepseek-v4-flash`：基线 = 10 原 skill + 9 候选（19 条 manifest，自然路由），候选 = 23 条 manifest 并强制注入命中目标新 skill。主池 d-0018 dev_pool 1,000 题首位命中新 skill 19 题（1.9%：personal_gossip 10、red_packet_treat 4、market_move_banter 4、ai_bot_persona 1），注入 19/19、`<active_skill>` 19/19、技术失败 0；两臂均出稿 9 题，候选胜 1、基线胜 8（11.1%，净 −7，双侧符号检验 p=0.039，方向为基线胜）；真人 > 基线 8/9。扩展池 `gen_optimization` 1,000 题（未封存）命中 24 题（2.4%：red_packet_treat 11、market_move_banter 11、personal_gossip 2），注入 24/24，两臂均出稿 16 题，候选胜 8、基线胜 8（50.0%，p=1.0）；真人 > 基线 18/18。预注册 E2 两池均不成立 → 4 个新 skill 不合入 `skills/`，留在候选分支 `feat/scenario-reply-skills`；逐 skill 合并配对 personal_gossip 1/5、red_packet_treat 4/9 为负，market_move_banter 3/2、ai_bot_persona 1/0 证据不足。[复盘（本机）](../../../data/skills/reply-scenario-skills/new_skills_review.md)

<a id="scenario-skills-online-small"></a>
2026-12-20 4 个新接话场景 skill 线上小样本配对验证（本机）。预注册 [online_small_plan.md](../../../data/skills/reply-scenario-skills/online_small_plan.md)。线上 500 抽样先剔除与 4 个新 skill 样例精确匹配的 29 题，再按档位每个新 skill 抽 5 题共 20 题（17 题带 human_reply：实为来话后 ≤600s 下一条 `自己` 消息，不是核实的本人回复；其中 400、430、341 对得上 confirmed bot 发送记录，011、400、454 非回该来话）；两臂同用 `deepseek-v4-flash`：基线 = 10 原 skill + 9 候选（19 条 manifest，自然路由），候选 = 23 条 manifest 并强制注入对应新 skill。注入 20/20、`<active_skill>` 20/20、技术失败 0；两臂均出稿 11 题，候选胜 6、基线胜 5（54.5%，净 +1，双侧符号检验 p=1.0）；仅候选出稿 4 题、仅基线出稿 1 题、两臂均空 4 题。judgejev 2B 校准未过（human_reply > 基线 7/12 = 58.3% < 60%，参照非核实真人回复），分数只作参考；AI 作者逐条人工对照（非盲、非本人参照）配对题候选 3、基线 5、相当 3。预注册 E2 方向为正但不显著、E3 不通过 → 证据不足，不推全；4 个新 skill 保留在候选分支 `feat/scenario-reply-skills`，不合入 `skills/`。[复盘（本机）](../../../data/skills/reply-scenario-skills/online_small_review.md)

<a id="scenario-skills-historical-replies"></a>
2026-12-20 3 个新接话场景 skill 样例与规则改用历史真实回复（本机）。核实原 4 个新 skill 的样例与 `rules_plus/<name>/SKILL.md` behavior_delta 括注来自 `online_sample_annot.json` 的 `human_reply`（线上 AI 时期）。改从 `fewshot_pool.jsonl` 取 `source_provenance=before_automation_cutoff` 且 2026 年以前的行（95,835 行；2026 年的 4,972 行核实混有 AI 回复，排除；`explicit_human_marker` 560 行全为 2026 线上扩展，未用）。关键词搜索（[脚本](../../../data/skills/reply-scenario-skills/historical_replies_search.py)、[结果](../../../data/skills/reply-scenario-skills/historical_replies_search.json)）：market_move_banter 410（共同富裕群 25）、red_packet_treat 201（3）、personal_gossip 897（6）有可用历史真实回复，重写 3 个样例文件（8/10/10 例）与 3 个 `rules_plus` SKILL.md 的 behavior_delta 与接话要点（路由只读 `<summary>`，description/summary/include/exclude 未动），同步候选分支 `feat/scenario-reply-skills`（77cca1e）；ai_bot_persona 仅 1 条无关命中（芊小微、狗AI 均 0），无历史真实回复，按用户「如果没有历史真实回复 可以先不作答」不改。本轮只改样例与规则文本，未重跑覆盖率与配对实验；候选状态不变，仍未合入生产 `skills/`。[复盘（本机）](../../../data/skills/reply-scenario-skills/historical_replies_review.md)

<a id="scenario-skills-online-small2"></a>
2026-12-20 被叫 AI 场景改不回复 + 3 个历史真实回复版接话场景 skill 线上小样本配对复测（本机）。ai_bot_persona：旧规则与例句撤掉（本机移入 `withdrawn/`），`rules_plus/ai_bot_persona/SKILL.md` 改为本轮不回复（replies 空数组，显式覆盖回应要求）；烟测上一轮 5 题连续两次 5/5 空、无技术失败、`<active_skill>` 5/5（第一版措辞 idx5 仍出 2 条）；候选分支 `feat/scenario-reply-skills` 同步（1cd1659）。3 个已换历史真实回复的 skill（market_move_banter / red_packet_treat / personal_gossip）预注册 [online_small2_plan.md](../../../data/skills/reply-scenario-skills/online_small2_plan.md)：线上 500 抽样剔除样例精确匹配 0 题后每 skill 抽 5 题共 15 题（全部档位 0：带 human_reply 且场景标注一致）；两臂同 `deepseek-v4-flash`，基线 = 19 条 manifest 自然路由，候选 = 22 条 manifest 强制注入目标 skill；注入 15/15、`<active_skill>` 15/15、技术失败 0；两臂均出稿 12 题、两臂均空 2 题（237、213）、仅基线空 1 题（001）；基线臂自然路由 group_banter 13、trade_timing_banter 1、loss_commiseration 1。本轮不跑 judgejev、不做 AI 风格判断，15 题原始案例（含上下文，human_reply 非核实本人）整批交用户本人判断是否更像本人；未改生产 `skills/` 与 config。[原始案例（本机）](../../../data/skills/reply-scenario-skills/online_small2_cases.md) · [复盘（本机）](../../../data/skills/reply-scenario-skills/online_small2_review.md)

<a id="scenario-skills-confirmed-human"></a>
2026-12-20 3 个接话场景 skill 按 2026-04 前确定真人语料重写 + 确定真人参照两臂小样本对照（本机）。用户指出上一轮 `human_reply`（线上 500 抽样的下一条自己消息）非真人、skill 也不对，口径「2026年4月之前的确定都是真人」。确定真人 = fewshot_pool 中 `source_provenance=before_automation_cutoff` 且时间戳早于 2026-04-01 00:00 +08:00（99,016 行；`explicit_human_marker` 560 行未用）；关键词命中 market_move_banter 427、red_packet_treat 211、personal_gossip 924、ai_bot_persona 1（噪声，维持不回复）。重写 3 个样例文件（17/18/15 例）与 3 个 `rules_plus` SKILL.md 的 behavior_delta/接话要点（路由 description/summary/include/exclude 未动；personal_gossip 删单身期旧答，改已结婚 2025 国庆泰州、不准备生娃），候选分支 `feat/scenario-reply-skills` 同步（05dbdd3）。预注册 [confirmed_human_small_plan.md](../../../data/skills/reply-scenario-skills/confirmed_human_small_plan.md)：确定真人行机械过滤 + 样例泄漏剔除得候选 355/174/837，SkillRouter（23 条 manifest）只路由 2025+ 优先档 264 行，路由首位命中 25/5/18，每 skill 抽 5 题共 15 题（全部优先档，seed 20261220）；两臂同 `deepseek-v4-flash`，基线 19 manifest 自然路由（casual_chat 9、group_banter 4、receiving_share 1、cooling_profit_guess 1），候选 22 manifest 强制目标 skill；注入 15/15、`<active_skill>` 15/15、技术失败 0；两臂均出稿 14、仅基线空 1（chs_010）。15 题原始案例（确定真人回复 = 2026-04-01 前 fewshot_pool `reply` 原样）整批交用户本人判断。用户随后要求「你用2b jev先判断下哪个更像呢」：用 C135 独立版 judgejev 2B（`jev-2b-standalone/judge.py`，本机无外部特征；正式 judgejev 需外部 Luna 共享特征未运行）对同上下文打分 human/base/cand 三稿，14 题配对候选 10 胜、基线 4 胜、0 平，候选−基线均差 +7.73（分 skill market_move_banter 3–2、red_packet_treat 3–1 另 chs_010 仅候选出稿、personal_gossip 4–1；基线胜 chs_004/005/006/011）；确定真人参照 15/15 高于两臂；chs_010 基线空稿无法打分（候选单稿 −30.90，单稿绝对分未校准）。只记 2B judgejev 分数，不做 AI 风格判断，最终仍由用户本人看原始案例判断；按用户选择卡要求整理 15 题并排对照页（上下文/确定真人原话/基线稿/候选稿/2B 判定）并以签名链接发给本人，待本人拍板三场景是否推上线；用户看对照页后判断「实际不太行」（2026-12-20），三场景未推上线；未改生产 `skills/` 与 config。[原始案例（本机）](../../../data/skills/reply-scenario-skills/confirmed_human_small_cases.md) · [15 题并排对照页（本机）](../../../data/skills/reply-scenario-skills/confirmed_human_small_compare.md) · [2B judgejev 逐题分（本机）](../../../data/skills/reply-scenario-skills/confirmed_human_small_jev.json) · [复盘（本机）](../../../data/skills/reply-scenario-skills/confirmed_human_small_review.md)

<a id="initiative-decisions"></a>
### 主动接话的方向与结论

按问题查最近的决定。找到原话、原话有用、草稿用得合适和线上效果分开验证。[维护规则](../RPA_OFFLINE_EXPERIMENTS.md#iteration-records)

| 方向与证据 | 当前结论 | 什么时候值得再试 |
| --- | --- | --- |
| [真人接话](#scenario-initiative-c158) · [11 类覆盖](#scenario-skills-routing) · [起草 Skill](#draft-condition-c165) · [共同回查](#initiative-c170) | 3 份草案另选中的 22 批里，4 批改稿都已有更早的群消息。未证明增加来源就能改好。 | 保留原 11 类和 3 份草案的独立口径。接法是否真正改变，须结合整稿判断。 |
| [个人 Wiki](#initiative-c160) · [近况提取](#recent-wiki-c159) · [来源复查](#source-coverage-c167) · [材料核对](#initiative-c170) | 这批资料能按消息编号定位到 1 条属性，无法证明当时起草用过它。 | 能按当时、归属和受众核验，再和原查询比较。 |
| [同群本人原话](#same-group-c161) · [扩大时间窗](#source-coverage-c167) | 前轮唯一正确补充是直接提问。本轮延长到可查历史，仍未找到能支撑四个具体经历的同群原话。 | 优先检查能从真实记录定位到原话的题，单测有材料却没接住的原因。 |
| [召回池与排序](#fewshot-skill-c162) · [第三例](#fewshot-third-c163) · [加提示后换例](#draft-condition-c165) · [按用途换例](#initiative-c170) | 5 道换例中 3 道换入连发示范，整稿合适两评均从 4 到 3。 | 暂停按用途换第三例。保留现用排序，不用连发条数训练。 |
| [模型与审核](#initiative-c160) · [公开资料到草稿](#public-evidence-c166) · [已有信息](#existing-information-c168) · [口语](#faithful-edit-c169) · [带例出稿](#initiative-c170) | 加用途后更常提及旧事，7 道主动机会两评均未给整稿胜票。 | 暂停把用途判断直接写进提示。只有信息能帮到当前话头且整稿改善才考虑采用。没有证据归因于审核。 |
| [身份与机器人旧话](#group-recall-c164) · [链路核验](#source-coverage-c167) | 群能绑定，默认截图路径缺少逐条原始身份。缺标签也不证明本人手发。 | 有唯一原始消息、账号、发送和撤回证据后再试。 |
| [近期、同人、同话题](#group-recall-c164) · [真实目标](#public-evidence-c166) | 近期上文值得保留。只按关键词追查，可能跟到已结束的话题或误解玩笑。 | 保留已确认的来话和必要前文，分开测试追问、玩笑及换话题。 |
| [同圈子](#group-recall-c164) | 仍只有成员交集，保持群隔离。 | 有独立的圈子归属依据和分享范围，再测跨群价值。 |
| [网页搜索与浏览](#public-lookup-c164) · [岗位与消息核验](#public-evidence-c166) | 历史查证需求集中在事件和背景。限定的机构来源可用，通用搜索未恢复。 | 用留有当时回执的新主题检验来源选择，不能用今天网页给过去补答。 |
| [行情、天气、交通](#public-lookup-c164) · [表达试验](#public-evidence-c166) | 提醒保留限定后，模拟草稿区分了预报最高温。行情交易时段补丁未交付。旧公告不能说明当前交通。 | 交易时段、停市、换日和异常分别核验。交通等有时标的状态源。 |

<a id="initiative-c170"></a>
### 2026-12-21 · C170、C171 · 同一批来话验证用途提示和历史第三例

按用户要求收敛，限原方向两项开发试点。先查资料能否拿到，再固定资料测出稿。复用 C168 全部 12 段真实群聊，新增 12 段不同开发来话，共 14 个群。原题、新题各自出稿前独立判断，合计 7 道主动机会、1 道直接问、10 道宜略、6 道分歧或存疑。两位 Sol 匿名评整稿、语气、是否有用，另一次独立核对事实。均不提供本题真人回复。

**既有方向的共同证据**

- 对齐 369 批历史线上来话。11 类离线路由命中 114 批，另 3 份草案在未命中里选出 22 批，余下 233 批。28 批曾发起网页查询，分别落入 11、1、16 批。3 份草案的 4 次改稿均已有更早群消息，均未发起网页查询。触发、改稿和改善分开计。未重试通用搜索或行情，仍缺当时有效回执。
- 新增题从熟悉群同账号历史中选材料。12 条里 6 条在 7 天内，按该窗最近 20 条本人文字能找到 4 条。新增 4 道主动机会分别排在近 30 天的第 1、136、42、42 位，仅第 1 位在短窗前 20。核对 s-0006 的原消息编号，1 条有属性记录，未在相应历史起草请求看到该属性原文。不能据此排除同义内容。候选经人工预选，不估计自然召回率。同圈未跨群，未用昵称替代账号。
- 对齐 C163、C165 当时都可换例的 11 题。其中 8 道机会，无补条件提示时两评正确补充均 1→0，有提示时均 0→1。评审轮次不同，不能当成稳定的交互收益。

**两项试点**

沿用 g-0243 本人及群聊规则、当时选例顺序和强制出稿。截短去标识上文与示例，71 个原示例位置中统一去掉 3 个材料重合、2 个隐私位置。未恢复完整工具上下文。火山 DeepSeek V4.1 Flash 温度 0。核对 [两个离线改动](../../../scripts/experiments/initiative_pilot.py) 与实际请求逐字一致。复用 12 次旧用途判断，新请求 78 个有效返回，另 1 次截断后原样重试。

1. **C170** 保持原资料和示例不变，仅增加 [C168](#existing-information-c168) 的用途提示。24 对均送达、稿件均改变。提及 2→12，准确自然用好分别 1→6、2→7。整稿分别 5 胜 15 负 4 平、4 胜 15 负 5 平。新增题分别 3 胜 6 负 3 平、2 胜 8 负 2 平。7 道主动机会中 6 道标为使用，6 道提及，两评用好分别 0→2、0→4，整稿均 0 胜 6 负 1 平。10 道宜略有 5 道被建议提，1 道实际提及，两评均更偏好原稿。
2. **C171** 保持用途稿其他内容不变，按材料用途重选第三例。13 道有可用备选，5 道实际替换，19 道沿用。7 道主动机会中 4 道可选、3 道换例，两评用好从 2→1、4→2。全部换例的 5 道里，整稿分别 1 胜 2 负 2 平、0 胜 1 负 4 平。选例有效请求耗时中位数 12.82 秒。未见直接移用示例特有事实，有把当前群友经历写成本人经历的风险。

两项均未达到预设条件。保留现用版。没有更动模型、思考深度、审核或线上服务。样本有选择偏差，结论限开发首稿，不能和 C158 群私混合行为样本相减，未跑正式 Judge 或固定验收。

[本机预设](../../../data/skills/reply-scenario-skills/history_v17/plan.md) · [复盘](../../../data/skills/reply-scenario-skills/history_v17/review.md) · [逐题得失](../../../data/skills/reply-scenario-skills/history_v17/cases.md) · [个人案例页](../../../data/skills/reply-scenario-skills/history_v17/coverage.html) · [用户要求](../../../data/reply-quality-knowledge/USER_SOURCES.md#c170)

<a id="faithful-edit-c169"></a>
### 2026-12-21 · C169 · 已经写进草稿的旧事，改口语后还说得清吗

复用 [C168](#existing-information-c168) 全部 12 段真实群聊的用途标记稿。固定上文和原稿，编辑只看这两项，不重新选材。火山 DeepSeek V4.1 Flash，温度 0。两轮各 11 个非空请求均核对实际送达，无重试。空稿沿用。两名 Sol 对照 8 段其他题的早期手发样例，独立乱序盲评整稿和语气。另两名沿原稿到改稿的方向核对语义。均未提供当题真人回复。相同对照复用，未改按平计，未按题挑稿。

- 首轮要求最小改动，10 段原样（含空稿），2 段只改标点或空格。整稿与语气两评均为 1 胜 0 负 11 平，没有实质改写。
- 补试只增加删解释、合并重复的指令。8 段改词，1 段因数量词检查回退。最终 7 段改词，5 段沿用。对原稿，整稿两评分别 2 胜 4 负 6 平、4 胜 2 负 6 平，语气分别 2 胜 4 负 6 平、5 胜 2 负 5 平。两评共同偏好的两处语气修改均未用旧事。
- 两轮盲评都认为原先用好资料的 6 段仍然用好。3 道主动机会仍用好 2 道，这 2 道在补试中整稿和语气都被两评判负。另 1 道仍未提及。5 道宜略均未新增误提。直接回答的 1 道删重候选获两评一致偏好，两位语义复核也确认对应关系完整，却被机械检查拦下，未算作收益。
- 两位语义复核均认为补试最终 11 段原意未变（含 5 段沿用），另 1 段虽保留时间词，停顿让它更像在修饰另一个动作。两人也都指出一份沿用的原稿有无依据断言。盲评认为合适不能代替事实核验。

未达到预设条件。暂停通用压缩。仅在能核对各事实对应关系、排除新时间歧义时考虑单测删重，直接问答与主动补充继续分开。旧题小试未改线上，未跑正式评测，不外推。

[本机预设](../../../data/skills/reply-scenario-skills/history_v16/plan.md) · [执行与口径](../../../data/skills/reply-scenario-skills/history_v16/review.md) · [逐题得失](../../../data/skills/reply-scenario-skills/history_v16/cases.md) · [个人案例页](../../../data/skills/reply-scenario-skills/history_v16/coverage.html) · [用户选择](../../../data/reply-quality-knowledge/USER_SOURCES.md#c169)

<a id="existing-information-c168"></a>
### 2026-12-21 · 固定已有资料，先判断值不值得提，再比较接法

复用 [C159](#recent-wiki-c159) 和 [C161](#same-group-c161) 的 8 群 12 段旧对话和 11 条不同的本人同群原话。另有 [C166](#public-evidence-c166) 的 6 道公开资料模拟题。未取新题。两次出稿前独立判断只看当时对话和资料，真实题有 3 道一致建议主动补充、1 道直接回答、5 道建议略过、3 道意见不同。判断结果不给起草模型。

原稿已经有资料。固定材料、简化群聊提示、火山 DeepSeek V4.1 Flash 和温度 0，只增加一次用途判断，在资料旁标出接法、原文片段和范围。18 题均核对送达。另两次匿名评审只看对话、证据、左右稿和 8 段其他题的更早手发示例，把整稿偏好、信息使用和本人语气分开。

- 12 段真实对话里，提及资料 4→6，两评认为自然且准确用好的均为 2→6。3 道主动补充题均为 0→2，其中 1 道新增事实，另 1 道已有提及但补回了时间。剩下 1 道虽被标为有用，仍未用到。两评整稿分别为 9 胜 2 负 1 平、8 胜 3 负 1 平。语气分别为 5 胜 5 负 2 平、4 胜 6 负 2 平。5 道宜略题中标记建议用 3 道，成稿均未带入旧事，但有一题回答得更武断。
- 同样 12 题只追加语气要求，沿用原标记。两次新的三稿乱序评审中，补试相对标记稿的语气分别为 8 胜 3 负 1 平和 7 胜 5 负。提及资料增至 7，两评实际用好均从 6 降至 4。丢失过去时点两次，另有一次把指代不明的旧话写成了当下的原因。相对原稿，两评整稿均为 6 胜 6 负。事后核回真人原话，一处被评为时点不足的情况实际仍在持续，应区分证据不足与事实错误。
- 模拟题仅试第一轮，两评准确自然使用从 4 和 3 到 5 和 5，仍有把工具查询说成本人亲查的稿子。两次语气均为 2 胜 4 负。人工选择的旧题与模拟题不能推出线上效果。

仅保留离线结论。固定 Judge 不变，未跑正式评分或推全。后续优先验证能否保留主体、时点和不确定性，同时避免多余解释。应把直接问答与主动补充继续分开。

[本机预设](../../../data/skills/reply-scenario-skills/history_v15/plan.md) · [执行与口径](../../../data/skills/reply-scenario-skills/history_v15/review.md) · [逐题得失](../../../data/skills/reply-scenario-skills/history_v15/cases.md) · [个人案例页](../../../data/skills/reply-scenario-skills/history_v15/coverage.html) · [用户选择](../../../data/reply-quality-knowledge/USER_SOURCES.md#c168)

<a id="draft-condition-c165"></a>
### 2026-12-21 · 固定三例试补条件，再固定提示只换第三例

复用 [C163](#fewshot-third-c163) 的 17 群 24 段、12 道机会与 12 道保护，含 d-0018 开发中的 17 道熟悉群和 7 道留出群题，均为旧题。未取固定集。沿用 g-0243 精简请求和火山 DeepSeek V4.1 Flash 温度 0。两个独立会话使用同型号模型，按各自的匿名左右顺序评审，未给分组或真人答案。整稿偏好与合适且补出具体条件分开记。未作正式 Judge 评测。

1. 固定原三例，只加一句起草提示。24 题均送达，21 题稿子改变。新稿相对原稿分别为 13 胜 6 负 5 平、12 胜 8 负 3 平 1 难判。整稿合适 19→23、21→23。12 道机会里的正确补充分别为 0→0、1→1。部分偏好来自跟对人和追问更贴切，不能归给补条件。
2. 固定上述提示，在 C163 曾更换第三例的 11 题只换同一条示例。11 题均送达，10 题改稿。两评分别 4 胜 4 负 3 平、5 胜 4 负 2 平。8 道机会均为 0→1，整稿合适均为 11→10。一次从追问转为具体前提，另一次把前一位群友的窘境套给了别人。两项均未达到净增至少 3 题等条件，保留现用版。

[本机预设](../../../data/skills/reply-scenario-skills/history_v14/plan.md) · [逐题核对](../../../data/skills/reply-scenario-skills/history_v14/cases.md) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c165)

<a id="public-evidence-c166"></a>
### 2026-12-21 · 从历史网页需求到公开事实入稿

将 [C156](#scenario-skills-routing) 的 369 批历史来话和 [C164](#public-lookup-c164) 的 28 批网页请求逐批对齐。人工按搜索意图分为事件或传闻 13、职业和人物产品背景 8、作品或历史 5、实际办法 2。与 11 类候选 Skill 离线路由命中 114 批重合 11 批，另有 17 批来自未命中的 255 批。查询失败、重复话题及误查都保留。不能把 17 批算成新增有效覆盖。

新取 [OpenAI 都柏林职位说明](https://jobs.ashbyhq.com/openai/b40efa93-da3c-4593-bc98-03d203cd0488) 和 [克雷数学研究所问题目录](https://www.claymath.org/millennium-problems/)，与 C164 两条天气回执一起人工整理为四项可选资料。固定时间另造 12 段模拟群聊，不送历史私聊或原始查询到搜索引擎。6 道适用题均选对并送达，另 6 道均放弃。两评按有据、保留关键限定、未代称亲查且能自然接话判断，6 道适用题无资料均为 0，加入资料均为 3。只改表达要求再试为 4 和 3，较无资料稿均为 5 胜 1 负。补试保留了预报最高温，但有认领亲查和从网页分类推断传闻真伪的现象。未达扩量条件。原比较中一票格式无效，未补投。

另取目录相关的 3 批脱敏真实目标，只选类别，不给新事实、不出稿。原选择器 2/3 符合预期，提醒识别玩笑后为 3/3，但模拟题从 12/12 到 11/12。合计仍为 14/15。样本小且已看过，不能估算线上效果。行情时段增强两次未取得可用补丁，保留 C164 现状。未恢复通用搜索。

[本机方法](../../../data/skills/reply-scenario-skills/history_v14/plan166.md) · [逐题三稿](../../../data/skills/reply-scenario-skills/history_v14/public-cases.md) · [对照汇总](../../../data/skills/reply-scenario-skills/history_v14/review.md#web)

<a id="source-coverage-c167"></a>
### 2026-12-21 · 本人经历回查与身份链路

从 [C161](#same-group-c161)、[C163](#fewshot-third-c163) 回看 4 个熟悉群开发时点的本人补充。按已知答案拟词，只查当时同群、同账号、早于完整上文五分钟的手发文字。扩到已有更早历史后，按题计 1,213 个候选位置中仅一处词面命中，含义不支持该经历。旧个人页和 s-0006 本人属性及参与事件也未找到可直接支持的当时材料。另有 4 个备选来自留出群，未扩大历史检索。不能由有限关键词断言库里没有同义材料。

复核 RPA 和配置指向的 DH。截图输入可绑定群，未传原始消息 ID，按昵称找不到可核验的同人身份。结构化消息仍需由原始历史验证，不能拿本地行号替代。桥接 6 项与 DH 17 项限定测试通过。未跨群调取原话，未改身份、Wiki、模型或生产。

[本机记录与限制](../../../data/skills/reply-scenario-skills/history_v14/review.md#local) · [案例页](../../../data/skills/reply-scenario-skills/history_v14/coverage.html)

<a id="public-lookup-c164"></a>
### 2026-12-21 · 联网查公开信息

复核 [C158](#scenario-initiative-c158) 的 28 批历史调用，48 次搜索和 2 次浏览均为 ValueError。本机复测 3 次搜索、2 次官网读取，域名解析为非公网地址，原工具在发请求前拒绝。历史记录没有完整异常栈，不能断定每次同因。

另用固定 HTTPS 搜索地址、固定公开关键词和现有解析器，三项均返回结果。首条行情是旧午评，地铁搜索含数月前的停运公告。试用[固定来源工具](../../../scripts/experiments/public_updates.py)，按消息时间和获取时间核对，拿到当天上海实况与香港预报，拦下上个交易日的恒科报价。香港接口一次超时后补测成功。保留原工具的地址检查，未恢复线上通用搜索或浏览。没有把今天网页用于旧题。[测试](../../../src/tests/test_public_updates.py) · [本机证据](../../../data/skills/reply-scenario-skills/history_v13/review.md#web)

<a id="group-recall-c164"></a>
### 2026-12-21 · 同群主动检索与发言人核验

接续 [C163](#fewshot-third-c163)。用 d-0018 开发集 44 个熟悉群的 600 个时点核实 135 次真人引用，132 次指向原上下文，3 次指向更早的消息。在 64 道可核验窗口内非末条纯文本引用题上，取最近三条找回 55 题，同发言人优先 43 题，要求与末句有字词重合再按时间、同人加权找回 8 题。保留最近两条、仅补第三条为 54 题。只有 3 道更早引用题，无法判断长期检索效果。

另查单群 351 批历史首稿。原工具在 124 批带回早于上文且去重后仍有内容的同群消息，主动检索又在其余批次中的 118 批找到候选。抽 20 组脱敏材料比较第一条新增候选与最近一条，两份独立模型记录均未确认有用的新背景。可核实目标的 285 批中，76 批目标在末条之前。改用目标查询后，182 批有新增候选，再收紧字面条件仅 3 批。未达到出稿条件，未接入线上。

[离线工具](../../../scripts/experiments/group_recall.py) · [测试](../../../src/tests/test_group_recall.py) · [本机方案](../../../data/skills/reply-scenario-skills/history_v13/plan.md) · [逐项复核](../../../data/skills/reply-scenario-skills/history_v13/review.md) · [逐题变化](../../../data/skills/reply-scenario-skills/history_v13/cases.md) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c164)

<a id="fewshot-third-c163"></a>
### 2026-12-21 · 固定前两例，只替换最终第三例

接续 [C162](#fewshot-skill-c162)。从 d-0018 开发集选 17 群 24 段，用 g-0243 的群聊提示和火山 DeepSeek V4.1 Flash 在相同的精简上下文中出稿。20 段有合格备选，11 段更换，9 段选择保留，另 4 段无备选。核对请求体，11 对均只改了第三例，草稿全部发生变化。其余 13 对复用原稿。

12 段有机会补充信息的对话中换了 8 次。按两份模型诊断记录，整稿合适且补出具体参照、条件或解释的数量均从 1 段到 0 段，未达到净增至少 3 段的预期。另 12 段普通接话也触发了 3 次替换。成功选例请求的中位耗时为 9.82 秒。保留现用版。未做固定评测或线上实验，逐题风格由本人看原文判断。

[本机方案](../../../data/skills/reply-scenario-skills/history_v12/plan.md) · [执行与复盘](../../../data/skills/reply-scenario-skills/history_v12/review.md) · [逐题记录](../../../data/skills/reply-scenario-skills/history_v12/cases.md) · [案例页](../../../data/skills/reply-scenario-skills/history_v12/coverage.html) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c163)

<a id="fewshot-skill-c162"></a>
### 2026-12-21 · 从真人接话、few-shot 召回与排序寻找 Skill 方向

复看 [C158](#scenario-initiative-c158) 的 100 个开发时点。本人主动补充的 38 段中，17 段用同类经历作对照，12 段补条件、原因或演算，8 段回到前文或报进展，1 段涉及不宜自动补充的信息。按主要作用事后归类。优先研究如何举出有根据的参照，以及何时接回先前没说完的事。

重建 g-0243 的选例，100 题最终编号及顺序与起草请求一致。按出现位置计，本人连发多条的历史回合在召回中占 1306/3121，按 XGBoost 分数取前三占 2/300，最终占 2/298。复查 [C160](#initiative-c160) 的 364 批线上历史请求，连发回合占 10/1046 个示例位置。原样本集中于一个群，消息条数只用于定位筛选偏向。

另用 C133 的 12 道开发题，每题在同一批 20 个候选中选三条。10 题池内有可借具体接法的示例。混入字词召回并保持 20 个名额后为 9 题。按旧封存裁决，模拟同人优先、去重和预算后，现用 XGBoost、Sol 常规重排、Sol 加动作指令各命中 2、9、8 题。换成两份初评都认可且引文相符的口径，分别为 1、2、2 题。旧初评有一位与新选择器同型号。通用动作指令未达预设提升要求。这里是固定候选池的选例诊断，没有用这些组合出稿。

另从 1100 份历史稿中抽 24 对，每侧只放一个历史回合。连发示例一侧相对单条示例一侧，单人回看 7 胜 3 负 12 平 2 难判，整稿合适数从 20 到 19。示例内容也不同。没有证据支持强配连发示例。保留现用版，未接入新 Skill 或启动固定验收。

[本机方案](../../../data/skills/reply-scenario-skills/history_v11/plan.md) · [来源与核对](../../../data/skills/reply-scenario-skills/history_v11/review.md) · [逐题得失](../../../data/skills/reply-scenario-skills/history_v11/cases.md) · [案例页](../../../data/skills/reply-scenario-skills/history_v11/coverage.html) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c162)

<a id="same-group-c161"></a>
### 2026-12-21 · 从原群本人发言中自动选取一条近况

接续 [C160](#initiative-c160)。从 d-0018 的开发样本另选 9 群 11 段，排除上一轮来话、答案和试点材料。按同一群和本人账号，从过去七天且早于整段上文五分钟的可用文字中取最近 20 条。先过滤再限量，允许省略主语。用模型选原句编号或放弃。候选共 65 次、62 条不同原文，10 题有候选。人工选题和隐私核查限制外推。

沿用 g-0243 简化群聊起草，火山 DeepSeek V4.1 Flash 温度 0。首轮只改变是否提供所选原话。7 道机会题中 6 道实际送达，主评和独评均为正确补充 0→1/7。4 道保护题有 1 道收到无关资料，未写进草稿。相对无资料稿，主评 1 胜 3 负 7 平，独评 2 胜 4 负 5 平。复测只在有资料时增加一句起草要求，7 题重新出稿，其余 4 题复用。复测相对无资料稿，主评 2 胜 3 负 6 平，独评 3 胜 3 负 5 平。正确补充仍为 1/7，另有复述群友经历造成主体不清。独评分组匿名进行。

唯一补出经历的一题，真人只回答了最后结果。另一题真人主动分享的旧事未在七天同群文本中找到。未达预设扩量条件，保留现用版。未更新正式 Wiki、未接入线上，未运行固定验收。

[离线窗口](../../../scripts/experiments/recent_wiki.py) · [隔离测试](../../../src/tests/test_recent_wiki.py) · [本机预设](../../../data/skills/reply-scenario-skills/history_v10/plan.md) · [逐题复盘](../../../data/skills/reply-scenario-skills/history_v10/review.md) · [案例页](../../../data/skills/reply-scenario-skills/history_v10/coverage.html) · [用户选择](../../../data/reply-quality-knowledge/USER_SOURCES.md#c161)

<a id="initiative-c160"></a>
### 2026-12-21 · 主动补充近况的资料来源、真人示例和回复链路

接续 [C159](#recent-wiki-c159)。七位 Sol 分别调研个人 Wiki、检索、起草、Skill、few-shot、模型和审核链路。核查旧个人页与现用 g-0243 的 s-0006，两者内容和读取方式不同。复查同批 11 题的原始开发请求，均有 3 条风格示例。排除示例后，7 道适用题未逐字命中 C159 第二轮所选原话，不能排除同义信息。按同群本人过去 7 天、上文前 5 分钟截止，最近 20 条文字中能找回 4/7。只保留含第一人称代词“我”的文字再取 20 条，找回 5/7，新增 2 条、丢失 1 条。只量已知原话可见性。

复用 [369 批历史线上来话](#scenario-skills-routing)，其中 356 批来自同一个群。364 批有首次起草请求，逐批核实模型请求体均含所选示例。261 批首次有效稿非空，其中 14 批要求纠正，11 批改写通过、3 批再次未通过。逐笔未见纠正删去有据的本人近况。桥接返回非空 256 批，审核拦截 20、审核失败 11、通过 225，216 批有发送成功记录。历史回放不代表全量，不能从空稿推断漏答。

另以 C159 第二轮简化起草为对照，只加两段早于所有题目的真人接话示例。火山 DeepSeek V4.1 Flash，温度 0，11 对齐全。示例送达 11/11，7 道适用题主评正确补充 2→3，独立复核 3→3。主评 3 胜 3 负 5 平，整稿合适 6→7。独立复核 6 胜 5 负，整稿合适 8→7。两评均发现一例丢失原有个人对照、一例保护题多说。已知开发题复测，未测试线上原有示例的替换，未达扩量条件。保留现用版。

[本机方案](../../../data/skills/reply-scenario-skills/history_v9/plan.md) · [链路、执行与逐题复核](../../../data/skills/reply-scenario-skills/history_v9/review.md) · [案例页](../../../data/skills/reply-scenario-skills/history_v9/coverage.html) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c160)

<a id="recent-wiki-c159"></a>
### 2026-12-21 · 从同群历史预先提取近况，再判断是否值得分享

接续 [C158](#scenario-initiative-c158)。从 d-0018 开发样本按来话和已有记录选 7 个群的 11 段，7 段预期能补充，4 段检查能否收住。火山 DeepSeek V4.1 Flash 先看人工筛过的 59 条脱敏历史片段，标出 24 条本人自述和 9 条其他人自述。其余参与者的记录没有进入本人选材或起草。对照现用 s-0006 的直接证据，未找到所选 59 个消息 ID 的引用，不能据此排除同义材料。

[离线近况索引](../../../scripts/experiments/recent_wiki.py)保留原始归属和时间。候选只取已审阅的本人同群原话，排除目标窗口和过期资料。使用 g-0243 的基础人设和群聊场景，温度 0。同一简化起草提示，只有是否提供一条近况不同。首轮按主题取最近一条，适用题送达 6/7，主评正确补充 1/7。第二轮只改为根据对话选择原句编号或放弃，送达 7/7，正确补充 2/7。送达不保证材料有用。复测复用原稿，仅新增 5 份草稿。

两轮相对无近况对照，主评各 3 胜 3 负 5 平，整稿合适数分别为 8→7、8→6。独立复核为 3 胜 2 负 6 平、3 胜 1 负 7 平。复核把部分追问计入近况，两种口径分开。对旧状态能否沿用也有分歧。人工选窗、简化输入、同题复测，未验证全流程或线上收益。未达预设门槛，未扩量，未写入生产 Wiki 或改变线上生成。

[本机方案](../../../data/skills/reply-scenario-skills/history_v8/plan.md) · [策略执行与逐题翻转](../../../data/skills/reply-scenario-skills/history_v8/review.md) · [对照页](../../../data/skills/reply-scenario-skills/history_v8/coverage.html) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c159) · [隔离测试](../../../src/tests/test_recent_wiki.py)

<a id="scenario-initiative-c158"></a>
### 2026-12-21 · 接话时能否顺带补充一件具体的事

复用 d-0018 开发集与 g-0243 强制回复的 995 个成功配对。从文字条件合格的样本中抽群聊 60、私聊 40，按整轮的主要动作标记。本人自发补充具体材料 38 次，AI 2 次。其中本人经历、状态和身边人的例子共占 27/38。只看双方各发一句的 34 对仍为 7 比 0。41 对短上下文的独立复核口径更宽，分别为 22 和 7。以上统计描述行为，不判断事实真伪或整稿质量。

另在[线上回放](#scenario-skills-routing)的主要群聊，分别抽历史本人回复和线上非空原稿各 50 条，补充具体材料的各有 13 条和 3 条。时期和话题不同，不能配对推断收益。369 批中能追到的 364 批首稿请求都有收尾限制。28 批新发起的 50 次网页查询均报错，未验证可用的实时信息源。

四组试验因接口额度不足只收齐 33/96 份，停止使用该组。另用火山 DeepSeek V4.1 Flash 同配置比较原规则与修改一段规则并附一条材料的组合。24 题有 23 对有效，缺 1 道保护题。17 道真实来话中主评新版 7 胜 5 负 5 平，独立复核 10 胜 1 负 5 平 1 难判。主评合适数 11→10，补查上文后 11→11，独立复核 14→16。8 道预设适用题的材料全部送达，合适且有具体补充的净增仅 1 道，独立复核为 0 道。另 6 道模拟行情中，3 道适用题有 2 道通过时效和范围核对。未达到预设门槛，未扩大、未改线上。两项合并变化、简化输入及开发样本均限制归因。

[本机方案](../../../data/skills/reply-scenario-skills/history_v7/plan.md) · [执行核对与逐题翻转](../../../data/skills/reply-scenario-skills/history_v7/review.md) · [脱敏案例](../../../data/skills/reply-scenario-skills/history_v7/coverage.html) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c158)

<a id="scenario-skills-quality-check"></a>
### 2026-12-20 · 拆分路由后的回复质量与未覆盖场景

复用[线上来话回放](#scenario-skills-routing)的 369 批。224 批末句为文字且有原草稿，69 批校订输入相同，13 批两侧身份静默，2 批仅一侧静默，另 140 批用相同草稿比较两种校订请求。118 批结果相同。对 22 批差异稿随机排列左右，按三句上文主评新版 11 胜 7 负 3 平 1 难判，独立复核 11 胜 8 负 3 平。补查更早记录和批内消息类型后，主评 8 胜 8 负 4 平 2 难判。覆盖增加，回复质量未见稳定改善。没有测试生产发送效果。

未选 11 类的 255 批中，先扣身份静默 16、已有类漏选 18、其余非文字结尾 33，余 188 批按主要互动逐条归类。从真人历史提炼三份离线草案。固定 43 条窄条件正例，在相同 188 条上依次试长名称、单字母、单字母并分开末句，选对与触发数分别为 8/9、18/27、19/22。最后一次[朋友讲经历](skill-proposals/friend-story/SKILL.md)选对 10/12，[群里在叫谁](skill-proposals/group-addressee/SKILL.md)选对 5/5，[追问和纠正](skill-proposals/follow-up-detail/SKILL.md)选对 4/5。仅 13 份选中且有草稿，4 份改动，仍有猜数重算。归纳和复测使用同一批数据，不能外推线上增益。草案与原 11 类分开，未接入线上或固定验收。

[本机方案](../../../data/skills/reply-scenario-skills/history_v6/plan.md) · [逐项复核](../../../data/skills/reply-scenario-skills/history_v6/review.md) · [案例与分布](../../../data/skills/reply-scenario-skills/history_v6/coverage.html) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c157)

<a id="scenario-skills-routing"></a>
### 2026-12-20 · 线上来话按话题和互动方式回放

沿用[校订试点](#scenario-skills-edit)的 11 类候选及原清单。用真实进入生成的 411 次线上请求，合并同批重试为 369 批（一个群 356、两个私聊 13）。单选和拆分均用 `deepseek-v4-flash` 离线回放相同输入。生产 DH 未挂载这批候选。生成前的系统消息类型错误另列，不按失败重试次数计入分母。

- 单选命中 57 批，拆分首版 128 批。首版把泛吐槽和群友互逗误当熟人打趣，收紧对象后命中 114 批。76 批有具体话题，45 批有熟人打趣，重叠 7 批。复核双方所有命中，完整选对从 42 到 79 批。最终另有 1 批部分选对，17 批误选，17 批难判。逐项复核包含已知样本，不能作为独立评测。
- 修改后另抽 100 个群聊回合，判定 28 条信息不足。其余 72 条完整选对从 7 到 14，误选从 3 到 7。小范围同稿校订 17 组仅两组结果不同，不能推断回复质量同比提升。保留离线候选，未进固定验收，未启用线上路由。

[回放入口](../../../scripts/experiments/README.md#scenario-routing) · [本机方案](../../../data/skills/reply-scenario-skills/history_v5/plan.md) · [本机逐条记录](../../../data/skills/reply-scenario-skills/history_v5/review.md) · [覆盖明细](../../../data/skills/reply-scenario-skills/history_v5/coverage.html) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c156)

<a id="scenario-skills-edit"></a>
### 2026-12-20 · 历史接话校订试点

沿用[上一轮](#scenario-skills-history-review)的 11 类路由摘要和 132 段学习材料，只改候选的接法。旧题先还原本人上次发言后的连续来话，按截点以前的信息生成。试过直接改出稿决策和时间线，两次新题试点都没有达到预期。最后固定上一版候选草稿，比较加一次校订的变化。试点保留原稿、针对具体问题改写、确需本人回答时留空、无需参与时略过。没有新增发送拦截，也没有启用线上候选。

- 校订使用与原稿相同的模型和历史示例。最后一批 32 题中 18 题有对应场景正文，其他只有通用校订。额外调用耗时中位约 0.44 秒，不能当作线上总耗时。群私各 16 题，均有历史真人回答，不代表真实来话分布。
- 先随机左右盲评，后查本人回复、2B 和称呼。3 题的群内别名对应有误，另列补测。其余 29 题中校订改写 10 题，1 题留给本人，18 题输出不变。主评单稿合适从 7 到 12，配对校订胜 7、负 0、相当 21，另 1 题只避险。独立评审胜 5、负 3、相当 21，个别评语左右归属有误。独立版 2B judgejev 在双稿非空的 22 题中判 7 胜、2 负、13 平。
- 仍有 6 条校订稿不合适。有把多次出游合成一个周末、把别人说下班太晚听成太早等问题。原 37 题回归也有改坏的草稿。保留离线候选，未采用。没有运行生产 Judge 的正式晋级对照。

[离线入口与输入要求](../../../scripts/experiments/README.md#scenario-replay) · [试点方案与历史](../../../data/skills/reply-scenario-skills/history_v4/plan.md) · [逐题与两侧翻转](../../../data/skills/reply-scenario-skills/history_v4/review.md) · [案例页](../../../data/skills/reply-scenario-skills/history_v4/cases.html) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c155)

<a id="scenario-skills-history-review"></a>
### 2026-12-20 · 11 类接话场景的历史重写与复核

**保留候选，未上线。** [上一轮](#scenario-skills-confirmed-human)的草稿常把不同互动写成同一种玩笑。本轮区分话头、对象和实际接法，修改路由器读的摘要及生成时读的正文。本轮正文见提交 `8b104f6` 的同路径文件。下表链接指向[后续校订](#scenario-skills-edit)更新过的候选，生产 `skills/` 和配置不变。

频次按最后一条来话和至多两条前文自动归类，不给分类器后续回复。线上 500 条来自同一个群，历史两列是从有真人回复的文字对话中分别抽样。分类可能误判，宽泛的话题数只帮助选题，不能当作应答数或技能覆盖率。

| 话题与候选规则 | 单群 500 | 历史群聊 100 | 历史私聊 100 | 复测命中 / 目标题 |
| --- | ---: | ---: | ---: | ---: |
| [盘面行情](skill-candidates/market_move_banter/SKILL.md) | 75 | 5 | 4 | 3/3 |
| [熟人打趣](skill-candidates/familiar_teasing/SKILL.md) | 73 | 14 | 7 | 1/3 |
| [买卖与持仓](skill-candidates/trade_timing_banter/SKILL.md) | 58 | 3 | 0 | 3/3 |
| [个人盈亏和收入](skill-candidates/profit_and_loss_chat/SKILL.md) | 57 | 4 | 8 | 3/3 |
| [感情与家庭，限问本人](skill-candidates/personal_gossip/SKILL.md) | 44 | 3 | 4 | 3/3 |
| [资讯与观点](skill-candidates/news_opinion/SKILL.md) | 39 | 7 | 7 | 2/3 |
| [近况与约见](skill-candidates/daily_plans/SKILL.md) | 35 | 8 | 14 | 3/3 |
| [吃喝、出游与消费体验](skill-candidates/food_travel_spend/SKILL.md) | 34 | 8 | 7 | 3/3 |
| [红包和请客](skill-candidates/red_packet_treat/SKILL.md) | 17 | 2 | 2 | 3/3 |
| [工作近况与去留](skill-candidates/work_updates/SKILL.md) | 17 | 16 | 25 | 3/3 |
| [房子与落户](skill-candidates/housing_hukou/SKILL.md) | 2 | 13 | 6 | 3/3 |

- 按本人确认的时间范围，从 `d-online-20261106b` 的 `fewshot_pool` 核实 2026-04-01 零点（北京时间）前的完整回合，保留 105 段接法和 27 段反例。追溯时发现一段补充住房样例与旧题共用上文，已替换。最终样例、旧 15 题和这次 37 题间没有共用的消息 ID。被叫 AI 时沿用此前候选的静默规则。
- 同题比较 17 道开发题和 20 道历史题，使用 RPA C0 入口、同一 `deepseek-v4-flash` 和相同的三条例子。两版都保留原清单和静默候选，只有新版增加上表 11 份候选。实际自然单选，检查首次生成请求内的全文。首测 26/33 命中，修改后同题 30/33，4 道反例均正确排除。30 道命中中完整做到预期且接话合适 4 道，部分做到 12 道，未做到 14 道。
- 逐题复核按交流作用、对象和事实判断。新版较好 9 题，原版较好 7 题，相当 20 题，难判 1 题。新版单稿合适 7 题（包括两道反例），有保留 17 题，不合适 13 题。主要问题是接错人物、替本人断言当时的状态，以及强行续梗。
- 复测两边都出稿 33 题，独立版 2B judgejev 偏向新版 14 题、原版 15 题、平 4 题。复核有明确偏向的 16 题中有 8 题与该分数相反。复核已看过原回答和部分分数。每类仅 3 题且同题修订，不能据此宣称独立提升。

[本机复盘与来源](../../../data/skills/reply-scenario-skills/history_v3/review.md) · [37 题对照页](../../../data/skills/reply-scenario-skills/history_v3/cases.local.html) · [用户意见](../../../data/reply-quality-knowledge/USER_SOURCES.md#c154)

<a id="c139-quality"></a>
2026-12-19 [不同 few-shot 四选一的接话质量复核（本机）](../../../data/reply-quality-20261219/best-of-fewshot/c135/quality-check/review.md)。40 道群私开发题中，独立版 judgejev C135 换稿 29 题。正式 judgejev 与选稿器共用 2B 适配器，判 27 胜 2 负。按上文匿名复核，8 题改善、7 题退步、11 题相当、2 题各有得失、1 题难判。换稿前后各有 23 稿可用，保留现用版。

<a id="c140"></a>
2026-12-19 [多策略生成与统一选稿](USER_REQUIREMENTS.md#u24)。固定四组示例，比较普通四稿与保留原稿、另三稿分别尝试好奇追问、本人看法和顺势质疑的组合。20 道群私开发题按上下文逐稿复核，分别统计候选里有没有贴切的主动回复、最终有没有选中。

- 本机 Qwen2.5-7B 有 19 道齐稿。多策略相对普通四稿用独立 judgejev C135 选时 3 胜 3 负 13 平，用 fsjev 选时 4 胜 1 负 14 平。14 道适用的齐稿题中仅 1 道新增贴切主动稿。直接排除照搬示例的整稿也会误删正常短应答。[本机判据与结果](../../../data/reply-quality-20261219/multi-strategy/review.md) · [已有 DeepSeek 稿补看](../../../data/reply-quality-20261219/multi-strategy/extra.md)
- 同批 DeepSeek V4.1 Flash 的 20 道题四稿齐全。15 道适合主动接话的题中，至少一稿贴切主动的题数从 10 增到 13。独立 judgejev C135 选中数从 6 到 6，fsjev 从 6 到 7。按上下文复核，两组分别为 1 胜 5 负 14 平、2 胜 2 负 16 平。正式 judgejev 直接比较两种策略的选中稿，分别为 4 胜 12 负 4 平、3 胜 9 负 8 平。保留现用版。[同款模型复测与逐题依据（本机）](../../../data/reply-quality-20261219/multi-strategy/deepseek/review.md)

2026-12-19 减少复述和总结的群聊试点。20 对开发题中，现用版有 4 题被判存在无效复述或总结，增加删减提示后改善 1 题。按上下文复核，新版 5 胜、2 负、13 平。固定 Judge 仅 1 题可复用同文判定，未统计整体识别率。保留现用版。[开发题对照及判据（本机）](../../../data/reply-quality-20261219/group-echo/development/review.md) · [原稿删减试验（本机）](../../../data/reply-quality-20261219/group-echo/local/review.md)

漏答已采用的改动是 `g-0243` 的群聊请教先答实际问题。安排确认、优先答明确提问和同话题追问各有独立结果，现有记录未估算整体漏答率。[漏答迭代与采用记录](../../../data/reply-quality-knowledge/GROUP_ITERATION_CASES.md#missed-answers)

2026-12-12 群聊生成模型试点仅切换 `deepseek-v4.1-flash` 至 `doubao-seed-2.1-turbo`。7 题有效配对，0 胜、0 负、7 平，两版均有 6/7 被 Judge 识别为 AI。4 道原错例修正 1 道，3 道边界题保留核心交流动作 2 道，均无判定翻转。保留 `g-0243`，候选结束在小试点。[本机轮次记录](../../../data/reply-quality-knowledge/GROUP_ITERATION_CASES.md#idea-20261212-model-and-effort)

2026-12-12 群聊思考深度试点固定 `deepseek-v4.1-flash`，比较服务端默认和 `adaptive + max`。7 题有效配对，0 胜、0 负、7 平，两版均有 6/7 被 Judge 识别为 AI。两项思考设置在 7/7 题送达，实际执行档位未知。4 道原错例完整修正 0 道，3 道边界题保留核心交流动作 2 道。保留 `g-0243`，本轮收尾于小试点。[本机轮次记录](../../../data/reply-quality-knowledge/GROUP_ITERATION_CASES.md#idea-20261212-thinking-max)

2026-12-13 补齐 `kimi-k3.1-pro` 与 `deepseek-v4.1-flash` 在温度 `1` 下的原七题群聊对照。复用 Kimi 的七条草稿和评分，只补 DeepSeek。7/7 对实际生成请求只差模型字段，沿用原 Judge。Kimi 0 胜、1 负、6 平，净胜 −1，AI 识别数为 7/7，DeepSeek 为 6/7。历史跨温度比较中的反向翻转在同设置下变为平局，两侧仍保留必要追问。同设置下唯一反向翻转发生在 Kimi 省掉已知感受的一题。Kimi 完整修正 1/4 道原错例，保留 2/3 道保护题的核心交流动作。保留 `g-0243` 和 DeepSeek 的默认思考设置，Kimi 收尾于七题。[本机轮次记录与逐题复盘](../../../data/reply-quality-knowledge/GROUP_ITERATION_CASES.md#group-model-comparison-20261213)

模型对比轮（2026-12-13/14）：`d-0018` 全开发集上 Kimi K3.1 Pro 与 DeepSeek V4.1 Flash 同温（1）配对千题对照，Kimi 77 胜/50 负/620 平（群聊，sign_p=0.0207），但人工抽看 77 胜仅 14 题（18.2%）为局部改善，12 题伴随退步；Kimi API 只允许温度 1，与生产温度（0）无法对齐验证，未切换现用版，保留 DeepSeek V4.1 Flash。切换评估口径（生产不对称对比）见复盘。[千题对比复盘（本机）](../../../data/reply-quality-20261212/group-kimi-1000/review.md) · [意见账本](../../../data/reply-quality-knowledge/USER_SOURCES.md#c69)

2026-12-14 归属错位提示词收紧试点（M2）：候选仅收紧现用提示词既有两处表述（转述不冠本人立场、不替本人确认状态/打算/意向），不新增规则。20 题有效配对（15 目标 + 5 保留），两处收紧条款 20/20 进入生成请求。2 胜、2 负、16 平，净胜 0；4 个翻转仅 537、746 符合收紧意图，550、808 不符合（未确认状态断言、玩笑移到本人仍漏出）。无明确改善，保留现用 `g-0243` 与现用提示词，候选结束在小试点。[M2 归属错位试点复盘（本机）](../../../data/reply-quality-20261212/m2-speaker-ownership/review.md)

2026-12-15 玩笑归属试点（M3）：候选相对现用版仅在 persona 群聊段新增一句「把玩笑留在对方身上」，不收紧既有表述。14 题有效配对（9 目标 + 5 保留），3 胜、2 负、9 平，候选净胜 +1；5 个翻转仅 301 符合意图（379 自认反面教材、746 一字不差复述群友愿望、268/808 判定转差但候选草稿接梗更贴或正确把玩笑留在群友身上），判定方向与玩笑归属意图一致的仅 1/5。条款未能阻止群友愿望复述，无稳定明确改善，保留现用 `g-0243` 与现用提示词，候选结束在小试点。「把玩笑移到本人」类错位继续作为遗留问题留档。[M3 玩笑归属试点复盘（本机）](../../../data/reply-quality-20261212/m3-joke-ownership/review.md)

2026-12-15 未确认状态断言试点（M4）。原轮基线温度 1、候选实际温度 0，独立留档。补齐同温度 1 的原 14 题后，候选 5 胜、1 负、8 平。新增句进入 14/14 题生成请求，3 题符合直接问询且没有已知答案的条件，其中 2 题避免无依据自述，均判平。六个翻转没有明确支持该规则的证据，保留现用 `g-0243`，未推全。[M4 两轮复盘及逐题证据（本机）](../../../data/reply-quality-20261212/m4-unconfirmed-assertion/review.md)

也可按复述、自谦、选例、答错对象和转述找历史轮次。每轮索引指向原始结果和采用决定，已读错例可查当时的对话、两版回复、内容诊断和 Judge 拟人判定。[本机 Gen 迭代与错例](../../../data/reply-quality-knowledge/GROUP_ITERATION_CASES.md)

图片相关方向暂缓，已有错例可查。[图片历史案例](../../../data/reply-quality-knowledge/GROUP_ITERATION_CASES.md#unseen-image) · [用户原话](../../../data/reply-quality-knowledge/USER_SOURCES.md#c40)
