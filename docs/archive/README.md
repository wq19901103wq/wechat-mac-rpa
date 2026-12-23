# 历史文档索引

这些资料保留旧设计、评测口径与当时的决定。查现行流程和配置从[项目文档索引](../INDEX.md)进入。

| 要找什么 | 入口 |
| --- | --- |
| 回复实验、旧题集和采用决定 | [迭代账单](../INDEX.md#local-materials) · [早期实验](../INDEX.md#local-materials) · [旧 Judge 题集](../03-guides/HUMAN_AI_JUDGE_BENCHMARK_V2.md) · [旧评测说明](../03-guides/REPLY_QUALITY_EVALUATION.md) · [旧生成实验记录模板](../03-guides/C0_EXPERIMENT_RECORD_TEMPLATE.md) |
| 后台读取的历史评测定义 | [Judge 对抗协议](../03-guides/JUDGE_BOT_ADVERSARIAL_PROTOCOL_V1.json) · [对抗题抽样计划](../03-guides/JUDGE_BOT_ADVERSARIAL_SAMPLE_PLAN_V1.json) · [回复与生产对齐记录](../03-guides/REPLY_PRODUCTION_ALIGNMENT_V1.json) |
| 回复流水线与历史优化 | [ReAct 设计](deprecated/REACT_SELF_REFINE_DESIGN.md) · [实现记录](../05-meta/ARCHITECTURE.md) · [计划](../05-meta/plans/react-self-refine.md) · [设计稿](../05-meta/plans/react-self-refine-design.md) · [设计评审](../05-meta/plans/react-self-refine-design-review.md) · 上下文方案（本机 `docs/05-meta/contextual_reply_flow_v2.md`） · [延迟优化](../05-meta/reply_latency_optimization.md) · [旧示例方案](deprecated/PERSONA_FEW_SHOTS.md) |
| 旧生成器、Bot 与模型契约 | [双模型回复设计](../02-architecture/specs/REPLY_SPEC.md) · [旧 Bot 主循环](../02-architecture/specs/BOT_SPEC.md) · [共用组件拆分前的模型](../02-architecture/specs/MODELS_SPEC.md) |
| 旧会话、记忆与日志 | [JSON 会话方案](../02-architecture/specs/SESSION_SPEC.md) · [日志与存储设计](../03-guides/LOGGING_DESIGN.md) · [记忆系统设计](../03-guides/MEMORY_SYSTEM.md) · [Wiki 批建](../02-architecture/WIKI_BUILD_DESIGN.md) · [回复状态](../05-meta/MESSAGE_REPLY_STATE_DESIGN.md) |
| 数据模型迁移 | [旧模型](../02-architecture/DATA_MODEL_LEGACY.md) · [第一阶段](../02-architecture/DATA_MODEL_PHASE1.md) · [全量设计](../02-architecture/DATA_MODEL_SPEC.md) · [旧模型评审](../05-meta/DATA_MODEL_LEGACY_REVIEW.md) · [全量设计评审](../05-meta/DATA_MODEL_SPEC_REVIEW.md) |
| 项目建档和接入评估 | [早期计划](deprecated/NEW_PROJECT_PLAN.md) · [早期设计](../02-architecture/NEW_PROJECT_DESIGN.md) · [模块缺口](../02-architecture/05-missing-modules.md) · [数字人接入评估](../02-architecture/DIGITAL_TWIN_INTEGRATION_ASSESSMENT.md) · [迁移设计](../02-architecture/DIGITAL_TWIN_MIGRATION_SPEC.md) |
| 状态、交接、事故与修复 | [项目状态快照](../03-guides/PROJECT_STATUS.md) · [历史进度](../05-meta/PROGRESS.md) · [交接记录](../05-meta/HANDOFF_2026-09-09.md) · [修复日志](../05-meta/FIX_LOG.md) · [OCR 事故](../04-troubleshooting/FIX_PROTOCOL.md) · [截断审计](../05-meta/truncation-audit.md) |
| 早期测试和性能资料 | [测试与 Benchmark 归档](#historical-benchmarks) |
| 项目结构和原始入口 | [项目地图](deprecated/PROJECT_MAP.md) · [原 README](deprecated/README_FULL.md) · [Mac RPA 摘要](deprecated/MAC_RPA_SUMMARY.md) |
| 微信布局和历史数据库访问 | [布局研究](deprecated/WECHAT_LAYOUT_RESEARCH.md) · [数据库密钥笔记](deprecated/GET_DB_KEY.md) · [提取指南](deprecated/KEY_EXTRACTION_GUIDE.md) · [手工提取](deprecated/MANUAL_KEY_EXTRACTION.md) |
| 项目、结构与代码评审 | [四月项目评审](deprecated/PROJECT_REVIEW_2026-04-19.md) · [项目审计](../05-meta/PROJECT_AUDIT_20260504.md) · [五月结构评审](reviews/STRUCTURE_REVIEW_2026-05-05.md) · [五月代码评审](reviews/CODE_REVIEW_2026-05-05.md) · [六月代码评审](../05-meta/CODE_REVIEW_20260605.md) |

<a id="rpa-c0"></a>
## 取回旧版 C0、Skill 与实验脚本

[清理前的 RPA 源码](https://github.com/wq19901103wq/wechat-mac-rpa/tree/d00e4c1fe4c7409a20902cd813b7317cf5bb6c0e)包含旧生成器、Skill 路由、ReAct、自我修正、旧 few-shot 与 Judge 实验，以及 3D 打印、智能家居、股票工具和 Mem0 参考代码。可在 RPA 仓库根目录执行以下命令，将源码检出到独立目录，保留当前工作区和 Bot 选择。

```sh
git worktree add --detach ../wechat-mac-rpa-c0 d00e4c1fe4c7409a20902cd813b7317cf5bb6c0e
```

这个提交用于找回代码。复现某轮结果时，按当轮清单核对实际提交、依赖、模型版本、题集与输入摘要。私人材料、密钥和实验产物需从本机原有归档读取。若缺少材料，保留缺项记录。旧实验的 [C0 配置](https://github.com/wq19901103wq/wechat-mac-rpa/blob/d00e4c1fe4c7409a20902cd813b7317cf5bb6c0e/config/current_c0.json)和 [Judge 配置](https://github.com/wq19901103wq/wechat-mac-rpa/blob/d00e4c1fe4c7409a20902cd813b7317cf5bb6c0e/config/current_judge.json)仅用于对应历史流程。

本机若另有依赖旧模块的私有脚本或测试，请在旧版工作区配合原有材料运行。验证新版时按 [CI](../../.github/workflows/ci.yml) 在干净的检出目录运行公开测试。

另存的[审计演示与批量导入示例](https://github.com/wq19901103wq/wechat-mac-rpa/tree/205957573b7fff577f767cc704e115779519074c/scripts/experiments/legacy)需要原有的可选依赖与本机材料。日常代码审计请用[管理后台](../03-guides/AUTO_BOT_GUIDE.md#管理后台)。

新实验请从 [Digital Human](https://github.com/wq19901103wq/digital-human) 和[现行 SOP](../03-guides/RPA_OFFLINE_EXPERIMENTS.md#iteration-sop)进入。当前 RPA 的[草稿与审核回放](../03-guides/RPA_OFFLINE_EXPERIMENTS.md#review)继续使用 DH。

<a id="historical-benchmarks"></a>
## 早期测试与 Benchmark

[性能分析](deprecated/PERFORMANCE_SPEC.md) · [坏例转题集](../02-architecture/specs/badcase-to-benchmark-spec.md) · [后台测试故障](../03-guides/FRONTEND_DEV_TESTING_WORKFLOW.md) · [旧回归套件](../../tests_integration/REGRESSION_GUIDE.md) · 旧错误案例管理（本机 `tests_integration/ERROR_CASE_GUIDE.md`） · [OCR 私有缓存快照](../../tests_integration/README.md#historical-ocr-cache)

下表保留原 README 的 Benchmark 快照。现行 Judge 和 Gen 的评测记录见 [迭代历史](../INDEX.md#iteration-history)。

| Benchmark | 当时结果 |
| --- | ---: |
| Reply Quality | 91.7%（22/24） |
| Tool Decision · 常规 | 100%（22/22） |
| Memory Search | 96.6%（28/29） |
| OCR · 代表性场景通过率 | 93.1%（27/29） |
| OCR · Chat Name | 96.6% |
| OCR · Message Count | 93.1% |
| OCR · Sender | 93.6% |
| OCR · Text | 93.5% |

旧 Tool Decision 成绩的排查曾关注 `src/reply/generator.py` 中新增工具是否导致过度调用 `search_memory`。
