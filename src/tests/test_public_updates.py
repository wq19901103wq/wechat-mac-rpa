import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

from scripts.experiments import public_updates as updates

NOW = datetime(2026, 5, 4, 12, 0, tzinfo=updates.LOCAL)


def quote(stamp, pct="1.00"):
    fields = [""] * 33
    fields[1:5] = ["恒生科技指数", "HSTECH", "101", "100"]
    fields[30] = stamp.strftime("%Y/%m/%d %H:%M:%S")
    fields[32] = pct
    return "~".join(fields).encode("gb18030")


def parse(topic, payload, cutoff=NOW):
    return updates.evidence(topic, payload, retrieved=NOW, cutoff=cutoff)


def test_quote_requires_matching_price_change_and_recent_source():
    assert parse("hstech", quote(NOW))["facts"]["change_pct"] == 1
    assert parse("hstech", quote(NOW, "-1"))["error"] == "invalid_source"
    assert parse("hstech", quote(NOW - timedelta(minutes=16)))["error"] == "stale"
    assert parse("hstech", quote(NOW + timedelta(seconds=1)))["error"] == "future_source"
    assert parse("hstech", quote(NOW), NOW - timedelta(days=1)) == {"error": "not_yet_retrieved"}


def test_keep_forecast_separate_from_observation():
    obs = {"od": {"od1": "上海", "od0": "202605041100", "od2": [{"od21": "11", "od22": "16.1"}]}}
    html = ("var observe24h_data = " + json.dumps(obs) + ";").encode()
    assert parse("shanghai", html)["facts"] == {"city": "上海", "observed_celsius": 16.1}
    assert parse("shanghai", html.replace(b'"11"', b'"10"'))["error"] == "invalid_source"
    body = json.dumps({"updateTime": NOW.isoformat(), "forecastDesc": "天晴"}).encode()
    assert parse("hongkong", body)["facts"] == {"city": "香港", "forecast": "天晴"}
    assert "facts" not in parse("hongkong", body, NOW + timedelta(hours=7))


@pytest.mark.parametrize("topic", updates.SOURCES)
def test_invalid_payloads_never_supply_facts(topic):
    assert parse(topic, b"no news") == {"error": "invalid_source"}


def test_fixed_https_only_and_no_redirects(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(updates.requests, "get", client)
    with pytest.raises(KeyError):
        updates.fetch("free-form chat")
    client.assert_not_called()
    response = client.return_value.__enter__.return_value
    response.status_code = 302
    with pytest.raises(ValueError):
        updates.fetch("hstech")
    assert client.call_args.kwargs["allow_redirects"] is False
    assert client.call_args.args == (updates.SOURCES["hstech"],)
    assert updates.lookup("hstech") == {"error": "unavailable"}
    assert updates.lookup("free-form chat") == {"error": "unsupported_source"}
    response.status_code = 200
    response.raw.read.return_value = b"x" * (updates.LIMIT + 1)
    with pytest.raises(ValueError):
        updates.fetch("shanghai")
    client.side_effect = updates.requests.Timeout()
    assert updates.lookup("hongkong") == {"error": "unavailable"}
