"""專案狀態：載入設定、初始化、spec 判定、排程風險計算、套用 agent 輸出。

設計原則：LLM 負責「工程判斷與敘述」，數字帳（進度、spec pass/fail、剩餘工時、排程餘裕）
一律由程式計算與把關，避免 agent 憑空灌水進度。
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Any

import yaml

from .calendar_util import to_date, workdays_until

ROOT = Path(os.environ.get("MTK_ROOT", Path(__file__).resolve().parents[2]))
CONFIG = ROOT / "config"
STATE = ROOT / "state"
REPORTS = ROOT / "reports"
PROMPTS = ROOT / "prompts"

VALID_STATUS = {"todo", "in_progress", "blocked", "review", "rework", "done"}
PROVENANCE_ICON = {"ngspice": "🧪", "calc": "🧪", "roleplay": "🎭", "baseline": "📎"}


# --------------------------------------------------------------------------- io
def read_json(p: Path, default=None):
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def load_config() -> dict:
    return yaml.safe_load((CONFIG / "projects.yaml").read_text(encoding="utf-8"))


def project_cfg(cfg: dict, pid: str) -> dict:
    for p in cfg["projects"]:
        if p["id"] == pid:
            return p
    raise KeyError(f"unknown project {pid}")


# ------------------------------------------------------------------- init state
def _spec(row) -> dict:
    name, op, target, unit, cond = (list(row) + [""] * 5)[:5]
    return {"name": name, "op": op, "target": target, "unit": unit or "", "cond": cond or ""}


def init_state(cfg: dict) -> dict:
    projects: dict[str, Any] = {}
    for p in cfg["projects"]:
        tasks = {}
        for t in p["tasks"]:
            measured = {}
            for name, value, unit, date in t.get("measured", []):
                measured[name] = {
                    "value": value, "unit": unit or "", "date": str(to_date(date)),
                    "provenance": "baseline", "condition": "前週基準值（kickoff 時匯入）",
                    "run_id": "", "log_path": "",
                }
            tasks[t["id"]] = {
                "id": t["id"], "project_id": p["id"], "title": t["title"], "phase": t.get("phase", ""),
                "effort_days": float(t["effort_days"]), "progress": float(t["progress"]),
                "status": t["status"], "due": str(to_date(t["due"])), "deps": t.get("deps", []),
                "specs": [_spec(r) for r in t.get("specs", [])], "measured": measured,
                "priority": "P2", "today_goal": "", "history": [], "rework_count": 0,
            }
        projects[p["id"]] = {"tasks": tasks}
    return {"version": 1, "last_updated": None, "projects": projects}


def load_state(cfg: dict) -> dict:
    s = read_json(STATE / "tasks.json")
    if s is None:
        s = init_state(cfg)
        write_json(STATE / "tasks.json", s)
    return s


def save_state(state: dict, date: dt.date) -> None:
    state["last_updated"] = date.isoformat()
    write_json(STATE / "tasks.json", state)


def load_risks() -> dict:
    return read_json(STATE / "risks.json", {}) or {}


def save_risks(r: dict) -> None:
    write_json(STATE / "risks.json", r)


def daily_path(date: dt.date) -> Path:
    return STATE / "daily" / f"{date.isoformat()}.json"


def load_daily(date: dt.date) -> dict:
    return read_json(daily_path(date), {"date": date.isoformat()}) or {"date": date.isoformat()}


def save_daily(date: dt.date, d: dict) -> None:
    write_json(daily_path(date), d)


def recent_dailies(date: dt.date, n: int = 3) -> list[dict]:
    d = STATE / "daily"
    if not d.exists():
        return []
    files = sorted(p for p in d.glob("*.json") if p.stem < date.isoformat())
    return [json.loads(p.read_text(encoding="utf-8")) for p in files[-n:]]


# --------------------------------------------------------------------- specs
def target_str(spec: dict) -> str:
    op, t, u = spec["op"], spec["target"], spec.get("unit", "")
    if op == "between":
        return f"{t[0]} ~ {t[1]} {u}".strip()
    return f"{op} {t} {u}".strip()


def spec_status(spec: dict, measured: dict) -> str:
    m = measured.get(spec["name"])
    if not m:
        return "UNKNOWN"
    v, op, t = m["value"], spec["op"], spec["target"]
    try:
        ok = {
            ">=": lambda: v >= t, "<=": lambda: v <= t,
            "==": lambda: abs(v - t) < 1e-9, "between": lambda: t[0] <= v <= t[1],
        }[op]()
    except Exception:
        return "UNKNOWN"
    return "PASS" if ok else "FAIL"


def task_spec_table(task: dict) -> list[dict]:
    rows = []
    for s in task["specs"]:
        m = task["measured"].get(s["name"])
        rows.append({
            "name": s["name"], "target": target_str(s), "cond": s.get("cond", ""),
            "value": (m["value"] if m else None), "unit": (m["unit"] if m else s.get("unit", "")),
            "date": (m["date"] if m else ""), "provenance": (m["provenance"] if m else ""),
            "status": spec_status(s, task["measured"]),
        })
    return rows


def spec_counts(task: dict) -> dict:
    c = {"PASS": 0, "FAIL": 0, "UNKNOWN": 0}
    for r in task_spec_table(task):
        c[r["status"]] += 1
    return c


# --------------------------------------------------------- schedule arithmetic
def remaining_days(task: dict) -> float:
    if task["status"] == "done":
        return 0.0
    return round(task["effort_days"] * (1 - task["progress"] / 100.0), 2)


def project_schedule(pcfg: dict, pstate: dict, today: dt.date, hol: dict, focus: float) -> dict:
    """Earliest-deadline-first 負載檢查 + 對最終 tape-out 的餘裕。"""
    tasks = [t for t in pstate["tasks"].values() if t["status"] != "done"]
    fte = float(pcfg.get("team_fte", 1.0))
    u = float(pcfg.get("unlisted_load_pct", 0.0))
    rate = fte * focus * (1 - u)  # 每個上班日可投入「清單內任務」的人天
    cum = 0.0
    per_task = {}
    for t in sorted(tasks, key=lambda x: x["due"]):
        cum += remaining_days(t)
        finish_wd = cum / rate if rate else 999
        wd_due = workdays_until(today, to_date(t["due"]), hol)
        per_task[t["id"]] = {
            "workdays_to_due": wd_due, "est_finish_workdays": round(finish_wd, 1),
            "slip_workdays": round(finish_wd - wd_due, 1), "remaining_days": remaining_days(t),
        }
    final = max(to_date(m["date"]) for m in pcfg["milestones"])
    wd_final = workdays_until(today, final, hol)
    remaining = sum(remaining_days(t) for t in tasks)
    capacity = wd_final * fte * focus
    unlisted = capacity * u
    slack = round(capacity - unlisted - remaining, 1)
    ratio = slack / capacity if capacity else -1
    rag = "R" if slack < 0 else ("Y" if ratio < 0.15 else "G")
    ms = []
    for m in pcfg["milestones"]:
        md = to_date(m["date"])
        ms.append({"name": m["name"], "date": md.isoformat(),
                   "workdays_left": workdays_until(today, md, hol), "passed": md < today})
    total_eff = sum(t["effort_days"] for t in pstate["tasks"].values()) or 1
    done_eff = sum(t["effort_days"] * t["progress"] / 100 for t in pstate["tasks"].values())
    return {
        "milestones": ms, "workdays_to_final": wd_final, "remaining_effort_days": round(remaining, 1),
        "capacity_days": round(capacity, 1), "unlisted_days": round(unlisted, 1), "slack_days": slack, "rag_calc": rag,
        "overall_progress_pct": round(100 * done_eff / total_eff, 1), "per_task": per_task,
    }


# ------------------------------------------------------- applying agent output
class Applied(dict):
    """套用結果（含被程式修正/拒絕的紀錄，會寫進報告）。"""


def _next_task_id(pstate: dict) -> str:
    ids = list(pstate["tasks"].keys())
    prefix = ids[0].split("-")[0]
    nums = [int(re.sub(r"\D", "", i.split("-")[1])) for i in ids]
    return f"{prefix}-{max(nums) + 1}"


def apply_manager_assignment(state: dict, payload: dict, date: dt.date) -> list[str]:
    notes: list[str] = []
    for pr in payload.get("projects", []):
        ps = state["projects"].get(pr["project_id"])
        if not ps:
            notes.append(f"忽略未知專案 {pr['project_id']}")
            continue
        for a in pr.get("assignments", []):
            t = ps["tasks"].get(a["task_id"])
            if not t:
                notes.append(f"忽略未知任務 {a['task_id']}")
                continue
            t["priority"] = a.get("priority", "P2")
            t["today_goal"] = a.get("today_goal", "")
            if t["status"] == "todo":
                t["status"] = "in_progress"
        for nt in pr.get("new_tasks", [])[:2]:
            try:
                tid = _next_task_id(ps)
                ps["tasks"][tid] = {
                    "id": tid, "project_id": pr["project_id"], "title": nt["title"],
                    "phase": nt.get("phase", ""), "effort_days": float(nt["effort_days"]), "progress": 0.0,
                    "status": "in_progress", "due": str(to_date(nt["due"])), "deps": nt.get("deps", []),
                    "specs": [_spec([s["name"], s["op"], s["target"], s.get("unit", ""), s.get("cond", "")])
                              for s in nt.get("specs", [])],
                    "measured": {}, "priority": "P1", "today_goal": nt.get("reason", ""),
                    "history": [], "rework_count": 0, "created": date.isoformat(), "created_reason": nt.get("reason", ""),
                }
                notes.append(f"{pr['project_id']} 新增任務 {tid}：{nt['title']}")
            except Exception as e:  # noqa: BLE001
                notes.append(f"新增任務失敗：{e}")
    return notes


def apply_engineer_report(state: dict, rep: dict, date: dt.date) -> list[str]:
    """套用工程師回報；回傳被程式「修正」的紀錄。"""
    notes: list[str] = []
    ps = state["projects"].get(rep.get("project_id"))
    if not ps:
        return [f"未知專案 {rep.get('project_id')}"]
    for tu in rep.get("task_updates", []):
        t = ps["tasks"].get(tu["task_id"])
        if not t:
            notes.append(f"忽略未知任務 {tu['task_id']}")
            continue
        # 1) metrics → measured
        for m in tu.get("metrics", []):
            t["measured"][m["name"]] = {
                "value": m["value"], "unit": m.get("unit", ""), "date": date.isoformat(),
                "provenance": m.get("provenance", "roleplay"), "condition": m.get("condition", ""),
                "run_id": m.get("run_id", ""), "log_path": m.get("log_path", ""),
            }
        # 2) progress：不可倒退、單日上限（工程師再拼也有物理極限）
        old = t["progress"]
        new = float(tu.get("progress_after", old))
        cap_daily = max(2.0, 100.0 / t["effort_days"] * 1.6)  # 1.6 倍速（加班/平行）
        if new < old:
            notes.append(f"{t['id']} 進度不得倒退（{old}→{new}），維持 {old}")
            new = old
        if new - old > cap_daily:
            notes.append(f"{t['id']} 單日進度上限 {cap_daily:.1f}%，回報 +{new - old:.1f}% 已被截斷")
            new = old + cap_daily
        new = min(new, 100.0)
        status = tu.get("status", t["status"])
        if status not in VALID_STATUS:
            status = t["status"]
        # 3) done 需 100% 且 spec 無 FAIL/UNKNOWN
        sc = spec_counts(t)
        if status == "done" and (new < 100 or sc["FAIL"] or sc["UNKNOWN"]):
            notes.append(f"{t['id']} 回報 done，但 progress={new:.0f}% / spec FAIL={sc['FAIL']} UNKNOWN={sc['UNKNOWN']}，改為 review")
            status = "review"
            new = min(new, 95.0)
        if sc["FAIL"] and new >= 100 and status != "done":
            new = 95.0
        t["progress"] = round(new, 1)
        t["status"] = status
        t["history"].append({"date": date.isoformat(), "progress": t["progress"], "status": status})
        t["history"] = t["history"][-30:]
    return notes


def apply_manager_review(state: dict, risks: dict, payload: dict, date: dt.date) -> list[str]:
    notes: list[str] = []
    for pr in payload.get("projects", []):
        pid = pr["project_id"]
        ps = state["projects"].get(pid)
        if not ps:
            continue
        for tv in pr.get("task_verdicts", []):
            t = ps["tasks"].get(tv["task_id"])
            if not t:
                continue
            if tv["verdict"] == "rework":
                cap = tv.get("progress_cap")
                if cap is not None and cap < t["progress"]:
                    notes.append(f"{t['id']} 主管退件：進度 {t['progress']}% → {cap}%（{tv.get('reason', '')}）")
                    t["progress"] = float(cap)
                t["status"] = "rework"
                t["rework_count"] = t.get("rework_count", 0) + 1
            elif tv["verdict"] == "hold":
                t["status"] = "blocked"
            elif tv["verdict"] == "accept" and t["status"] in ("review", "rework"):
                sc = spec_counts(t)
                if t["progress"] >= 100 and not sc["FAIL"] and not sc["UNKNOWN"]:
                    t["status"] = "done"
                else:
                    t["status"] = "in_progress"
        rl = risks.setdefault(pid, [])
        for ru in pr.get("risk_updates", []):
            ex = next((r for r in rl if r["id"] == ru["id"]), None)
            rec = {**ru, "updated": date.isoformat()}
            if ex:
                ex.update(rec)
            else:
                rec["opened"] = date.isoformat()
                rl.append(rec)
    return notes


def snapshot(state: dict) -> dict:
    return copy.deepcopy(state)
