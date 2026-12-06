from __future__ import annotations
from datetime import datetime, timedelta


TS_FMT = "%Y-%m-%d %H:%M:%S"


def now() -> str:
    return datetime.now().strftime(TS_FMT)


def add_seconds(ts: str, sec: int) -> str:
    dt = datetime.strptime(ts, TS_FMT)
    return (dt + timedelta(seconds=sec)).strftime(TS_FMT)


def parse_ts(ts: str) -> datetime:
    return datetime.strptime(ts, TS_FMT)


def row(r) -> dict | None:
    return dict(r) if r else None


def rows(rs) -> list[dict]:
    return [dict(x) for x in rs]


def remaining_seconds(deadline: str | None, at: str | None = None, window_sec: int | None = None) -> int | None:
    """距悬挂截止还剩多少秒（负数=已过窗）。无截止信息时按开单时间+窗秒推算。"""
    if not deadline:
        if not at or not window_sec:
            return None
        deadline = add_seconds(at, int(window_sec))
    return int((parse_ts(deadline) - datetime.now()).total_seconds())


def ip_from_pool(network: str, host: int) -> str:
    # network like 10.33.0
    return f"{network}.{host}"
