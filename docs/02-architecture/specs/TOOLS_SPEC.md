# Tools Module Spec

## 1. 模块职责
为回放和诊断提供工具注册、查询和执行接口。微信回复可使用的查询由 [online_lookup.py](../../../src/reply/online_lookup.py) 按配置和调用预算控制。

## 2. 功能需求 (FR)

- **FR-1**: `ToolRegistry.register(name, description, parameters, func)`：注册一个新工具。
- **FR-2**: `Tool.to_openai_schema()`：转换为 OpenAI function calling schema。
- **FR-3**: `Tool.execute(arguments)`：解析 JSON 参数并调用底层函数，返回文本结果。
- **FR-4**: 内置工具注册：`get_current_time`、`get_weather`、`web_search`、`browse_url`、`search_in_page`。
- **FR-5**: 可单独创建注册表，也可用 `get_registry()` 取得共享实例。

## 3. 非功能需求 (NFR)

- **NFR-1**: 工具执行异常不得抛给 LLM 调用链，必须包装为错误字符串返回。
- **NFR-2**: 参数解析使用 `json.loads`，支持空参数 `{}`。

## 4. 接口契约

### 输入
```python
ToolRegistry().register(
    name: str,
    description: str,
    parameters: Dict[str, Any],  # JSON Schema
    func: Callable,
) -> Tool

tool.execute(arguments: str) -> str
```

### 输出
- `to_openai_schemas()` → `List[Dict]`，供 LLM `tools` 参数使用
- `execute()` → `str`，工具执行结果或错误信息

## 5. 核心规则与约束

### 规则 1: 工具执行异常内部消化
```python
try:
    args = json.loads(arguments) if arguments else {}
    result = self.func(**args)
    return str(result) if result is not None else ""
except Exception as e:
    return f"工具执行出错: {e}"  # 绝不抛异常
```

## 6. 错误处理

| 情况 | 处理 |
|------|------|
| 工具不存在 | `get(name)` 抛出 `KeyError`，可先用 `has(name)` 检查 |
| 参数 JSON 解析失败 | 返回 `"工具执行出错: ..."` |
| 底层函数抛异常 | 捕获后返回错误字符串 |

## 7. 依赖关系
- [内置工具](../../../src/tools/builtin_tools.py)复用 DH 的网页搜索、读取和页内检索实现。
- [生产回放](../../../src/benchmarks/production_replay_archive.py)使用独立的工具注册表。
- 旧生成器和设备工具见[历史源码](../../archive/README.md#rpa-c0)。
