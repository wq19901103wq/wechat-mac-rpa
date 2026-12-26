# Tick 异常深度 Troubleshooting

先从[运行日志入口](INDEX.md#logs)定位已有 tick 记录。查生成、审核或发送时直接跳到[未发送排查](#no-send)。查窗口和消息识别时按[症状速查表](#2-症状速查表)定位。

---

## 诊断流程图

```
发现异常 tick
    │
    ▼
┌─────────────────────┐
│ 1. 加载 tick JSON   │  ← python3 -c "d=json.load(open('...'))"
│    确认字段完整性   │
└─────────────────────┘
    │
    ▼
┌─────────────────────┐
│ 2. 对照症状速查表   │  ← 本文档 §2
│    定位问题类别     │
└─────────────────────┘
    │
    ├──→ 匹配到已知症状 → 查对应字段与负责模块 → 记录原因或待查项
    │
    └──→ 未匹配 → 按已有记录和源码记录问题与待查项
```

---

## 1. 加载与初步检查

### 1.1 确认 tick 文件完整

```python
import json
d = json.load(open('data/debug/tick_<timestamp>_<id>.json'))

required_fields = [
    'ocr_elements', 'layout_title_elements', 'layout_message_candidates',
    'layout_self_bubbles', 'extraction_clusters', 'extraction_messages',
    'bot_chat_name', 'bot_should_reply', 'bot_switch_reason', 'action',
    'screenshot_path'
]
missing = [f for f in required_fields if f not in d]
assert not missing, f"字段缺失: {missing}"
```

### 1.2 一键输出关键指标

```python
print(f"ocr: {len(d['ocr_elements'])} | "
      f"title: {len(d['layout_title_elements'])} | "
      f"candidates: {len(d['layout_message_candidates'])} | "
      f"self_bubbles: {len(d['layout_self_bubbles'])} | "
      f"clusters: {len(d['extraction_clusters'])} | "
      f"messages: {len(d['extraction_messages'])} | "
      f"action: {d['action']!r} | "
      f"screenshot: {'data/screenshots' in d.get('screenshot_path','')}")
```

**指标对照表：**

| ocr | title | candidates | bubbles | clusters | messages | screenshot | 含义 |
|-----|-------|-----------|---------|----------|----------|------------|------|
| 0 | 0 | 0 | 0 | >0 | 0 | /tmp/... | OCR 失败，clusters 是旧数据 |
| >0 | 0 | N | 0 | M | 0 | /tmp/... | title_y_max 过小 或 无标题元素 |
| >0 | >0 | N | K | M | 0 | /tmp/... | 消息提取逻辑失败 |
| >0 | >0 | N | K | M | >0 | data/screenshots/... | 基本正常，检查内容是否正确 |

---

## 2. 症状速查表

<a id="chat-title"></a>
### 症状 A：chat_name 为空

**识别**：`bot_chat_name == ''` 且 `layout_title_elements == []`

**可能根因**：
1. `title_y_max` 配置过小（见 §3.1）
2. OCR 未识别到标题区域（截图中窗口未激活）
3. 标题被 `_is_garbage` 过滤（含 ®/©/™/QS/① 或时间戳模式）

**快速验证**：
```python
for e in d['ocr_elements']:
    if 80 <= e['center']['y'] <= 140 and e['center']['x'] > 400:
        print(f'"{e["text"]}" y={e["center"]["y"]} x={e["center"]["x"]}')
# 如果有输出但 title_elements 为空 → title_y_max 过小
# 如果无输出 → OCR 未识别到标题
```

---

<a id="missing-messages"></a>
### 症状 B：messages 数量明显少于预期

**识别**：`extraction_messages` 数量 < `extraction_clusters` 数量，或 messages 为空但 clusters 有数据

**可能根因**：
1. `_is_noise_candidate` 过滤过严（confidence/area 阈值）
2. `_is_avatar_noise` 过滤了昵称区域元素
3. `used_self` 消耗了所有 candidates（self_bubble 检测误报）
4. 旧代码 bug：cluster[0] 被无条件当昵称后 msg_elems 为空
5. **`input_y_min` 绝对坐标失效**：窗口尺寸变化后，消息区底部内容被误判为输入框（见 §3.4）

**快速验证**：
```python
# 检查 clusters 中是否有 assigned=True 但 messages 未增加的情况
for c in d['extraction_clusters']:
    if c['nickname_assigned'] and len(c['texts']) == 1:
        print(f"BUG: cluster {c['texts']} assigned=True 但只有一个元素")
```

---

<a id="wrong-sender"></a>
### 症状 C：昵称误判（sender 不对）

**识别**：`extraction_messages` 中 sender 是对方消息内容的一部分（如 `sender='S' text='OK'`）

**可能根因**：
1. 旧代码：cluster[0] 在昵称区域内且 `len(cluster)>1` 时无条件当昵称
2. 新代码：`has_outside` 判断错误（cluster 中所有元素都在昵称区域内却被当昵称+消息）

**快速验证**：
```python
for m in d['extraction_messages']:
    if len(m['sender']) <= 2 and m['sender'] != '自己':
        print(f"疑似昵称误判: sender={m['sender']!r} text={m['text']!r}")
```

---

<a id="no-switch"></a>
### 症状 D：action='none' 但预期应有 switch

如果已经切换但切错聊天，对照同一时段的聊天列表 OCR、目标聊天和切换后的标题，再追 [界面动作](../../src/action/ui_interactor.py)。

**识别**：`action='none'`、`switch_reason='无未读项'`、但 `unread` 中有非空值

**可能根因**：
1. 唯一未读来自免回复聊天（腾讯新闻/文件传输助手）
2. `chat_list_items` 为空（左侧聊天列表解析失败）
3. 未读数对应昵称与当前聊天相同（已打开该聊天）

**快速验证**：
```python
unread = d['layout_chat_list_unread']
nicknames = d['layout_chat_list_nicknames']
for i, (u, n) in enumerate(zip(unread, nicknames)):
    if u:
        print(f"[{i}] {n!r}: unread={u!r}")
# 如果只有 "腾讯新闻" 或 "文件传输助手" → 预期行为（免回复过滤）
# 如果有其他昵称 → 检查 chat_list_items 是否为空
```

#### 已发出点击但未打开目标会话

`cliclick` 退出成功只说明命令执行完毕。排查时对照已有记录里的切聊目标、后续识别的标题和读到的消息。桌面锁定时，截图和辅助功能权限仍可能可用，但点击可能无法打开会话。

2026 年 12 月 12 日 14:35，原生 Bot 在真实界面识别出 40 个 OCR 框和 10 个会话项。三次点击前后的截图像素哈希相同，后续 tick 均未读到目标标题或消息。当时辅助功能点击预检通过，`CGSSessionScreenIsLocked=True`，前台应用为 `com.apple.loginwindow`。同日独立采集器切到 arm64 后，在锁屏时记录了窗口截图和区域截图失败。

微信意外出现在前台时，按发生时间对齐 Bot 和独立采集器各自的进程、调度记录与界面操作日志，查明唤起来源。报告恢复情况时，用会话列表、目标标题、读到的新消息和发送记录说明现有证据覆盖到哪一步。

---

<a id="no-send"></a>
### 症状 E：action='none' 但预期应有 send

先用同一 `session_id` 和 `tick_id` 查[运行流水](INDEX.md#logs)与[调用记录](../03-guides/DIGITAL_HUMAN_DRAFT.md#私有数据库调用记录)。不同进程可能出现相同的 `tick_id`。

| 观察到的现象 | 下一步查什么 |
| --- | --- |
| 没进入生成 | 查 `decision` 原因和[实际生效的发送范围](../03-guides/AUTO_BOT_GUIDE.md#启动前核对发送范围)。群聊默认关闭，开启后不要求 @。本人消息和系统通知不进入待回复列表。 |
| 生成中没切聊 | 生成和审核期间 Bot 持有界面锁。按 `trace_id` 看哪一步还在运行，并核对进程是否仍在。 |
| 已有初稿，缺少最终审核决定 | 查看 `information_review` 是否要求改稿，或 `bridge.draft` 是否失败。单独的草稿命令不会执行发送双审。 |
| 有审核调用但没发 | 查 [`bridge.review` 最终决定](../03-guides/DIGITAL_HUMAN_DRAFT.md#review-stages)。明确拦截时标记为已处理，审核请求失败时保留待回复。 |
| 审核放行，仍未确认 | 查看 `send` 的错误、会话标题和 `tick_log.send_results_json` 的逐条状态。避免在没有确认前重复提交。 |

管理后台「Tick 查看」的详情按生成顺序显示每条回复。回车执行成功或结果不明时，先显示「待确认」。[气泡确认](../../src/reply/send_confirmation.py) 复用正常轮询，只有同一会话新增的本人气泡能唯一对应到该回复时，才显示「已发出」。这不能证明对方已收到或已读。按原文匹配时只容许 OCR 在汉字与紧随的英文字母之间多识别一个半角空格。发送前已可见的本人气泡、当前可见气泡和待确认项也按此规则排除歧义。原文中的空格、数字和标点不能省略，账本保存实际发送的原文。

原消息滚出屏幕不影响新气泡的匹配。为避免把日后手动发送的同文消息认成本次回复，截图时间须在发送动作返回后 120 秒内。超时、匹配有歧义和缺少气泡证据的旧发送记录保持「待确认」。发送失败、静默跳过和未尝试分别显示。

[Bot](../../src/bot/wechat_bot.py) 在每次发送前后提交 `tick_log.send_results_json`。新记录的 `replies_sent_json` 只含气泡已确认的内容。`send_success` 为 1 表示全部确认，0 表示有明确失败或跳过且没有待确认项，NULL 表示没有整批结论。确认后在执行流水记录 `send_confirmation`，按原始轮次和条目序号关联。[发送账本](../../src/reply/sent_ledger.py) 只采纳与逐条确认明细相符的内容，未记录明细的历史批次沿用原读取规则。

出现“无法确认当前微信会话与发送目标一致”时，查看当轮目标名和发送错误。原先只判断前台应用和输入框内容，生成期间切换聊天仍可能发到别处。现在 [发送器](../../src/action/message_sender.py) 在粘贴、清空输入框及回车前用本机 Vision 读取窗口标题。目标缺失、标题不唯一、被截断或与目标不符时中止，不向云端请求标题，不自动切聊。首条未送达时保留待回复。若已有部分送达，沿用原有防重发处理，以发送记录为准。

[标题读取](../../src/action/chat_title.py)只取前台微信进程中与当前窗口位置、尺寸唯一对应的窗口编号。按分隔线裁出右侧标题，排除桌面遮挡和左侧按钮。锁屏、窗口或分隔线不唯一、标题触边或截断、列表出现重名、目标带群人数且读数不符时停止。目标中的“·”被本机读成“・”时，只有本轮云端标题与云端列表唯一完整名称一致、本机列表和实时标题也唯一对应、实时标题区域与本轮原图尺寸和像素完全一致，才接受这一处符号差异。汉字不符、仅有缓存或切换窗口后证据不足时不放行，不额外请求云端识别。

点击输入框和读取标题都使用微信接收键盘输入的窗口（`AXFocusedWindow`）。排查时对照日志里的 `focus 输入框` 坐标和当轮截图。微信浮窗可能排在窗口列表第一位，按 `window 1` 取坐标会点偏，也可能截错标题。

首条因标题核对失败时，Bot 在当前进程中记住该会话的待回复消息。同一批消息重试前先用本机 Vision 核对标题。仍无法确认时，记录“会话标题仍未确认，保留待回复，跳过重复生成”，继续轮询，遇到其他未读会话可照常切换。标题恢复、待回复消息变化或出现新的本人消息时，用最新上下文重新生成和审核，不复用旧草稿。发送前仍须核对目标。重启后首次处理沿用正常流程。

若截图中有新消息，先对照 [`GlobalStore.merge_tick`](../../src/session/global_store.py) 返回的未回复列表与 [`_reply_targets`](../../src/bot/wechat_bot.py) 选出的目标。原始消息已入库、被标为已处理、已确认发出是三个不同状态。

---

<a id="empty-ocr"></a>
### 症状 F：OCR 为空但 clusters 有旧数据

**识别**：`ocr_elements=[]`、`candidates=[]`、但 `clusters>0`

**根因**：截图失败（WeChat 未就绪/最小化/需扫码），但 extractor 使用了上一 tick 的缓存数据

**处理**：非代码 bug，检查 WeChat 窗口状态

#### 截图成功但 Vision 返回空结果

截图成功且布局日志为 `elements=0 items=0` 时，按 [修复前定位根因](../05-meta/standards/STANDARDS_TESTING_BUGS.md#修复前定位根因) 对齐 RPA 与 macOS 日志。找到 `Vision OCR 请求失败` 后，按进程和时间查 `com.apple.TextRecognition` 及 `com.apple.e5rt`，并核对实际 Python 架构。`performRequests` 失败会在坐标换算前返回空列表，未读切聊随即因无候选结束。

2026 年 12 月 12 日，在 macOS 27.2.1（`26B7131`）上用相同合成图和 Vision 请求对照（revision 3、Accurate、`zh-Hans`）。原生 arm64 返回两个坐标框。x86_64 经 Rosetta 运行时，先记录 `e5rt_e5_compiler_compile` 错误 11，随后检测器加载和方向校正器初始化失败，最终返回 `CRImageReaderError` 9 和零结果。系统日志隐藏了 E5RT 异常详情。Bot 与独立采集器共用的 Anaconda Python 3.10.9 是 x86_64。

- 11 月 21 日 04:51:39，Bot 点击未读项，04:51:47 读到目标会话。共用的 `.venv/bin/python` 链接自 7 月 17 日起指向 Anaconda。
- 11 月 29 日 12:25，系统日志记录从 macOS 26.4.1（`25E253`）升级到 27.2.1。13:33，安装日志记录 Rosetta 安装完成。
- 12 月 10 日 20:39 查到最早的检测器报错，早于 12 月 11 日的强制重置。两次系统变更之间没有同条件的 OCR 记录，尚不能确定哪一次是触发因素。
- 12 月 13 日 09:14 和 09:33，两次常规启动又用了 x86_64 的 Anaconda，均出现 Vision 错误 11。日志里有 API 未读数，但本地聊天列表为空，Bot 没有可点击的未读项。

把有效的原生 arm64 Python 写入仓库根目录 `.env` 的 `WECHAT_RPA_PYTHON`，手动、定时任务和 LaunchAgent 统一经 `run_bot.py` 读取。显式配置的解释器无法执行时，启动会报出该路径的系统错误。日后对照 `Bot 启动环境` 里的实际解释器、架构和进程号定位配置漂移。独立采集器的解释器由其 LaunchAgent 的 `ProgramArguments` 管理。

#### 原生 arm64 上间歇出现 Vision 错误 13

12 月 12 日使用同一张留档微信截图在同一 arm64 进程内对照。默认请求先返回 40 个框，下一次在 `e5rt_execution_stream_operation_create_precompiled_compute_operation_with_options` 报错 13 并返回零框。随后对同一图片启用 `setUsesCPUOnly_(True)`，返回 40 个框。CPU-only 是在该截图上复现有效的兼容路径，正式 OCR 尚未接入。错误 13 与锁屏的关系尚未证实。看到错误 13 时按该调用链定位，看到点击后目标标题没有变化时查 [桌面与切聊状态](#no-switch)。

---

<a id="screenshot-path"></a>
### 症状 G：screenshot_path 指向 /tmp 而非 data/screenshots

**识别**：`screenshot_path` 包含 `/tmp/wechat_capture` 而不是 `data/screenshots/`

**根因**：
1. **旧代码**：WindowCapture 使用固定 `/tmp/wechat_capture.png`，每次覆盖旧文件；Bot 保存后未回写路径
2. **已修复后仍出现**：Bot 保存截图时抛异常，路径未更新

**影响**：
- 无法根据 tick JSON 直接找到对应截图
- `/tmp` 下旧截图已被覆盖，彻底丢失

**快速验证**：
```python
sp = d.get('screenshot_path', '')
if '/tmp/wechat_capture' in sp:
    print(f"旧路径未更新: {sp}")
    # 尝试根据 tick 时间戳在 data/screenshots/ 中查找
    import glob, os
    tick_ts = Path(path).stem.split('_')[1]  # tick_2026-04-19T09-05-32.xxx
    candidates = glob.glob(f"data/screenshots/*{tick_ts.replace('-','').replace(':','')}*.png")
    print(f"可能匹配的截图: {candidates}")
elif 'data/screenshots' in sp and os.path.exists(sp):
    print(f"✅ 路径正确且存在: {sp}")
else:
    print(f"⚠️ 路径异常或文件不存在: {sp}")
```

<a id="capture-window"></a>
### 症状 H：微信已打开但截图失败、隐藏或提示禁止捕获

**识别**：微信已登录且窗口未最小化，但 Bot 持续报告“未能获取微信窗口画面”，或截图时微信窗口消失、系统提示禁止捕获。

**排查**：
1. 确认“屏幕录制”权限授予的是**实际启动 Bot 的应用**，而不只是常用终端。
2. 退出由 Codex、Claude Code 等自动化开发环境启动的进程，改用已授权的普通 Terminal/iTerm 或 LaunchAgent 启动。
3. 在同一启动宿主中运行 `screencapture -x /tmp/wechat-test.png`。
4. 如果系统截图也失败，先排查 macOS 权限、启动宿主和微信运行环境，不要修改项目截图逻辑。

提交问题时请附上 macOS 版本、微信版本、启动命令和实际启动宿主。此症状也可能与微信风控有关，但仅凭截图失败无法确认。

---

## 3. 深度验证方法

### 3.1 验证 title_y_max

```python
# 找出所有可能的标题元素（右侧 + y<150）
candidates = [e for e in d['ocr_elements']
              if e['center']['x'] > 400 and e['center']['y'] < 150]
for e in sorted(candidates, key=lambda x: x['center']['y']):
    print(f'"{e["text"]}" y={e["center"]["y"]}')

# 当前配置值
from src.layout.profile import PROFILE_WECHAT_MAC_1760X1280
print(f"当前 title_y_max = {PROFILE_WECHAT_MAC_1760X1280.title_y_max}")
# 如果最大标题 y > title_y_max → 需要增大配置
```

### 3.2 验证消息提取完整链路

```python
# 从 OCR → Layout → Extraction 逐步验证
print("=== OCR 右侧元素 ===")
for e in d['ocr_elements']:
    if e['center']['x'] >= 480:
        print(f'"{e["text"]}" x={e["center"]["x"]} y={e["center"]["y"]}')

print("\n=== Layout candidates ===")
for c in d['layout_message_candidates']:
    print(f'"{c["text"]}" x={c["cx"]} y={c["cy"]}')

print("\n=== Self bubbles ===")
for b in d['layout_self_bubbles']:
    print(f"x={b['x']}-{b['x']+b['w']} y={b['y']}-{b['y']+b['h']}")

print("\n=== Clusters → Messages 映射 ===")
for i, c in enumerate(d['extraction_clusters']):
    print(f"[{i}] texts={c['texts']} assigned={c['nickname_assigned']}")
    # 找出对应的消息
    msgs = [m for m in d['extraction_messages']
            if m['text'] == ' '.join(c['texts'][1:] if c['nickname_assigned'] else c['texts'])]
    if msgs:
        print(f"    → message: sender={msgs[0]['sender']!r} text={msgs[0]['text']!r}")
    else:
        print(f"    → 无对应消息 (BUG)")
```

### 3.4 验证 input_y_min（窗口尺寸适配）

```python
# 检查消息区底部是否有内容被误判为输入框
print("=== input_elements（被过滤为输入框的内容）===")
for e in d['layout_input_elements']:
    print(f'"{e["text"]}" y={e["y"]}')

print("\n=== message_candidates（消息候选）===")
for c in d['layout_message_candidates']:
    print(f'"{c["text"]}" y={c["cy"]}')

# 检查：截图高度 vs Profile 窗口高度
from pathlib import Path
from PIL import Image
img = Image.open(Path(d['screenshot_path']))
print(f"\n截图高度: {img.height}")
from src.layout.profile import PROFILE_WECHAT_MAC_1760X1280
print(f"Profile 窗口高度: {PROFILE_WECHAT_MAC_1760X1280.window_height}")
print(f"Profile input_y_min: {PROFILE_WECHAT_MAC_1760X1280.input_y_min}")
print(f"按高度比例应调整至: {int(PROFILE_WECHAT_MAC_1760X1280.input_y_min * img.height / PROFILE_WECHAT_MAC_1760X1280.window_height)}")

# 若截图高度显著大于 Profile 窗口高度，且 input_elements 中包含明显是消息的内容
# → input_y_min 绝对坐标失效，需要改为动态计算
```

### 3.3 验证 Bot 决策逻辑

```python
print("=== Bot 决策链 ===")
print(f"chat_name={d['bot_chat_name']!r}")
print(f"new_messages={d['bot_new_messages_count']}")
print(f"should_reply={d['bot_should_reply']}")
print(f"switch_reason={d['bot_switch_reason']!r}")
print(f"switch_target={d['bot_switch_target']!r}")
print(f"action={d['action']!r}")
print(f"action_error={d['action_error']!r}")

# 检查 switch 过滤链
unread = d['layout_chat_list_unread']
nicknames = d['layout_chat_list_nicknames']
print(f"\n=== 聊天列表 ===")
for u, n in zip(unread, nicknames):
    flag = "✅ 有效未读" if u and n not in {"腾讯新闻", "文件传输助手"} else "❌ 免回复/无未读"
    print(f"  {n!r}: unread={u!r} {flag}")
```

---

## 4. 未知异常：全面数据提取

如果速查表未匹配，运行以下脚本提取 tick 的全部关键数据：

```python
import json
from pathlib import Path

def analyze_tick(path: str):
    d = json.load(open(path))
    print(f"=== {Path(path).name} ===")

    # Layer 0: OCR
    print(f"\n[OCR] elements={len(d['ocr_elements'])}")
    left = [e for e in d['ocr_elements'] if e['center']['x'] < 400]
    right = [e for e in d['ocr_elements'] if e['center']['x'] >= 400]
    print(f"  左侧: {len(left)} 右侧: {len(right)}")

    # Layer 1: Layout
    print(f"\n[Layout]")
    print(f"  title: {len(d['layout_title_elements'])} elements")
    for e in d['layout_title_elements']:
        print(f"    \"{e['text']}\" y={e['y']}")
    print(f"  candidates: {len(d['layout_message_candidates'])}")
    print(f"  self_bubbles: {len(d['layout_self_bubbles'])}")
    print(f"  chat_list: {len(d['layout_chat_list_groups'])} groups")
    print(f"    nicknames={d['layout_chat_list_nicknames']}")
    print(f"    unread={d['layout_chat_list_unread']}")

    # Layer 2: Extraction
    print(f"\n[Extraction]")
    print(f"  clusters: {len(d['extraction_clusters'])}")
    for c in d['extraction_clusters']:
        print(f"    texts={c['texts']} top_x={c['top_x']} in_nick={c['in_nick_range']} assigned={c['nickname_assigned']}")
    print(f"  messages: {len(d['extraction_messages'])}")
    for m in d['extraction_messages']:
        print(f"    sender={m['sender']!r} type={m['sender_type']} text={m['text']!r}")

    # Layer 3: Bot
    print(f"\n[Bot]")
    print(f"  chat_name={d['bot_chat_name']!r}")
    print(f"  new_messages={d['bot_new_messages_count']}")
    print(f"  should_reply={d['bot_should_reply']}")
    print(f"  switch_reason={d['bot_switch_reason']!r}")
    print(f"  switch_target={d['bot_switch_target']!r}")
    print(f"  action={d['action']!r}")
    print(f"  screenshot_path={d.get('screenshot_path','')!r}")

analyze_tick("data/debug/tick_<timestamp>_<id>.json")
```

---

## 5. 根因确认后

配置问题定位到对应 `LayoutProfile`，代码问题定位到[负责模块](../02-architecture/MODULE_INDEX.md)，预期行为记录适用条件。按本机 `AGENTS.md` 处理修改。已有的真实聊天和截图留在本机私有目录。
