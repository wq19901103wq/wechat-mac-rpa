# digital-human 接入

[Digital Human（DH）](https://github.com/wq19901103wq/digital-human) 可以独立运行。希望了解数字人如何生成、审核和评测回复，可以从 [DH 架构说明](https://github.com/wq19901103wq/digital-human/blob/main/docs/ARCHITECTURE.md) 开始。接入微信时，先核对[实际使用的版本](AUTO_BOT_GUIDE.md)，再查[审核阶段](#review-stages)、[提示词来源](PROMPT_SPEC.md)和[调用记录](#私有数据库调用记录)。个人案例和审核口径仅保存在本机 `docs/03-guides/reply-quality/`。

<a id="dh-demo"></a>
## 先用合成对话试跑 DH

准备 Python 3.10 或更高版本，在空目录中执行以下命令。DH 的[离线演示](https://github.com/wq19901103wq/digital-human/blob/main/scripts/offline_demo.py)使用合成群聊、私聊和模拟模型响应，不读取微信窗口或个人聊天记录。

```sh
git clone https://github.com/wq19901103wq/digital-human.git
cd digital-human
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/offline_demo.py --output runs/demo
```

打开 `runs/demo/verification.json`，确认 `training` 和 `evaluation` 都是 `finished`，`external_model_requests` 为 `0`。再次运行时请指定新的空目录。演示只验证流程。要使用真实模型和自己的实例，继续看 [DH 实例配置](https://github.com/wq19901103wq/digital-human/blob/main/docs/OPERATIONS.md#连接一个实例)和[数据边界](https://github.com/wq19901103wq/digital-human/blob/main/docs/DATA_BOUNDARIES.md)。

## 源码依赖

工作区和独立草稿脚本直接调用配置指定的 DH checkout，默认目录为相邻的 `../digital-human`。常驻子进程隔离两个项目的 `src` 包和环境变量。已选择[配套存档](../../README.md#切换微信-bot-版本)的 Bot 从存档加载 DH 源码、提示词和设置，普通重启沿用原选择。要跟随生产指针，可在暂停时用 `./切换微信版本.command select-base` 预选工作区。需要固定新版本时另存配套存档。

工作区 Bot 未指定 `generator_ref` 时，`DigitalHumanReplyGenerator` 在每轮起草前读取实例的 `production_gen`。版本变化时重建草稿客户端，整轮草稿和回复审查使用同一个版本。评分请求省略 `judge_ref` 时按当时的 `production_judge` 选择。显式指定的版本、配套存档和冻结实验保持固定。仅更改开发指针不会触发切换。生产回退见 [DH 共同 SOP](https://github.com/wq19901103wq/digital-human/blob/main/docs/SOP.md#生产流程兼容与回退)。

保存时将明确指定的 `generator_ref` 或当时的 `production_gen` 固定到存档配置，同时保留生成器和绑定的 Share 材料副本。带 `ranker/provenance.json` 的生成器要求训练材料保持原绝对路径。切换器先核对原目录中的生成器和 Share 内容与副本一致，DH 再从原实例目录按指定版本加载并核验来源。请保留该实例的历史版本、数据和训练证据。其他生成器直接读取副本，共用原数据目录。连接凭证继续从原 `env_file` 读取。

DH 需要支持 `src.generator.draft.DraftRuntime` 和 `observed` 截图输入，并提供 `src/review/` 和 `prompts/review/`。在该仓库准备实例材料和依赖。子进程优先使用 DH 的 `.venv/bin/python`，没有时使用宿主解释器。

### RPA 与 DH 的调用边界

| 层 | 职责与接口 |
|---|---|
| RPA Bot 与 `DigitalHumanDraftClient` | 准备当前聊天输入、核验实例与版本绑定、请求草稿和审核；发送及发送确认仍归 RPA |
| `WorkerRuntime` | 管理子进程、超时和 JSONL 协议；提供 `draft(request, review=...)` 与 `review(client, ...)`，诊断代码可用 `clients` 调用远端客户端 |
| `dh_worker.py` | 装配本机历史查询和发送账本，捕获生成材料，调用同一 DH 仓库的草稿与审核接口，记录各阶段结果 |
| DH `DraftRuntime` | 加载选定实例、背景和本人示例并生成草稿；不发送微信消息 |
| DH `src.review` | `review_information` 核对信息和引文，`revision_messages` 给出纠正反馈，`review_replies` 执行初审和复审 |

微信与[固定草稿审核回放](../../scripts/evaluate_reply_guard.py)共用 DH 的审核实现和默认提示词。回放可显式指定冻结提示词，旧存档保留随包保存的实现。遇到 `DH checkout lacks src.review`、找不到 `src.review` 或缺审核提示词时，先核对[本次实际加载的目录](PROMPT_SPEC.md#review-source)，更新配套版本，不能跳过审核。

微信系统通知保留在原始记录中。RPA 按发送者角色或消息类型识别系统通知，排除出待回复列表。在最近 200 条记录内，RPA 过滤系统通知后重新定位待回复消息，生成和审核共用过滤后的上下文。仅有系统通知时无需调用 DH。

worker 启动后，第一条 JSONL 消息为 `initialize`，携带协议版本和本机配置，成功后才返回 `ready`。实例名称、私有目录、环境文件位置、聊天 ID 映射和检索配置通过标准输入管道传递，不再放入 worker 的进程启动参数。完整绑定保留在本机草稿结果中。

启动日志的 `retrieval_backend` 来自 DH 冻结流水线，`legacy_lookup` 只代表旧检索入口。绑定流水线却未声明后端时发出告警。启用 `kimi-code-v1` 的版本直接将资料员拟定的查询词发给本机已登录的 Kimi Code 搜索服务，按需读取选中的网页。搜索词不再经过二次审核和拆词。

在 `data/logs/runtime_YYYYMMDD.log` 搜索 `DH retrieval`，可查看每轮网页搜索、读网页、聊天历史、本人原话和 Wiki 的调用、命中、错误、跳过、交给写稿的数量，以及选中稿引用的来源。引用不等于已发送。新增监控只记录计数和固定标签。以下异常同时写入 bot 控制台。

- 来源报错、筛选格式错误、流程中断或新版缺少检索统计时，当轮告警。
- 支持异常明细的流水线按 `DH retrieval issue` 记录来源、步骤、原因、HTTP 状态和群私类型。限流、连接超时、服务端错误记录为外部异常，排查接口可用性。未接后端、无效查询和本地解析无可用段落等内部问题需修复并复测。来源不明时核对私有过程日志，不能只凭结果为空就归因于外部接口。
- 已有可用稿时，辅助步骤异常仍可继续送审。选稿评分缺失时保留可用稿，发送审核仍须取得有效结果。单独核对 `failed_stage`、审核决定和发送记录，放行不抵消异常。整轮未返回结果时查 `DH draft failed` 和 `worker.draft`。
- 资料服务拒绝访问（HTTP 401 或 403）时，支持此处理的版本会单列 `access_denied`，本轮停止该服务的调用，不采用未核实的检索结果。辅助模型拒绝访问时，改稿前已有的有效稿仍可送审，无稿时中止。生成和最终审核自身的权限检查保持不变。
- 群聊和私聊分开计数。连续 10 轮写稿都没有发起网页查询时，提示排查选题和资料提示词。连续 3 轮有效网页查询无命中时告警。网页、本地资料分别累计，连续 5 轮有命中且运行了写稿，却没有交付该类资料时告警。静默、未查、跳过不计入有效轮次。命中或交付后对应计数清零。

合成测试入口为 `python3 -m unittest src.tests.test_dh_retrieval_health`。

进程隔离解决两仓包名和 DH 环境冲突；数据权限仍来自本机配置。原始聊天、人物资料、环境文件、发送账本与完整追踪材料只放被 Git 忽略的私有目录，公开代码和测试使用合成数据。模型与查询工具仍按原配置使用必要上下文；已授权的近期跨聊天检索不变。

## 本机配置

1. 安装 RPA 和 DH 各自的依赖。
2. 复制 `.env.example` 为 `.env`，填写截图识别等服务配置。
3. 复制 `config/digital_human.json.example` 为 `config/digital_human.json`，填写 DH 实例名称与路径。

配置字段：

| 字段 | 用途 |
|---|---|
| `repository` | DH 源码目录，示例为 `../digital-human` |
| `generator_ref` | 可选，显式指定生成器版本。配套存档在保存时固定该值。 |
| `data_ref` | 可选，传给 DH 运行时的数据版本 |
| `instance` | 已准备 production 材料的实例 |
| `instances_root` | 私有实例材料目录，默认位于 DH 下的 `instances` |
| `env_file` | DH 自己的环境文件，默认位于 DH 下的 `.env` |
| `settings_file` | 可选的 DH 设置文件 |
| `timeout_seconds` | 每次初始化或调用的有限正数超时 |
| `review_client` | 回复审核使用的 DH 客户端，`private` 或 `group` |
| `direct_context` | 可选布尔值，默认 `false`；启用后不单独生成上下文摘要，初审与复审直接读取原始上下文 |
| `sent_replies_db` | 可选的实际发送账本，只读加载并排除已知机器人回复作为本人示例 |
| `sent_replies_history_db` | 可选的近期历史库；启动时结合 DH 完整历史，以相同时间依据、原文、说话人和角色精确关联缺少聊天 ID 的旧发送记录，歧义或冲突时跳过 |
| `source_chat_ids` | 可选的 OCR 聊天 ID 到原始聊天 ID 的精确映射；不按显示名匹配同名群 |
| `online_lookup` | 可选的线上检索策略，默认 `null`；需同时配置 `sent_replies_history_db` |

配置中的相对路径以 RPA 根目录为基准。本机配置、环境文件、聊天与实例材料不进入 Git。

示例配置中 `online_lookup` 为 `null`。查看 `DH worker ready` 的 `bound` 区分绑定回复流水线与旧版检索。

**绑定回复流水线**在 `online_lookup` 下可配置 `"legacy_wiki": {"directory":"data/memory/wiki","known_at":1700000000}`。路径相对 RPA 根目录，`known_at` 填实际补入时间的 Unix 秒数。worker 启动时加载 `groups`、`users`、`topics` 直接下属的全部 Markdown 页面，单列空模板，不读备份或生成提示词。

跟随生产指针的 Bot 在补入时间后观察到有本机会话 ID 的群聊或私聊时，Wiki 查询会同时检索 DH 原库和本机旧资料。旧资料优先匹配当前会话和明确点名的页面，保留更正、来源和行号。两库共用返回条数和字符预算。不会改写冻结版本、聊天记录、账号映射或发送范围。

`legacy_wiki.room_notes` 指向本机私有 JSON。条目按本机会话 ID、会话名、类型和补入时间匹配。`chat_type` 默认 `group`，私聊填 `private`。人物条目用 `match: "name"` 匹配完整查询或空格分开的完整名字，区分大小写。普通条目沿用原来的关键词检索。`origin` 标明资料来源。

```json
{
  "_chats_example": {
    "name": "示例群",
    "known_at": 1700000000,
    "source_chat_id": "example-room",
    "peers": {
      "example-account": {
        "names": ["小南", "南南"],
        "cards": [
          {"text": "大学同学", "source": "school.md:3"},
          {"peer": "今天一起跑吗", "me": "给我留两圈", "source": "group-quote:42"}
        ]
      }
    },
    "records": [
      {"terms": ["小南", "南南"], "match": "name", "origin": "合并人物页", "text": "旧群里小南也叫南南", "source": "old.md:3"}
    ]
  }
}
```

可选的 `peers` 按微信账号保存回复对象的背景和历史接话。群聊按选中消息的发言人完整称呼在本群定位唯一账号，私聊使用已核对的会话账号。重名或未对上时留空，不能用提及、引用的人名或其他群的同名者替代。群内引用与私聊相邻原句分开构建，保留原始来源。只把可确认由本人发送的原话作为语气参考。

支持 `peer_lookup` 的 DH 会把命中的资料独立交给写稿和信息审核。它不消耗事实资料名额，也不替换语气示例。验收从 `binding.legacy_wiki.peer_profiles` 查加载数量，按同一请求核对 `people_context` 中的对象、账号、结果和来源，再看写稿的 `<people_context>` 与审核的 `people_background`。查询异常单独告警，已有草稿继续审核。未配置 `peers` 时沿用原流程。

群映射用微信原文对账，保留本地 ID 查补充条目，原始 ID 查历史。更新线上示例快照时按微信账号统一改名者的发言标签，引用头另核同群原消息编号和发言账号。保留原档、正文、@ 和不确定的称呼。重建示例 ID 与索引，逐条比对编码输入，变化的重算向量。检查排序结果、最终示例和写稿请求中的实际称呼。

变更资料后更新补入时间。Bot 在启动时读取配置，worker 在初始化时加载资料。重启须当次授权。验收时核对 `binding.legacy_wiki` 的摘要、各类页数和空页数，逐项对照 `material_results` 的候选、`material_handoff` 的留用编号和写稿输入 `<materials>`。单独验证查询不能证明模型会主动查或采用。

**旧版检索**使用以下配置。启用后，适用的线上输入会增加信息准备和非空草稿核对。以 `DH worker ready` 日志中的 `legacy_lookup` 和实际调用记录为准。

`online_lookup` 可配置为 `{"history_days":7,"max_calls":3,"web_enabled":true}`：先读当前上下文，缺少相关个人近况时只读检索此前的本机聊天，公开事实需要核实时使用 DH 网页工具。`history_days` 为 0–30（0 表示不限天数、检索全部已入库历史；1–30 与原含义相同），`max_calls` 为 1–4，聊天、Wiki 与网页共用此调用额度；原生成器必须已启用 Wiki 工具背景。检索保留聊天与说话人身份，不按同名合并人物，也不纳入回复截止时间之后才观察或导入的消息。历史回放须设置 `web_enabled:false`，运行时也会拒绝网页调用。检索结果随生成材料进入现有两轮回复审核，草稿响应中的 `lookup_calls` 可核对实际查询与来源。

可用 `online_lookup.group_history_file` 绑定一个群的私有背景清单。路径相对 RPA 根目录，清单仅放在本机被忽略的 `data/` 下。`local_chat_id` 和 `source_chat_id` 必须与 `source_chat_ids` 的一对一映射一致。`history_days` 为 1–30 天，按当轮最后一条消息的时间回看。`messages` 将原库行号的十进制字符串映射到 [history_digest](../../src/reply/chat_history.py) 对发言人标识、显示名、原文、消息时间、观察时间和入库时间计算的摘要。清单只收来源经过核对的群成员文字，不凭显示名推断身份。新增记录要另行核对，更新清单后重新加载 worker。

当原始群 ID 匹配时，`search_chat_history` 只查清单中的其他成员文字，关键词、名称回退和相邻消息共用过滤条件。撤回、内容变更、当时尚未入库或来自本人账号的消息均排除，不跨轮复用该搜索结果。其他会话沿用原时间范围并排除此群。清单只用于背景搜索，不写入 Wiki、示例池或训练数据。移除该配置项并重新加载可恢复原检索策略。已选存档仍沿用存档配置。

生成前先独立准备必要信息：读取当前对话和背景，区分可查事实与真正未知，必要时实际查询。尚未表达的主观看法、偏好和新计划可以留给自然提问，情绪应和与收尾不要求额外查无关细节。准备和生成共享工具额度；准备总结仅供理解，事实仍以原话和工具结果为准，不向聊天对象展示。

`online_lookup.people_background_file` 可指向本机已有的 `data/memory/overrides/facts.json`（相对 RPA 根目录）。仅加载 `users` 下显式带 `chat_context` 的 fact：保留原 `relation/value/note`，`chat_context` 必须包含 `source_chat_ids`、`names` 和补入时间 `known_at`。只有对应原始群 ID、相关称呼出现在上下文、且回复时间不早于补入时间时，才自动提供这条背景；Wiki 查询也可按相关称呼命中。准备、生成、信息核对和发送审核均能读到，信息核对可引用 `background:N`。其余旧人物资料不会全量注入，昵称梗也不必每次复述。资料 hash 进入运行绑定，修改后需重新加载 worker；旧案例回放不得把事后补入的背景称作当时已知。

`online_lookup.self_profile_file` 可指向本机私有的本人补充资料 JSON（相对 RPA 根目录），格式如下，内容均为合成示例：

```json
{
  "self_name": "示例本人",
  "facts": [{
    "value": "本人在示例公司工作。",
    "source": "用户明确补充当前工作单位",
    "known_at": 1800000000,
    "chat_type": "group",
    "source_chat_ids": ["synthetic-group"]
  }]
}
```

`self_name` 须与运行实例的本人姓名一致；每项资料须包含非空 `value/source`、`group` 或 `private` 聊天类型、非空原始聊天 ID 列表和有限正数补入时间 `known_at`。只有在线输入的本人身份、聊天类型、原始聊天 ID 匹配，且回复截止时间不早于补入时间时，才提供该项资料；不按聊天显示名匹配，也不注入其他聊天或补入前的旧案例。每轮重新筛选，未配置或不匹配时不增加资料。准备、生成、信息核对和发送审核均可读取；信息核对可逐字引用 `self_profile:N`。适用于当前时点的明确本人补充不能被旧机器人话、旧猜测或准备摘要覆盖，旧经历也不自动等于当前状态；这不增加“缺资料即拦”的标准。文件只存被 Git 忽略的私有目录，限制本机读取权限；资料 hash 进入运行绑定，文件变化须重新加载 worker。修改本机配置不会使已运行的旧 worker 自动生效。

同一 worker 内，连续聊天的成功查询原始结果会传入后续轮的信息准备、生成和核对，也随生成材料进入发送审核，保留查询参数、来源、原回复截止时间与实际获取时间。只复用同一聊天且上一轮末条原消息仍出现在新上下文中的结果，拒绝倒退回放；最多保留32个聊天、每个4项、从原查询截止时间起24小时，失败和空结果不续传。旧草稿与准备总结不作为事实保存，旧结果不占本轮查询额度，也不表示旧计划现在仍成立。`recalled_lookup_calls` 与实际本轮 `lookup_calls` 分开记录。该缓存仅在内存中，worker 重启后须重新检索。

信息准备负责查询和场景示例选择。当前 `OnlineLookupBackground` 将 `information_preparation` 提供给生成和信息核对，发送审核也会随 `generation_messages` 读到它。摘要只供理解，事实以聊天原文、工具结果和既有资料为准。

启用 `online_lookup` 后，适用的每份线上输入至少有一次信息准备调用，非空草稿另有信息核对，工具续接、纠正和重试另计。`information_reviews` 保存核对记录，`generation_messages` 保存实际生成材料。内部说明在返回草稿前剥离。

发送账本在 worker 启动时初始化，每次生成前增量更新。历史关联索引构建时跳过已结束且无发送内容的旧轮次。增量读取时，明确无需回复且没有任何发送明细的旧空行不再进入待确认集合。仍重读最新回合、待确认和部分成功的记录，防止遗漏延迟回写。切换版本时保留本机账本和近期历史。启动日志中的 `sent_replies` 仅记录摘要与计数，可用来核对实际加载和示例排除数量。

切换全量历史时只改本机配置的 `data_ref`，保留原值以便回退。选用 `online_snapshot` 后，DH 按同一账号加载已去重的历史、示例池和向量索引。保留近期本人消息，按发送证据排除代发，不按日期整段排除。核对 worker 启动绑定中的 `data`、`parent_data`、`online_snapshot` 和 `sent_replies`。配置在下次加载时生效。

`sent_replies_db` 和 `sent_replies_history_db` 继续指向原发送账本和采集库。worker 在临时副本中查询快照，每次写稿前同步采集库里 ID 大于导出时 `source_id` 的文本和这些文本的撤回状态，并更新发送账本。新增消息可用于历史查询。快照内的旧消息和示例池随下一次导出更新。

生成器启用 `context_reply_source=confirmed-sends-v1` 后，可靠匹配的旧机器人消息在内部上下文中标为 `[机器人代发]`，用于理解对话经过，不用于学习本人风格、偏好或近况，也不主动延续其中自创的梗。未标记的消息不等于已证明由本人手动发送。

账本仅排除已进入 DH 选例历史、且能可靠匹配到实际发送记录的机器人回复，不会导入新聊天。历史与账本的时间范围不重叠，或对应聊天不在选例历史中时，匹配和排除数可以为 0；账本成功加载不等于已有示例被排除。

<a id="review-stages"></a>
## 从草稿到发送

| 看哪条记录 | 何时执行 | 如何判断 |
| --- | --- | --- |
| `information_review` | 开启 `online_lookup` 的线上输入生成非空草稿后 | `parsed.decision=accept` 表示通过。若为 `revise`，可用剩余查询额度纠正一次并重新核对。再次退回结束本次生成。 |
| `review.pointwise` | 工作区生产 Base 启用单稿审核，信息核对通过且最终稿匹配 | 查 `model`、`score` 和 `threshold`。整稿分数低于本版本阈值拦截，其余放行。 |
| `review.primary` | 默认双审或单稿审核回退时的初审 | `block` 拦截整份草稿，`issues` 给出问题及引用。串行模式只有初审通过才调用复审。 |
| `review.verify` | 对同一份草稿独立复审 | 两审都为 `allow` 才能放行。并行模式下两者都可能已经执行。 |
| `bridge.review` | Bot 取回此次发送审核的最终结果 | 看 `result_json.decision`，提前审核或改稿时尤其要核对最终版本。 |
| `send` | RPA 尝试提交单条文本 | 以 [`tick_log` 逐条确认结果](../04-troubleshooting/TROUBLESHOOTING.md#no-send) 判断是否发出。 |

已绑定 `reply_pipeline` 的生产 Base 使用生成器自带的审核。若启动时绑定了 `live-review/<生成器版本>.json`，只改其中的 `threshold` 即可[热更新审核阈值](AUTO_BOT_GUIDE.md#运行中改名单和阈值)。RPA 逐次核对配置摘要和返回绑定，固定版本与离线回放不跟随该更新。

未绑定 `reply_pipeline` 的工作区 Bot 跟随生产 Base、使用线上检索和直接上下文并行预审时，可在 DH 实例私有目录配置 `send-review.json`。以生产 Judge 版本号为键，值包含该版 `config.json` 的 `config_sha256` 与经回放确认的 `threshold`。每轮起草前由 DH 选择。匹配时省去发送双审预取，按润色后的整稿执行本机单稿审核。信息核对、改稿和发送确认不变。新 Judge 缺少对应配置、材料不兼容或评分失败时回退双审，排查 `review.pointwise_fallback`。移走该文件可从下一轮恢复双审。固定版本和离线回放继续走原有审核。

Bot 把主动空回复和明确的发送审核拦截标为已处理。生成或审核请求失败时保留待回复状态。判断误拦先核对草稿、目标消息与审核引用。离线 Judge 负责评分，是否执行发送双审取决于[实验协议](RPA_OFFLINE_EXPERIMENTS.md#review)。

## 私有数据库调用记录

回复链路另将步骤写入本机 `data/reply_traces/trace.db` 的 `reply_steps` 表；可用 `WECHAT_REPLY_TRACE_DB` 指定私有路径。目录默认权限700、数据库600，目录受 Git 忽略。记录串联聊天输入、DH 请求与绑定、检索结果、选中的示例、实际模型请求及输出、信息准备与核对、发送审核及发送结果。输入在调用前提交，完成后更新结果；异常保留类型与原始错误消息，进程中断时未完成的行保持 `running`。`ok` 表示调用返回，发送是否成功、审核是否放行以 `result_json` 为准。

同一回复按 `trace_id` 关联，`parent_step_id` 表示调用关系，也可按 `session_id/tick_id` 查找。完整提示词不截断；认证字段、密钥及模型内部思考不保存。原有逐题文件追踪继续保留。数据库写入失败会告警，不替换回复结果或原始异常；历史未留存的请求无法补回。此记录不表示机器人已经启动或回复质量已改善。

先在仓库根目录用 `sqlite3 -readonly data/reply_traces/trace.db` 打开记录库。下例查最近一次进入发送审核的回复，只显示阶段、状态和决定。要排查没有进入发送审核的情况，把子查询中的 `bridge.review` 改为 `reply`。也可以用指定轮次的 `trace_id` 替换整个子查询。

```sql
SELECT kind, status,
       COALESCE(json_extract(result_json, '$.parsed.decision'),
                json_extract(result_json, '$.decision')) AS decision
FROM reply_steps
WHERE trace_id = (
    SELECT trace_id FROM reply_steps WHERE kind = 'bridge.review'
    ORDER BY started_at DESC LIMIT 1
)
ORDER BY started_at;
```

没有决定的步骤会显示空值。需要在本机核对证据时，再按同一 `trace_id` 查看 `request_json`、`result_json` 和 `error_json`。

## 草稿与自动回复

[独立草稿脚本](../../scripts/digital_human_draft.py) 用工作区配置调用 `client.draft()`。它不传入 Bot 的 `online_lookup`，也不调用 `client.review()` 或微信发送器。用它能检查生成结果，完整审核要查 Bot 记录或走对应的审核回放。

```bash
.venv/bin/python scripts/digital_human_draft.py --screenshot
.venv/bin/python scripts/digital_human_draft.py --help
```

手写文本可用 `--text`，需同时指定 `--chat-type`、`--chat-name` 和 `--source-chat-id`。也可通过 `--input-file` 提供结构化输入，通过 `--stream` 逐行输入并复用运行时。没有本机配置时，可显式传入 `--repository`、`--instance` 等参数。`--save-input` 保存的内容可能包含私人聊天，只应保存到被 Git 忽略的本地目录。

自动回复入口为 `run_bot.py`。群聊默认关闭，启用需配置 `WECHAT_GROUP_REPLY_ENABLED=1`。启动前核对[配置来源和发送范围](AUTO_BOT_GUIDE.md#启动前核对发送范围)，尤其是已选配套存档的情况。

截图输入使用首次观察时间，该时间不代表微信发送时间。当前上下文会排除时间不明和超出时间窗口的历史消息。默认在生成后由大模型做上下文分析、首审和放行复核；启用 `direct_context` 后，上下文理解随生成完成，不再单独等待摘要，独立初审与放行复核直接核对原始上下文和生成材料。两种模式下拦截或审核失败时均不发送，生成失败时不回退旧生成器。

工作区 Bot 启用 `direct_context` 并设置 `WECHAT_PARALLEL_REVIEW=1` 后，初审和复审同时读取同一份原文和生成材料。只有两审都通过才允许发送。初审拦截或出错时，复审请求也已发出，会多消耗一次模型调用。此开关不触发额外的画面识别。默认串行审核。启动时读取[对应版本的设置](AUTO_BOT_GUIDE.md#确认配置从哪里来)。离线实验和单次草稿入口不读取此开关。

启用上述并行审核及 `online_lookup` 时，微信截图输入的非空初稿默认同时开始信息核对、初审和复审。只有信息核对直接通过，审核客户端、提示、原文、目标、生成材料和草稿全部匹配，才采用提前审核的结果。改稿后重新核对和双审，初稿的两次审核调用可能产生额外费用。审核预算从提前启动时开始计算。查最终决定看 `bridge.review`，其中 `started_early=true` 表示采用了提前审核的结果，`seconds` 是草稿返回后的等待时间。设置 `WECHAT_OVERLAP_REVIEW=0` 并重载可恢复核对完成后再启动双审。

信息核对时，聊天检索未命中标为 `no_matches`，查询失败标为 `unavailable`。这两类结果不分配可引用的来源编号，也不能据此断定事情没有发生。其他来源保留原编号。每句草稿仍须引用有效来源中的原文。

截图输入遇到信息准备或信息核对连续两次无效、改稿后仍被退回或模型请求报错时，本轮不发送。Bot 保留仍在正常通信的 worker，下一轮按最新输入重新生成并重新审核。通信超时、协议错误和资料变化仍会触发重建。

微信截图生成时，信息准备和信息核对遇到模型明确报告输出截断或思考用满额度，两阶段合计最多补试一次。补试保留原模型、原文和既有要求，在本次草稿截止时间内完成，不追加网络重试。记录见 `information.truncation_retry`。未通过核对的草稿仍不能发送，发送双审的补审预算独立计算。

对 `direct_context` 的微信截图输入，若 DH 明确报告审核输出被截断或思考用满输出额度，Bot 丢弃残缺结果。每份草稿最多补审一次，只重试被截断的那道审核，沿用原模型、完整材料和审核规则，另提示简明输出完整 JSON。并行时须另一道已通过，串行时仍须完成后续审核。补审沿用原审核截止时间，预留 2 秒返回结果，不叠加网络重试。调用记录中 `review.truncation_retry` 标明补审阶段。入口见 `WorkerRuntime.review`、`dh_worker.truncated_review_client` 和 DH 的 `src.review.review_replies`。

发送审核请求最终失败时，Bot 保留待回复消息，记录 `reply_review_error`，不发送本轮草稿。若审核等待超时导致桥接关闭或子进程已退出，立即丢弃失效客户端。下一次需要生成时按原配置重建，读取最新上下文，重新生成并完成两道审核。若只有模型请求报错且子进程仍正常，则继续复用该进程。重建需要重新加载资料，进程内的跨轮查询缓存也会重新建立。

单次草稿 CLI 仅用于检查 DH 输出，不经过 Bot 的发送前审核流程；其输出不能视为审核放行结果。

通用网页工具由 DH 的 `src/tools/web.py` 提供，复用原 RPA 的搜索解析、正文提取和页内缓存检索；RPA 回放从固定的 Git 子模块 `third_party/digital-human/src/tools/web.py` 加载工具。新检出可在仓库根目录用 `git submodule update --init --recursive` 获取该版本。草稿运行的 DH checkout 由本机配置的 `repository` 指定。搜索抓取 360（`so.com`）结果页，不使用带 Key 的搜索 API；浏览抓取静态正文，不执行 JavaScript。DH 显式启用网页工具后自行装配 backend，HTTP 传输沿用公网地址、重定向、8 秒和 512 KiB 限制，Wiki 与网页工具仍共用每轮两次查询额度。工具实现摘要进入运行绑定和生成缓存；旧策略不会因此自动启用联网，历史评测仍禁止实时联网。线上是否加载应以当前启动记录和运行绑定为准。

## 共用微信历史

原始 SQLite 的采集与读取见[共用微信组件](../wechat-reader.md)。`scripts/wechat_history.py` 和草稿 CLI 的 `--history-chat` 模式通过 `personal-context` 读取并转换输入，使用这两个入口时安装该包。

```sh
.venv/bin/python -m pip install --no-deps -e /path/to/personal-context
.venv/bin/python scripts/wechat_history.py chats --limit 20
.venv/bin/python scripts/wechat_history.py dh-input --chat 'CHAT_ID' --limit 50
.venv/bin/python scripts/digital_human_draft.py --history-chat 'CHAT_ID' --history-limit 50
```

`--history-db` 指定 RPA 原始 SQLite，默认取 `WECHAT_HISTORY_DB` 或本仓库默认数据库；
`--history-account`、`--history-source` 提供账号和来源绑定。适配器只读同一份原始库，
不复制消息。DH 输入使用 `observed` 格式，RPA 行号不作为 DH 冻结消息 ID。
重新建立虚拟环境时需重新安装共用包，截图和原有结构化输入模式不依赖该包。

## 导出微信历史到 DH

如需向 DH 导出 RPA 数据库中的历史，可显式指定聊天 ID 映射（不按同名群或显示名推断）：

```bash
.venv/bin/python scripts/export_dh_history.py \
  --database data/db/chat_history.db \
  --source-chat-ids '{"local-room":"source-room"}' \
  --self-account owner \
  --output data/dh-history.jsonl \
  --sent-replies-db data/reply_cases.db \
  --sent-output data/dh-sent-replies.json
```

路径和账号须替换为本地实际值。两个发送记录参数须同时提供，也可同时省略。读取源数据库时使用只读连接，输出文件必须尚不存在。历史仅保留最后一个未知时间缺口之后的连续记录；图片等非文本内容只保留类型占位，不把 OCR 当作可靠原文。发送记录包括已确认发送和部分成功发送的文本，按聊天来源区分；原始聊天 ID 缺失时，仅用历史库中完全一致的消息定位。两个输出均包含私人数据，应留在被忽略的 `data/` 下。

## 历史离线案例的私有配置

历史选题、身份复核与离线对比脚本通过 `scripts/private_case_config.py` 读取本机的 `data/private_benchmarks/case_config.json`。账号、群标识、身份确认记录和固定选集保存在这个被 Git 忽略的文件中，权限为 `0600`；它与 DH 的生产实例配置分开。

新环境可参考 `config/private_case_config.json.example` 的合成结构准备配置，复现原有案例需恢复原始私有配置和材料。本机 `data/private_benchmarks/archive_labels.json` 保存通用键名到旧字段或路径的映射，加载入口是 `archive_key`。复现历史数据时一并恢复映射及本机点评，避免修改封存材料。新数据默认使用通用键名。模块导入及支持 `--help` 的帮助入口不依赖私有配置；实际读取私有案例时缺少配置或必要字段会明确报错，不会猜测身份或重新选题。此次迁移保持既有身份规则、案例编号和封存数据不变。

## 隐私检查

凡与个人数据有关的内容均为隐私，包括聊天、身份、别名、个人 Skill、触发条件、写作偏好、案例和回放记录。即使去掉姓名也只保留在本机私有目录。公开代码仅包含通用机制和合成测试。数字人实现与配套测试归 DH，RPA 负责采集与调用。仓库根目录下的 `skills/` 仅供本机使用。[旧版选题脚本](../archive/README.md#rpa-c0)排除的导出文件名由本机配置 `excluded_export_stem` 指定。

提交前先人工核对新增内容的来源，在 RPA 执行以下检查。DH 在其工作区执行 `scripts/check.py code --history` 并按改动补充回归。自动检查无法判断一段话是否源于个人历史。

```bash
.venv/bin/python scripts/check_privacy.py --staged
```

该命令检查完整 Git index 的实际内容，不依赖工作区文件是否已经改回。它可发现常见密钥、账号标识和私人路径，仍需人工审阅提交内容，避免提交真实聊天原文与身份信息。
