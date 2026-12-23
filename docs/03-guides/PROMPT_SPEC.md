# 回复提示词入口

<a id="review-source"></a>
## 先找本轮加载的目录

| 调用场景 | 去哪里找 |
| --- | --- |
| 工作区 Bot | 从 `config/digital_human.json` 的 `repository` 找 DH。相对路径按 RPA 根目录解析。 |
| 已选配套存档 | 用 `./切换微信版本.command status` 查版本。进入 `backups/bot-versions/<完整版本号>/bundle/`，RPA 文件在该目录内，DH 文件在其 `digital-human/` 下。 |
| 固定草稿回放 | [evaluate_reply_guard.py](../../scripts/evaluate_reply_guard.py) 默认引用配置的 DH，核对输出目录的 `config.json`、提示词快照和命令行覆盖。 |
| 历史冻结实验 | 读取当轮存档和[冻结设置](RPA_OFFLINE_EXPERIMENTS.md#review)，保留原覆盖项。 |

改了工作区文件后，已保存的存档仍使用原副本。见[保存和切换版本](../../README.md#切换微信-bot-版本)。

## 按阶段找提示词

公开实现见 [DH 生成器](https://github.com/wq19901103wq/digital-human/tree/main/src/generator)、[Review 源码](https://github.com/wq19901103wq/digital-human/tree/main/src/review)和[默认审核提示词](https://github.com/wq19901103wq/digital-human/tree/main/prompts/review)。排查历史回复时，以当轮实际加载的版本为准。

| 用途 | 维护位置 |
| --- | --- |
| 在线查询、信息准备 | RPA 的 [online_lookup.md](../../prompts/online_lookup.md) 和 [online_information_prepare.md](../../prompts/online_information_prepare.md)，由 [online_lookup.py](../../src/reply/online_lookup.py) 加载 |
| 生成草稿、历史示例 | DH 生成器及其绑定材料。核对该轮 `generation_messages` 中的实际输入。 |
| 信息核对、改稿反馈 | DH 的 `prompts/review/online_information_review.md` 和 `src/review/information.py` |
| 发送初审、复审 | DH 的 `prompts/review/reply_review.md` 和 `reply_review_verify.md`，由 `src/review/replies.py` 加载 |
| 上下文分析 | 同目录 `reply_review_context.md`。开启 `direct_context` 时跳过单独的摘要调用。 |
| 共同前缀对照 | 同目录 `reply_review_shared.md`，用于启用 `shared_prefix` 的审核回放。 |

[DH worker](../../src/reply/dh_worker.py) 在指定仓库内导入 `src.review`。RPA 宿主中的[审核加载器](../../src/reply/dh_review.py) 按目录隔离同名包。[exposure_guard.py](../../src/reply/exposure_guard.py) 保留生成材料采集和兼容接口。

查某轮实际用了什么，按[调用记录](DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录)找到对应步骤的 `request_json.messages`，再对照[最终决定](DIGITAL_HUMAN_DRAFT.md#review-stages)。请求可能含个人资料，只在本机查阅。
