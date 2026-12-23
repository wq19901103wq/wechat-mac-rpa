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
| 启动已选版本 | `.venv/bin/python run_bot.py` | 开始轮询，可能自动发送 |
| 切换或回退 | [切换微信 Bot 版本](../../README.md#切换微信-bot-版本) | 菜单选择和 `previous` 都会启动目标版本，原来暂停也一样 |

## 确认配置从哪里来

- **工作区**　首次安装见[快速开始](../../README.md#快速开始)。Bot 从 `config/digital_human.json` 读取 DH 路径和实例。未固定 `generator_ref` 时，起草前读取 `production_gen`。
- **配套存档**　Bot 使用 `backups/bot-versions/<版本号>/bundle/` 内的配置、读取库、DH 源码、生成器和提示词。只改工作区或重启不会更新存档。改审核提示词后也要另存并选用新版本。密钥、历史与发送记录仍共用，详见[源码依赖](DIGITAL_HUMAN_DRAFT.md#源码依赖)。
- **环境变量**　进程显式传入的值优先。其余选项按 [bot_bundle.py](../../bot_bundle.py) 的 `OPTIONS` 读取，配套选项取自保存时的环境文件。独立草稿脚本读取工作区配置，不跟随 Bot 菜单的选择。

## 启动前核对发送范围

| 配置 | 实际作用 |
| --- | --- |
| `WECHAT_SILENT_MODE=1` | 非白名单聊天在生成前跳过。白名单为空时，没有聊天可通过此检查。 |
| `SILENT_WHITELIST` | 逗号分隔的例外名单。静默时名单内仍可能发送，关闭静默后此名单不限制发送范围。 |
| `WECHAT_GROUP_REPLY_ENABLED=1` | 允许群聊进入回复流程，默认关闭。开启后不要求有人 @ 本人。 |
| `WECHAT_NO_REPLY_CHATS` | 免回复聊天，即使在静默白名单内也跳过。 |

群聊开关、免回复列表和静默名单共同生效。静默模式仍会轮询和识别截图。静默名单外和免回复列表内被跳过的消息会被标记为已处理，之后修改开关不会补发。只想看草稿时用上表的草稿命令。

## 从已有记录定位问题

- 截图识别费用或空闲刷新见[微信读取库](../wechat-reader.md#静止画面与云端识别用量)。
- 有草稿但没有发出，先查 [DH 审核结果](DIGITAL_HUMAN_DRAFT.md#review-stages)，再看[目标会话与发送确认](../04-troubleshooting/TROUBLESHOOTING.md#no-send)。
- 生成和审核期间，Bot 持有微信界面锁，暂停切聊。排查卡顿时按 [`trace_id` 查询各阶段](DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录)。
