"""主管 agent 與工程師 agent 的流程（prompt 組裝 → LLM → 驗證 → 套用狀態）。

預算模式（MTK_TPM_LIMIT>0，例如 Groq 免費層 8000 TPM）：
  每次請求都必須小於 TPM 上限，因此改成「每專案一次呼叫」、使用精簡 prompt 與精簡事實區塊，
  並由 LLM 層做節流。細節會比一次看全部專案時少；有額度（Dev tier）請把 MTK_TPM_LIMIT 設 0。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path

from . import briefing
from .state import (PROMPTS, apply_engineer_report, apply_manager_assignment, apply_manager_review,
                    load_daily, project_cfg, recent_dailies, save_daily)


def compact_mode() -> bool:
    return int(os.environ.get("MTK_TPM_LIMIT", "0") or 0) > 0


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _card(domain: str, sections: list[str] | None = None, cap: int | None = None) -> str:
    txt = _read(PROMPTS / "domain" / f"{domain}.md")
    if sections:
        parts = re.split(r"(?m)^## ", txt)
        keep = [("## " + p) for p in parts[1:] if any(p.startswith(s) for s in sections)]
        txt = parts[0].strip() + "\n\n" + "\n".join(keep)
    return txt[:cap] if cap else txt


def _examples(name: str) -> str:
    p = PROMPTS / "examples" / name
    if not p.exists():
        return ""
    return ("\n\n# 範例輸出（僅供格式與細節程度參考；不要照抄內容，數字與任務須依當天事實區塊）\n```json\n"
            + _read(p) + "\n```")


def manager_system(cfg: dict, only: str | None = None, compact: bool = False) -> str:
    m = cfg["org"]["manager"]
    persona = f"## 你的人設\n姓名：{m['name']}；{m['title']}；向 {m['reports_to']} 報告。\n風格：{m['style'].strip()}"
    if compact:
        doms = [project_cfg(cfg, only)["domain"]] if only else sorted({p["domain"] for p in cfg["projects"]})
        cards = "\n".join(_card(d, ["關鍵公式", "主管會問"], 1300) for d in doms)
        return "\n\n".join([_read(PROMPTS / "compact" / "culture.md"), _read(PROMPTS / "compact" / "manager.md"),
                            persona[:420], "# 領域知識\n" + cards])
    cards = "\n\n".join(_card(d) for d in sorted({p["domain"] for p in cfg["projects"]}))
    return "\n\n".join([_read(PROMPTS / "culture.md"), _read(PROMPTS / "manager.md"), persona,
                        "# 領域知識卡（你必須能用這些細節追問工程師）\n" + cards,
                        _examples("manager_assignment_example.json")])


def engineer_system(cfg: dict, pid: str, compact: bool = False) -> str:
    p = project_cfg(cfg, pid)
    e = p["engineer"]
    persona = (f"## 你的人設\n姓名：{e['name']}；{e['title']}；專案 {p['id']}：{p['name']}\n"
               f"習性：{e['style'].strip()}\n常用工具：{', '.join(p['tools'])}\n製程：{p['process']}")
    if compact:
        return "\n\n".join([_read(PROMPTS / "compact" / "culture.md"), _read(PROMPTS / "compact" / "engineer.md"),
                            persona, "# 領域知識\n" + _card(p["domain"], ["流程與工具", "常見失敗模式"], 1500)])
    return "\n\n".join([_read(PROMPTS / "culture.md"), _read(PROMPTS / "engineer.md"), persona,
                        "# 領域知識卡\n" + _card(p["domain"]),
                        _examples(f"engineer_report_{p['domain']}.json")])


def _only_cfg(cfg: dict, pid: str) -> dict:
    return {**cfg, "projects": [project_cfg(cfg, pid)]}


# ---------------------------------------------------------------------- manager
def run_assign(cfg, state, risks, date: dt.date, hol, llm) -> dict:
    dailies = recent_dailies(date, 3)
    notes: list[str] = []
    usage: dict = {}
    if compact_mode():
        briefs, projects, cross = [], [], []
        for p in cfg["projects"]:
            ctx = briefing.manager_context(cfg, state, risks, date, hol, dailies, only=p["id"], compact=True)
            user = ctx + "\n\n# 任務\n模式 A：晨間派工，只針對本專案，派 2 個 task。呼叫 submit_daily_assignment。"
            res = llm.run(role="manager_assign", system=manager_system(cfg, p["id"], True), user=user,
                          final="submit_daily_assignment", use_tools=False,
                          context=dict(cfg=_only_cfg(cfg, p["id"]), state=state, risks=risks, date=date, hol=hol))
            briefs.append(f"【{p['id']}】{res.payload['morning_brief']}")
            projects += [x for x in res.payload["projects"] if x["project_id"] == p["id"]]
            cross += res.payload.get("cross_project_notes", [])
            usage[p["id"]] = res.usage
        payload = {"morning_brief": "\n\n".join(briefs), "projects": projects, "cross_project_notes": cross}
    else:
        ctx = briefing.manager_context(cfg, state, risks, date, hol, dailies)
        user = ctx + ("\n\n# 任務\n模式 A：晨間派工。必須涵蓋全部專案；每位工程師 2~4 個 task；依事實區塊做判斷。"
                      "完成後呼叫 submit_daily_assignment。")
        res = llm.run(role="manager_assign", system=manager_system(cfg), user=user, final="submit_daily_assignment",
                      use_tools=False, context=dict(cfg=cfg, state=state, risks=risks, date=date, hol=hol))
        payload, usage = res.payload, res.usage
    seen = {p["project_id"] for p in payload["projects"]}
    for p in cfg["projects"]:
        if p["id"] not in seen:
            notes.append(f"⚠ 主管漏掉專案 {p['id']}")
    for pr in payload["projects"]:
        valid = set(state["projects"].get(pr["project_id"], {"tasks": {}})["tasks"])
        bad = [a["task_id"] for a in pr["assignments"] if a["task_id"] not in valid]
        pr["assignments"] = [a for a in pr["assignments"] if a["task_id"] in valid]
        if bad:
            notes.append(f"{pr['project_id']}: 丟棄不存在的 task {bad}")
    notes += apply_manager_assignment(state, payload, date)
    d = load_daily(date)
    d["manager_assignment"] = payload
    d["assignment_notes"] = notes
    d["usage_manager_assign"] = usage
    save_daily(date, d)
    return payload


def run_review(cfg, state, risks, date: dt.date, hol, llm, reports: dict, tool_logs: dict, usage: dict) -> dict:
    d = load_daily(date)
    assignment = d.get("manager_assignment")
    missing = [p["id"] for p in cfg["projects"] if p["id"] not in reports]
    before = {t["id"]: {"progress": t["progress"], "status": t["status"]}
              for ps in state["projects"].values() for t in ps["tasks"].values()}
    fixes: dict[str, list[str]] = {}
    for pid, rep in reports.items():
        fixes[pid] = apply_engineer_report(state, rep, date)
    rusage: dict = {}
    if compact_mode():
        overall, projs, esc, dirmsg = [], [], [], []
        for p in cfg["projects"]:
            pid = p["id"]
            ctx = briefing.review_context(cfg, state, risks, date, hol, assignment, reports, fixes, tool_logs,
                                          missing, only=pid, compact=True)
            user = ctx + "\n\n# 任務\n模式 B：晚間審閱，只針對本專案。呼叫 submit_manager_review。"
            res = llm.run(role="manager_review", system=manager_system(cfg, pid, True), user=user,
                          final="submit_manager_review", use_tools=False,
                          context=dict(cfg=_only_cfg(cfg, pid), state=state, risks=risks, date=date, hol=hol,
                                       reports=reports, missing=[m for m in missing if m == pid], fixes=fixes))
            pl = res.payload
            projs += [x for x in pl["projects"] if x["project_id"] == pid]
            overall.append(f"【{pid}】{pl['overall_comment']}")
            dirmsg.append(f"【{pid}】{pl['report_to_director']}")
            esc += pl.get("escalations", [])
            rusage[pid] = res.usage
        review = {"overall_comment": "\n\n".join(overall), "projects": projs,
                  "report_to_director": "\n".join(dirmsg), "escalations": esc}
    else:
        ctx = briefing.review_context(cfg, state, risks, date, hol, assignment, reports, fixes, tool_logs, missing)
        user = ctx + "\n\n# 任務\n模式 B：晚間審閱。逐專案審閱並呼叫 submit_manager_review。"
        res = llm.run(role="manager_review", system=manager_system(cfg), user=user, final="submit_manager_review",
                      use_tools=False, context=dict(cfg=cfg, state=state, risks=risks, date=date, hol=hol,
                                                    reports=reports, missing=missing, fixes=fixes))
        review, rusage = res.payload, res.usage
    notes = apply_manager_review(state, risks, review, date)
    d["engineer_reports"] = reports
    d["tool_logs"] = tool_logs
    d["engineer_fixes"] = fixes
    d["missing_reports"] = missing
    d["before"] = before
    d["manager_review"] = review
    d["review_notes"] = notes
    d["usage"] = {"manager_assign": d.pop("usage_manager_assign", None), "engineers": usage,
                  "manager_review": rusage}
    save_daily(date, d)
    return review


def run_weekly(cfg, state, risks, date: dt.date, hol, llm) -> dict:
    dailies = recent_dailies(date + dt.timedelta(days=1), 5)
    ctx = briefing.weekly_context(cfg, state, risks, date, hol, dailies)
    if compact_mode():
        ctx = ctx[:9000]
    user = ctx + "\n\n# 任務\n模式 C：週報。呼叫 submit_weekly_report，給處長看。"
    res = llm.run(role="manager_weekly", system=manager_system(cfg, compact=compact_mode()), user=user,
                  final="submit_weekly_report", use_tools=False,
                  context=dict(cfg=cfg, state=state, risks=risks, date=date, hol=hol))
    return res.payload


# --------------------------------------------------------------------- engineer
def run_engineer(cfg, state, risks, pid: str, date: dt.date, hol, llm) -> dict:
    compact = compact_mode()
    d = load_daily(date)
    asg_all = d.get("manager_assignment") or {}
    asg = next((p for p in asg_all.get("projects", []) if p["project_id"] == pid), None)
    ctx = briefing.engineer_context(cfg, state, risks, pid, date, hol, recent_dailies(date, 3), asg, compact=compact)
    user = ctx + (f"\n\n# 任務\n完成今天的工作，使用工具驗證，然後呼叫 submit_engineer_report（project_id={pid}, "
                  f"engineer_id={project_cfg(cfg, pid)['engineer']['id']}）。")
    res = llm.run(role=f"engineer:{pid}", system=engineer_system(cfg, pid, compact), user=user,
                  final="submit_engineer_report", use_tools=True, max_turns=8 if compact else 14,
                  context=dict(cfg=cfg, state=state, risks=risks, date=date, hol=hol, pid=pid, assignment=asg))
    rep = res.payload
    rep["project_id"] = pid
    rep["engineer_id"] = project_cfg(cfg, pid)["engineer"]["id"]
    return {"project_id": pid, "date": date.isoformat(), "report": rep, "tool_log": res.tool_log, "usage": res.usage}


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)
