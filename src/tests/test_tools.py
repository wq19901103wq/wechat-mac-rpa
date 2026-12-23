#!/usr/bin/env python3
"""Tools 模块单元测试 —— ToolRegistry + builtin_tools"""

from unittest.mock import patch

import pytest

from src.tools.builtin_tools import _browse_url, _get_current_time, _get_weather, _web_search, register_builtin_tools
from src.tools.tool_registry import Tool, ToolRegistry, get_registry


class TestTool:
    def test_creation(self):
        def dummy_func(x: int) -> int:
            return x * 2

        tool = Tool("double", "Double a number", {"type": "object", "properties": {"x": {"type": "integer"}}}, dummy_func)
        assert tool.name == "double"
        assert tool.description == "Double a number"

    def test_to_openai_schema(self):
        def dummy_func():
            pass

        tool = Tool("test", "desc", {"type": "object"}, dummy_func)
        schema = tool.to_openai_schema()
        assert schema["type"] == "function"
        assert schema["function"]["name"] == "test"

    def test_execute_success(self):
        def add(a: int, b: int) -> int:
            return a + b

        tool = Tool("add", "Add two numbers", {"type": "object"}, add)
        result = tool.execute('{"a": 1, "b": 2}')
        assert result == "3"

    def test_execute_empty_args(self):
        def noop() -> str:
            return "ok"

        tool = Tool("noop", "No op", {"type": "object"}, noop)
        result = tool.execute("")
        assert result == "ok"

    def test_execute_error(self):
        def fail():
            raise ValueError("boom")

        tool = Tool("fail", "Always fails", {"type": "object"}, fail)
        result = tool.execute("")
        assert "工具执行出错" in result
        assert "boom" in result


class TestToolRegistry:
    def test_register_and_get(self):
        reg = ToolRegistry()
        reg.register("foo", "foo tool", {"type": "object"}, lambda: "bar")
        assert reg.has("foo")
        tool = reg.get("foo")
        assert tool.name == "foo"

    def test_get_missing_raises(self):
        reg = ToolRegistry()
        with pytest.raises(KeyError):
            reg.get("missing")

    def test_list_tools(self):
        reg = ToolRegistry()
        reg.register("a", "A", {"type": "object"}, lambda: 1)
        reg.register("b", "B", {"type": "object"}, lambda: 2)
        assert len(reg.list_tools()) == 2

    def test_to_openai_schemas(self):
        reg = ToolRegistry()
        reg.register("x", "X", {"type": "object"}, lambda: 1)
        schemas = reg.to_openai_schemas()
        assert len(schemas) == 1
        assert schemas[0]["function"]["name"] == "x"

    def test_global_singleton(self):
        r1 = get_registry()
        r2 = get_registry()
        assert r1 is r2


class TestBuiltinTools:
    def test_get_current_time_format(self):
        result = _get_current_time()
        assert "年" in result
        assert "月" in result
        assert "日" in result

    @patch("src.tools.builtin_tools.requests.get")
    def test_get_weather_success(self, mock_get):
        mock_get.return_value.json.return_value = {
            "current_condition": [{
                "temp_C": "25",
                "lang_zh": [{"value": "晴"}],
                "humidity": "60",
                "windspeedKmph": "10",
            }]
        }
        result = _get_weather("上海")
        assert "上海" in result
        assert "25℃" in result

    def test_get_weather_empty_city(self):
        result = _get_weather("")
        assert "请提供城市名称" in result

    @patch("src.tools.builtin_tools.requests.get")
    def test_web_search_success(self, mock_get):
        mock_get.return_value.text = '''
        <li class="res-list">
            <h3><a href="https://example.com" data-mdurl="https://example.com">Example Title</a></h3>
            <p class="res-desc">This is a snippet.</p>
        </li>
        '''
        result = _web_search("test")
        assert "Example Title" in result
        assert "snippet" in result
        assert mock_get.call_args.kwargs["proxies"] == {"http": "", "https": ""}

    def test_web_search_empty_query(self):
        result = _web_search("")
        assert "请提供搜索关键词" in result

    @patch("src.tools.builtin_tools.requests.get")
    def test_browse_url_success(self, mock_get):
        mock_get.return_value.text = "<html><title>Test Page</title><body>Hello World</body></html>"
        mock_get.return_value.apparent_encoding = "utf-8"
        result = _browse_url("https://example.com")
        assert "Test Page" in result
        assert "Hello World" in result
        assert mock_get.call_args.kwargs["proxies"] == {"http": "", "https": ""}

    def test_browse_url_empty(self):
        result = _browse_url("")
        assert "请提供要浏览的链接" in result

    def test_browse_url_adds_protocol(self):
        with patch("src.tools.builtin_tools.requests.get") as mock_get:
            mock_get.return_value.text = "<html><title>T</title><body>B</body></html>"
            mock_get.return_value.apparent_encoding = "utf-8"
            _browse_url("example.com")
            assert mock_get.call_args[0][0].startswith("https://")

    def test_register_builtin_tools(self):
        registry = ToolRegistry()
        register_builtin_tools(registry)
        assert {tool["function"]["name"] for tool in registry.to_openai_schemas()} == {
            "get_current_time", "get_weather", "web_search", "browse_url", "search_in_page",
        }
