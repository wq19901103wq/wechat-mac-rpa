# 微信 Bot 运行入口

## 先查状态

在 RPA 仓库根目录运行以下命令，只读取版本和进程状态。

```sh
.venv/bin/python run_bot.py --versions status
```

先看 `Bot PID`，再看已选版本。显示“未运行”时，选中的版本供下次启动使用。显示进程尚未报告初始化完成时，先查[启动日志](../04-troubleshooting/INDEX.md#logs)。菜单中的“配套”表示保存了运行文件。

| 想做什么 | 入口 | 对微信的影响 |
| --- | --- | --- |
| 只查看用法 | `.venv/bin/python scripts/digital_human_draft.py --help` | 不截图、不调用模型 |
| 查看当前聊天的草稿 | `.venv/bin/python scripts/digital_human_draft.py --screenshot` | 截图并生成，可能产生费用，不执行发送双审或发送 |
| 只采集 | [独立采集器](../wechat-reader.md#独立采集) | 持续模式可能切聊并改变已读状态 |
| 保存候选 | `./切换微信版本.command save <提交号> "说明"` | 保存本机配套文件，当前选择不变 |
| 暂停时选生产 Base | `./切换微信版本.command select-base` | 只改下次启动的选择，运行中拒绝更改 |
| 启动已选版本 | `.venv/bin/python run_bot.py` | 开始轮询，可能自动发送 |
| 切换或回退 | [保存和回退版本](#保存和回退版本) | 菜单选择和 `previous` 都会启动目标版本，原来暂停也一样 |

## 确认配置从哪里来

- **工作区**　首次安装见[快速开始](../../README.md#快速开始)。Bot 从 `config/digital_human.json` 读取 DH 路径和实例。未固定 `generator_ref` 时，起草前读取 `production_gen`。
- **日常跟随生产 Base**　菜单第 0 项或 `./切换微信版本.command base` 会启动工作区 Bot，使用工作区的发送设置与检索配置。要求未固定 `generator_ref`，且能读取生产指针。状态页显示当前指针值，推全或回退后下一轮起草重新绑定，开发指针变更不影响日常版。切到固定存档后，可用 `previous` 返回日常版。只想预选时用上表的 `select-base`。
- **配套存档**　Bot 使用 `backups/bot-versions/<版本号>/bundle/` 内的配置、读取库、DH 源码、生成器和提示词。只改工作区或重启不会更新存档。改审核提示词后也要另存并选用新版本。密钥、历史与发送记录仍共用，详见[源码依赖](DIGITAL_HUMAN_DRAFT.md#源码依赖)。
- **环境变量**　进程显式传入的值优先。其余选项按 [bot_bundle.py](../../bot_bundle.py) 的 `OPTIONS` 读取，配套选项取自保存时的环境文件。独立草稿脚本读取工作区配置，不跟随 Bot 菜单的选择。

## 启动前核对发送范围

| 配置 | 实际作用 |
| --- | --- |
| `WECHAT_SILENT_MODE=1` | 只允许发送白名单和仅生成白名单中的会话进入起草。 |
| `SILENT_WHITELIST` | 逗号分隔的例外名单。静默时名单内仍可能发送，关闭静默后此名单不限制发送范围。 |
| `WECHAT_DRAFT_ONLY_GROUPS` | 逗号分隔的仅生成群名，省略群人数。按群名匹配，保留草稿和原审核分。RPA 的 JEV 发送阈值为 1，即使满分也不调用发送器。与发送名单重叠或关闭静默时仍只生成。 |
| `WECHAT_GROUP_REPLY_ENABLED=1` | 允许群聊进入回复流程，默认关闭。开启后不要求有人 @ 本人。 |
| `WECHAT_NO_REPLY_CHATS` | 免回复聊天，即使在静默白名单内也跳过。 |

群聊开关、免回复列表和静默名单共同生效。静默模式仍会轮询和识别截图。静默名单外和免回复列表内被跳过的消息会被标记为已处理，之后修改开关不会补发。只想看草稿时用上表的草稿命令。

## 运行中改名单和阈值

生产 Base 首次加载支持热更新的代码后，以下设置无需重启。建议一次保存完整文件。

| 改哪里 | 何时生效 |
| --- | --- |
| 工作区 `.env` 中的 `SILENT_WHITELIST` 和 `WECHAT_DRAFT_ONLY_GROUPS` | 每轮轮询读取，生成结束后再核对一次。起草期间撤销发送权限，本轮不发。仅生成群移到可发送名单也不会补发已起草的内容。显式传入进程的同名变量仍优先。 |
| DH 实例的 `live-review/<当前生产生成器版本>.json` 中的 `threshold` | 已绑定该文件的生产版在下一次起草前更新 JEV 审核阈值，沿用已加载的模型。取值大于 0 且小于 1。要让某个群只生成，请把群名放到上面的仅生成名单。 |

在运行日志查“白名单已热更新”或“线上 JEV 审核阈值已热更新”。阈值文件读不出、数值无效或其他字段也有变化时，记录错误并保留上一次有效值。实际审核阈值见本轮 `bridge.draft` 返回的 `binding.live_review.threshold`。静默总开关、群聊开关、免回复列表和配套存档仍按启动配置执行。

## 保存和回退版本

在运行 Bot 的 Mac 上双击 [切换微信版本.command](../../切换微信版本.command)，按序号选版本，直接回车退出。也可以在仓库根目录运行 `./切换微信版本.command status` 查看版本，或运行 `./切换微信版本.command previous` 切回上一版。再次执行可切回来。**选版本会启动 Bot，静默模式、白名单、群聊开关和审核选项随版本切换，可能实际发送消息。**

切换器等当前轮次释放微信界面锁，再停止本项目的 Bot。初始化成功才保存选择，后续启动沿用该版。目标启动报错或超过 6 分钟时，切换器在确认目标进程退出后尝试恢复原版。启动日志在 `data/logs/bot-switch.log`。运行中才发现的问题可手动切回。

首次接入版本管理时用 `./切换微信版本.command baseline <在用提交号> "原版"` 登记已知线上代码并设为当前版本。以后用 `./切换微信版本.command save <提交号> "说明"` 保存候选，再从菜单选择。只更新读取库、生成器或运行配置时也要保存，可沿用同一个提交号。配套内容变化时会得到独立版本号。保存和查看都不会启停 Bot。

- **配套**保存指定提交的 `src/`、`scripts/` 和 `prompts/`，以及保存时本机的微信读取包、补充提示词、DH 生成与审核源码、提示词、生成器版本、设置和 Bot 运行选项。保存旧提交时，若该提交包含 `skills/`，也会归档当时跟踪的文件。切换时先核对存档，损坏时保留运行中的 Bot。运行选项清单在 [bot_bundle.py](../../bot_bundle.py) 的 `OPTIONS`，启动时显式传入的环境变量仍优先。
- **旧存档**共用本机依赖。用 `./切换微信版本.command complete <旧存档完整提交号>` 补齐后标为**补录**。补录采用当下的本机材料，无法据提交号还原未保存的历史配置。原文件保留，运行中版本在下次启动时加载补录内容。
- **共用内容**包括启动器、Python 环境、连接地址和密钥、聊天、记忆、发送及待确认记录。切回旧版不会倒退业务数据。带训练来源证明的生成器还依赖[原路径的版本材料](DIGITAL_HUMAN_DRAFT.md#源码依赖)。请保留这些材料和本机私有存档 `backups/bot-versions/`，不要上传。数据库结构和环境依赖的变更需另行安排回退。

## 管理常驻进程

使用 LaunchAgent 前先确认当前版本和发送范围。手动在前台启动 Bot 前，先停掉已有的 Bot 常驻进程。同一个项目只允许一个 Bot 实例。实际使用的 Python、架构和进程号记录在启动日志的 `Bot 启动环境` 中。

| Bot 操作 | 仓库根目录下的命令 |
| --- | --- |
| 只生成或更新登录启动配置，不立即启动 | `scripts/install_bot_launchagent.sh install --no-start` |
| 安装并立即启动，之后登录时自动运行 | `scripts/install_bot_launchagent.sh install` |
| 检查服务 | `launchctl list \| grep com.wechat-mac-rpa.bot` |
| 查看日志 | `tail -f data/logs/bot_launchd.out.log data/logs/bot_launchd.err.log` |
| 停止并卸载 | `scripts/install_bot_launchagent.sh uninstall` |

[Bot 启动项](../../scripts/install_bot_launchagent.sh)在进程异常退出时重启，正常退出后保持停止。

## 管理后台

在仓库根目录运行 `.venv/bin/python scripts/admin.py`，打开 [本机后台](http://127.0.0.1:8766/)。后台可查看运行记录、历史报告和人工复核页面。请将包含对话、截图或提示词的页面留在本机。

仓库提供[后台启动脚本](../../scripts/admin_wrapper.sh)。以下命令仅适用于本机已另行配置 `~/Library/LaunchAgents/com.wechat-mac-rpa.admin.plist` 的情况。

```sh
# 加载和启动
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.wechat-mac-rpa.admin.plist
launchctl enable gui/$(id -u)/com.wechat-mac-rpa.admin
launchctl kickstart gui/$(id -u)/com.wechat-mac-rpa.admin
```

- 查看状态用 `launchctl list | grep com.wechat-mac-rpa.admin`。
- 重新启动用 `launchctl kickstart -k gui/$(id -u)/com.wechat-mac-rpa.admin`。
- 停止用 `launchctl bootout gui/$(id -u)/com.wechat-mac-rpa.admin`。
- 配置了日志重定向时，可用 `tail -f logs/admin-launchd.log logs/admin.log` 查看。

## 从已有记录定位问题

- 截图识别费用或空闲刷新见[微信读取库](../wechat-reader.md#静止画面与云端识别用量)。
- 有草稿但没有发出，先查 [DH 审核结果](DIGITAL_HUMAN_DRAFT.md#review-stages)，再看[目标会话与发送确认](../04-troubleshooting/TROUBLESHOOTING.md#no-send)。
- 生成和审核期间，Bot 持有微信界面锁，暂停切聊。排查卡顿时按 [`trace_id` 查询各阶段](DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录)。
