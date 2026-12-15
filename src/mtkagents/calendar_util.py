"""上班日 / 倒數計算（Asia/Taipei）。"""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

WEEKDAY_ZH = "一二三四五六日"


def to_date(x) -> dt.date:
    if isinstance(x, dt.datetime):
        return x.date()
    if isinstance(x, dt.date):
        return x
    return dt.date.fromisoformat(str(x))


def today_taipei() -> dt.date:
    """今天（台北時間）；環境變數 MTK_SIM_DATE=YYYY-MM-DD 可覆蓋（回補/測試用）。"""
    override = os.environ.get("MTK_SIM_DATE")
    if override:
        return to_date(override)
    return dt.datetime.now(ZoneInfo("Asia/Taipei")).date()


def load_holidays(config_dir: Path) -> dict[dt.date, str]:
    p = Path(config_dir) / "holidays.yaml"
    if not p.exists():
        return {}
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {to_date(h["date"]): h.get("name", "") for h in data.get("holidays", [])}


def is_workday(d: dt.date, hol: dict[dt.date, str]) -> bool:
    return d.weekday() < 5 and d not in hol


def workdays_until(d: dt.date, target: dt.date, hol: dict[dt.date, str]) -> int:
    """d 之後（不含 d）到 target（含）之間的上班日數。target<=d 回傳 0。"""
    n, x = 0, d
    while x < target:
        x += dt.timedelta(days=1)
        if is_workday(x, hol):
            n += 1
    return n


def prev_workday(d: dt.date, hol: dict[dt.date, str]) -> dt.date:
    x = d - dt.timedelta(days=1)
    while not is_workday(x, hol):
        x -= dt.timedelta(days=1)
    return x


def fmt(d: dt.date) -> str:
    return f"{d.isoformat()}（週{WEEKDAY_ZH[d.weekday()]}）"
