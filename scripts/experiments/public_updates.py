"""Offline, fixed-source probes for timely public facts. Never accepts chat text or URLs."""

import json
import math
import re
from datetime import datetime, timedelta, timezone

import requests
from urllib3.exceptions import HTTPError

LOCAL = timezone(timedelta(hours=8))
SOURCES = {
    "hstech": "https://qt.gtimg.cn/q=r_hkHSTECH",
    "shanghai": "https://www.weather.com.cn/weather1d/101020100.shtml",
    "hongkong": "https://data.weather.gov.hk/weatherAPI/opendata/weather.php?dataType=flw&lang=sc",
}
LIMIT = 512 * 1024


def fetch(topic):
    with requests.get(SOURCES[topic], timeout=(4, 8), allow_redirects=False, stream=True) as response:
        if response.status_code != 200:
            raise ValueError("public source unavailable")
        body = response.raw.read(LIMIT + 1, decode_content=True)
        if len(body) > LIMIT:
            raise ValueError("unexpected public response size")
        return body, datetime.now(LOCAL)


def _parse(topic, body):
    if topic == "hstech":
        data = body.decode("gb18030").split("~")
        if len(data) < 33 or data[2] != "HSTECH" or data[1] != "恒生科技指数":
            raise ValueError("wrong index")
        stamp = datetime.strptime(data[30], "%Y/%m/%d %H:%M:%S").replace(tzinfo=LOCAL)
        price, prior, change = map(float, (data[3], data[4], data[32]))
        if not (math.isfinite(price) and math.isfinite(prior) and price > 0 and prior > 0
                and abs((price / prior - 1) * 100 - change) < 0.011):
            raise ValueError("inconsistent quote")
        return stamp, {"index": "HSTECH", "level": price, "change_pct": change}, 15
    if topic == "shanghai":
        page = body.decode("utf-8")
        match = re.search(r"var\s+observe24h_data\s*=\s*", page)
        if not match:
            raise ValueError("no observation")
        obs = json.JSONDecoder().raw_decode(page, match.end())[0]["od"]
        stamp = datetime.strptime(obs["od0"], "%Y%m%d%H%M").replace(tzinfo=LOCAL)
        latest = obs["od2"][0]
        degrees = float(latest["od22"])
        if obs["od1"] != "上海" or latest["od21"] != stamp.strftime("%H") or not -50 < degrees < 60:
            raise ValueError("inconsistent weather observation")
        return stamp, {"city": "上海", "observed_celsius": degrees}, 120
    if topic == "hongkong":
        data = json.loads(body)
        stamp = datetime.fromisoformat(data["updateTime"])
        if stamp.utcoffset() != timedelta(hours=8) or not data["forecastDesc"].strip():
            raise ValueError("invalid local forecast")
        return stamp, {"city": "香港", "forecast": data["forecastDesc"]}, 360
    raise ValueError("unsupported source")


def evidence(topic, body, *, retrieved, cutoff):
    """Only expose facts observed and fetched by this cutoff. Omit stale payloads."""
    if retrieved.tzinfo is None or cutoff.tzinfo is None:
        raise ValueError("timezone required")
    if retrieved > cutoff:
        return {"error": "not_yet_retrieved"}
    try:
        stamp, facts, minutes = _parse(topic, body)
    except (ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError):
        return {"error": "invalid_source"}
    info = dict(source=SOURCES[topic], as_of=stamp.isoformat(), retrieved=retrieved.isoformat())
    if stamp > retrieved:
        return dict(info, error="future_source")
    if cutoff - stamp > timedelta(minutes=minutes) or stamp.date() != cutoff.astimezone(LOCAL).date():
        return dict(info, error="stale")
    return dict(info, facts=facts)


def lookup(topic):
    if topic not in SOURCES:
        return {"error": "unsupported_source"}
    try:
        body, fetched = fetch(topic)
    except (HTTPError, OSError, ValueError):
        return {"error": "unavailable"}
    return evidence(topic, body, retrieved=fetched, cutoff=fetched)
