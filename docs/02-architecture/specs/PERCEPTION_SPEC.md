# Perception Module Spec

## 1. 模块职责
微信 Bot 默认使用 [BotPerceptionPipeline](../../../src/perception/bot_pipeline.py)，继承读取库的 `SmartPerceptionPipeline`。RPA [兼容入口](../../../src/perception/smart_pipeline.py) 直接导入读取库。窗口捕获、画面判断、消息提取和列表合并在 `wechat-reader` 维护。

## 2. 判定与识别

1. 校验窗口和截图。尺寸小于 800 × 600 或截图全白时，本轮不使用该画面。
2. 以最近一次成功识别的截图为基准，比较画面哈希、消息区和会话列表区的像素差异。是否调用云端还取决于缓存年龄。详见[刷新条件](../../wechat-reader.md#静止画面与云端识别用量)。
3. 需要识别时，Bot 对同一张截图并行运行本地布局解析和云端识别。读取库将本地会话坐标与识别出的聊天名、未读数和消息合并。
4. 云端识别失败时停止本轮操作，保留上次成功的比较基准供下次判断。

## 3. 调用方差异

| 调用方 | 行为 |
| --- | --- |
| 微信 Bot | 使用 `BotPerceptionPipeline`，默认不启用空会话等待。 |
| 独立采集器 | `WeChatCollector.from_default` 启用[空会话等待](../../wechat-reader.md#独立采集)，持续模式下可仅在本机检查画面。 |
| 独立截图草稿 | 直接使用读取库的 `SmartPerceptionPipeline`，不进入 Bot 轮询。 |
| 显式注入 `VisionPipeline` | 使用纯本地 OCR。默认 Bot 在云端请求失败时不会自动切换到这个实现。 |

## 4. 接口契约

### 输入
```python
from wechat_reader.perception.smart_pipeline import SmartPerceptionPipeline

pipeline = SmartPerceptionPipeline(profile, always_use_api=False, idle_on_empty_chat=False)
```

### 输出
```python
Optional[PerceptionResult]
# None 表示本轮没有可用结果，调用方应跳过操作。
```

## 5. 核心规则与约束

### 规则 1: `is_group` 在感知层唯一判断
```python
is_group = _is_group_chat_name(chat_name)  # 唯一实现点在 chat_utils
```
**下游模块不得重新判断。PerceptionResult 携带的 `is_group` 是权威值。**

### 规则 2: 私聊 sender 统一为 `chat_name`
在 `_convert_api_messages` 中：
```python
if not is_group and sender_type == SenderType.OTHER:
    sender = chat_name
```
确保私聊下游看到的是对方真实昵称，而非"对方"。

### 规则 3: 群聊 sender 校验防错
API 有时把消息内容当成 sender（连续消息无昵称时）。校验规则：
```python
if is_group and sender_type == SenderType.OTHER:
    if sender == text and len(text) > 3:
        sender = last_left_sender
```

### 规则 4: 输入框内容必须排除
API prompt 中明确要求排除截图最底部的输入框区域（未发送草稿）。

## 6. 错误处理

| 情况 | 处理 |
|------|------|
| 窗口捕获失败 | 返回 None，记录 warning |
| API 请求失败 | Bot 本轮不使用旧坐标，下次轮询重新判断。 |

## 7. 依赖关系

- 识别实现与版本由 [requirements.txt](../../../requirements.txt) 中的 `wechat-reader` 提供，配套版本使用随包保存的读取库。
- 被 `src.bot.WeChatBot` 调用
