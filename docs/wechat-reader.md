# 共用微信原始消息组件

截图/OCR、消息模型、会话点击、去重、原始 SQLite 保存与读取由独立的 [wechat-reader 仓库](https://github.com/wq19901103wq/wechat-reader) 唯一维护，包名 `wechat-reader`，保留原 MIT 许可。RPA 的旧导入入口兼容；回复选择、回复标记、发送、DH 和 Wiki 记忆仍留在 RPA。个人助理独立维护在 `personal-context`；RPA、DH 保留原仓库和历史，不使用整个 RPA submodule。

## 安装与升级

组件尚未发布到 PyPI，依赖通过公开 GitHub HTTPS 地址匿名安装，无需 GitHub token：

```sh
.venv/bin/python -m pip install -r requirements.txt
```

`requirements.txt` 的 `wechat-reader[capture]` 与个人助理 `pyproject.toml` 固定到相同完整提交号；升级时同步更新两库。查询消费者无需 `[capture]`。联合开发或离线安装可先将独立 `wechat-reader` 库检出到固定提交，再在 RPA 环境安装 `.venv/bin/python -m pip install -e '/path/to/wechat-reader[capture]'`；离线安装其余依赖时应使用已准备好的本地 wheel，不从 PyPI 查找同名包。仓库位置变化不影响已安装的 wheel，无需因此重启采集服务。

RPA 原有默认数据库和截图路径保持不变，不需要迁移或清理历史库。共享模型保留旧回复字段和数据库列用于兼容；共享采集不作回复决策。`GlobalStore.merge_tick` 仍返回未回复列表，共享 `RawMessageStore.merge_tick` 返回本轮新消息。

## 静止画面与云端识别用量

Bot 和独立采集器默认用 `qwen3.7-flash` 识别微信截图。共享库的 `wechat_reader.perception.DEFAULT_OCR_MODEL` 同时控制私有 OCR 评测的默认模型。评测新模型时只读对应模型的缓存。更新依赖后，已保存的 Bot 版本仍使用各自打包的读取库，需要按[版本切换说明](../README.md)另存新版本。

截图全白时，采集层在本机拒绝这张截图，清除旧识别结果，画面恢复后重新识别。这个检查在未安装 Tesseract 时也生效。

Bot 和独立采集器各自缓存识别结果。旧版本在画面无变化时跳过识别，本机后来加了 30 秒兜底来处理细微变化，连相同画面也会重新上传。调试记录中的 `api_response` 表示取得了云端结果，未记录新消息的轮次也可能涉及切聊或未读变化。费用以服务商的用量明细为准。

两端都以最近一次成功识别为比较基准。首次或明显变化立即识别，其他微小变化通常按 30 秒刷新。已识别出会话且像素相同或仅输入区光标闪烁时，最长 10 分钟刷新一次。参数由共享库 `SmartPerceptionPipeline` 的 `MAX_CACHE_AGE_SECONDS` 和 `IDLE_REFRESH_SECONDS` 维护。故障排查要区分安装版本与实际加载的本地源码，并对照变更前后的触发条件。

微信 Bot 在[感知入口](../src/perception/bot_pipeline.py)复用读取库的变化判断和合并逻辑。只有需要云端识别时，才对同一张截图同时执行本地布局和一次云端识别。云端失败时不使用旧坐标，本轮停止操作，下次正常轮询重试。

## 独立采集

持续采集时，若云端明确返回空标题和空消息，本地识别到会话列表，且右侧没有文字、标题或气泡等聊天迹象，采集器保持运行，按原间隔在本机检查画面。仅左侧列表变化时不调用云端、不切聊、不写库。右侧全高区域（含标题栏）任一像素变化、截图尺寸改变或对照图丢失，都会在当轮重新识别。画面持续不变时，每 10 分钟复查一次。此逻辑由 `WeChatCollector.from_default` 启用，回复 Bot 不启用。

单次采集未选中聊天时仍报错。持续采集时，若只读到消息却没有标题，或识别结果不完整，不能据此进入空闲等待。排查时对照同一进程的截图间隔和进入识别流程的次数，实际扣费以服务商用量明细为准。

仅采集而不运行回复 Bot 时，可用：

```sh
.venv/bin/wechat-reader --db ./data/db/chat_history.db collect --once --env-file .env
.venv/bin/wechat-reader --db ./data/db/chat_history.db collect --env-file .env
```

`--once` 只采当前会话；持续模式会打开可见未读会话，改变已读状态。可用 `--current-only` 关闭切换，或重复 `--chat-name` 限定采集范围。首次标题／消息识别需要有效的 `DASHSCOPE_API_KEY`；本地 OCR 不能替代首次标题识别。`--env-file` 只读取采集所需的 DASHSCOPE 配置，已有环境变量优先。不加载回复或记忆模块。桌面、微信登录、屏幕录制及辅助功能权限需保持可用，完整条件及 LaunchAgent 安装见读取库 README。

独立采集循环与 RPA tick 共用同一用户的 UI 文件锁，避免不同数据库的采集者争抢窗口。采集器每轮采集后释放锁，回调和休眠不占锁；窗口忙时按原间隔重试。RPA 等当前采集结束后接手，在读取、生成、审查和发送整个 tick 内持锁。`collect_once()` 遇忙仍抛出 `CaptureBusy`。升级交接逻辑需刷新双方，旧常驻采集进程仍会一直持锁。只读消费者可同时读取同一原始库。交接不改变原有回复范围与聊天库。

## GitHub Actions 安装公开依赖

CI 与 Quality 的 coverage job 直接通过 `requirements-dev.txt` 安装固定提交的公开读取库，无需额外的仓库 secret。外部 fork 的 pull request 使用相同的匿名安装方式。不要把运行时 API Key、登录态或其他凭据写入 requirements、Git URL、代码或日志。

数据库、截图、密钥、登录态与日志继续保存在本地被 Git 忽略的位置，不随包分发。
