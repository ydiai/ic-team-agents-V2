"""把狀態整理成給 LLM 的「事實區塊」（數字由程式算，agent 只負責判斷與敘述）。"""
from __future__ import annotations

import datetime as dt
import json

from .calendar_util import WEEKDAY_ZH, fmt, is_workday, to_date, workdays_until
from .state import (PROVENANCE_ICON, project_cfg, project_schedule, remaining_days, spec_counts,
                    task_spec_table)


def _prov(p: str) -> str:
    return f"{PROVENANCE_ICON.get(p, '')}{p}"


def spec_lines(task: dict, only_problem: bool = False, limit: int = 99) -> list[str]:
    out = []
    for r in task_spec_table(task):
        if only_problem and r["status"] == "PASS":
            continue
        if len(out) >= limit:
            break
        cur = "—" if r["value"] is None else f"{r['value']} {r['unit']}"
        out.append(f"    - [{r['status']}] {r['name']}: 目前 {cur}（{_prov(r['provenance']) if r['provenance'] else '無量測'} {r['date']}）"
                   f" / 目標 {r['target']} @ {r['cond']}")
    return out


def task_block(task: dict, sched: dict | None, hol: dict, today: dt.date, full_specs: bool = True, limit: int = 99) -> str:
    sc = spec_counts(task)
    wd = workdays_until(today, to_date(task["due"]), hol)
    head = (f"- **{task['id']}** {task['title']} | {task['status']} | 進度 {task['progress']:.0f}% | 剩餘 {remaining_days(task)} 人天 | "
            f"due {task['due']}（還有 {wd} 個上班日）| 優先級 {task.get('priority', '-')} | spec PASS/FAIL/未量 = {sc['PASS']}/{sc['FAIL']}/{sc['UNKNOWN']}"
            f" | deps {task['deps'] or '-'} | 退件次數 {task.get('rework_count', 0)}")
    if sched and task["id"] in sched["per_task"]:
        pt = sched["per_task"][task["id"]]
        head += f" | EDF 預估完成 {pt['est_finish_workdays']} 工作天（slip {pt['slip_workdays']:+}）"
    lines = [head]
    if task.get("today_goal"):
        lines.append(f"    - 前次主管目標：{task['today_goal']}")
    lines += spec_lines(task, only_problem=not full_specs, limit=limit)
    return "\n".join(lines)


def project_header(pcfg: dict, sched: dict, today: dt.date) -> str:
    ms = "；".join(f"{m['name']} {m['date']}（T-{m['workdays_left']} 工作天{'，已過' if m['passed'] else ''}）" for m in sched["milestones"])
    e = pcfg["engineer"]
    return (f"## {pcfg['id']} [{pcfg['domain']}] {pcfg['name']}\n"
            f"- 製程：{pcfg['process']}｜階段：{pcfg['phase']}｜team FTE {pcfg['team_fte']}\n"
            f"- 里程碑：{ms}\n"
            f"- 程式計算：整體進度 {sched['overall_progress_pct']}%｜清單內剩餘 {sched['remaining_effort_days']} 人天 + 清單外工作 {sched['unlisted_days']} 人天 vs 到最終 tape-out 容量 "
            f"{sched['capacity_days']} 人天（{sched['workdays_to_final']} 個上班日×FTE×focus）→ 餘裕 {sched['slack_days']:+} 人天，系統燈號 {sched['rag_calc']}\n"
            f"- 工程師：{e['name']}，{e['title']}。習性：{e['style'].strip()}")


def digest_prev(dailies: list[dict], pid: str, compact: bool = False) -> str:
    out = []
    for d in (dailies[-1:] if compact else dailies):
        er = (d.get("engineer_reports") or {}).get(pid)
        mr = next((p for p in (d.get("manager_review") or {}).get("projects", []) if p["project_id"] == pid), None)
        asg = next((p for p in (d.get("manager_assignment") or {}).get("projects", []) if p["project_id"] == pid), None)
        if not (er or mr or asg):
            continue
        out.append(f"### {d['date']}")
        if asg:
            out.append("- 當日派工：" + "；".join(f"{a['task_id']}({a['priority']}) {a['today_goal']}" for a in asg["assignments"]))
        if er:
            out.append(f"- 工程師回報：{er['summary']}")
            for b in er.get("blockers", []):
                out.append(f"  - blocker：{b['title']}（需要 {b['needs_from']}）")
            for e in er.get("eta_confidence", []):
                out.append(f"  - ETA 信心 {e['task_id']}: {e['confidence_pct']}%｜{e['comment']}")
            if er.get("requests_to_manager"):
                out.append("  - 對主管請求：" + "；".join(er["requests_to_manager"]))
        if mr:
            out.append(f"- 主管審閱結論：{mr['verdict']}；" + "；".join(
                f"{c['task_id']}[{c['severity']}] {c['required_action']}" for c in mr["review_comments"][:6]))
        if d.get("missing_reports") and pid in d["missing_reports"]:
            out.append("- ⚠ 當日工程師沒有送出回報")
    txt = "\n".join(out) if out else "（無前幾日紀錄；今天是 kickoff 後第一次運作）"
    return txt[:1200] + "…" if compact and len(txt) > 1200 else txt


def risks_block(risks: dict, pid: str, compact: bool = False) -> str:
    rl = [r for r in risks.get(pid, []) if r.get("status") != "closed"]
    if compact:
        rl = rl[:3]
    if not rl:
        return "（目前 risk register 無 open 項目）"
    return "\n".join(f"- {r['id']} [{r['probability']}/{r['impact']}] {r['title']}｜對策：{r['mitigation']}｜owner {r['owner']}｜{r['status']}" for r in rl)


def upcoming_holidays(today: dt.date, hol: dict, days: int = 60) -> str:
    items = [f"{d.isoformat()} {n}" for d, n in sorted(hol.items()) if today <= d <= today + dt.timedelta(days=days)]
    return "；".join(items) or "（60 天內無）"


def manager_context(cfg, state, risks, date, hol, dailies, mode="assign", only=None, compact=False) -> str:
    parts = [f"# 今天是 {fmt(date)}｜Hsinchu 時間｜今天{'是' if is_workday(date, hol) else '非'}上班日",
             f"- 60 天內假日（影響排程）：{upcoming_holidays(date, hol)}",
             f"- focus factor = {cfg['org']['focus_factor']}"]
    for p in cfg["projects"]:
        pid = p["id"]
        if only and pid != only:
            continue
        ps = state["projects"][pid]
        sched = project_schedule(p, ps, date, hol, cfg["org"]["focus_factor"])
        parts.append(project_header(p, sched, date))
        parts.append("### 任務狀態（程式帳；spec 判定由程式計算）")
        open_tasks = [t for t in sorted(ps["tasks"].values(), key=lambda x: x["due"]) if t["status"] != "done"]
        for t in (open_tasks[:4] if compact else open_tasks):
            parts.append(task_block(t, sched, hol, date, full_specs=False, limit=3 if compact else 99))
        parts.append("### 近幾日紀錄\n" + digest_prev(dailies, pid, compact))
        parts.append("### Risk register\n" + risks_block(risks, pid, compact))
    return "\n\n".join(parts)


def engineer_context(cfg, state, risks, pid, date, hol, dailies, assignment: dict | None, compact=False) -> str:
    p = project_cfg(cfg, pid)
    ps = state["projects"][pid]
    sched = project_schedule(p, ps, date, hol, cfg["org"]["focus_factor"])
    parts = [f"# 今天是 {fmt(date)}（Hsinchu），上班日。你是 {p['engineer']['name']}。",
             project_header(p, sched, date)]
    if assignment:
        parts.append("## 今天主管派給你的工作（morning assignment）")
        parts.append(f"- 主管對你昨日回報的回饋：{assignment['yesterday_feedback']}")
        parts.append(f"- 專案燈號（主管）：{assignment['rag']}｜{assignment['rag_reason']}")
        for a in (assignment["assignments"][:2] if compact else assignment["assignments"]):
            parts.append(f"### {a['task_id']}（{a['priority']}）{a['today_goal']}")
            parts.append("- 驗收標準：" + "；".join(a["acceptance_criteria"]))
            parts.append("- 主管技術提示：" + "；".join(a["technical_guidance"]))
            parts.append("- 交付物：" + "；".join(a["deliverables"]))
            parts.append(f"- EOD checkpoint：{a['eod_checkpoint']}｜風險：{a['risk_if_slip']}")
            if a.get("support"):
                parts.append("- 可請求支援：" + "；".join(a["support"]))
        for m in ([] if compact else assignment.get("meetings", [])):
            parts.append(f"- 會議 {m['time']} {m['title']}：{m['agenda']}")
        for x in ([] if compact else assignment.get("manager_actions", [])):
            parts.append(f"- 主管幫你處理：{x}")
        involved = {a["task_id"] for a in assignment["assignments"]}
    else:
        parts.append("## 今天沒有收到主管派工（晨間派工未產出）。請依 due date 與 spec FAIL 自行排優先順序，並在回報中註明。")
        involved = {t["id"] for t in ps["tasks"].values() if t["status"] != "done"}
    parts.append("## 任務狀態（程式帳）")
    for t in sorted(ps["tasks"].values(), key=lambda x: x["due"]):
        if t["status"] == "done" or (compact and t["id"] not in involved):
            continue
        parts.append(task_block(t, sched, hol, date, full_specs=(t["id"] in involved), limit=6 if compact else 99))
    parts.append("## 近幾日你的回報與主管審閱\n" + digest_prev(dailies, pid, compact))
    if not compact:
        parts.append("## Risk register\n" + risks_block(risks, pid))
    return "\n\n".join(parts)


def _slim_report(rep: dict, art_chars: int = 1400) -> dict:
    r = json.loads(json.dumps(rep, ensure_ascii=False))
    for tu in r.get("task_updates", []):
        for a in tu.get("artifacts", []):
            if len(a["content"]) > art_chars:
                a["content"] = a["content"][:art_chars] + "\n...[審閱時截斷]"
    return r


def _compact_report(rep: dict) -> dict:
    r = _slim_report(rep, 400)
    for tu in r.get("task_updates", []):
        tu["work_log"] = [f"{w['time']} {w['action']}: {w['detail'][:140]}" for w in tu.get("work_log", [])]
    r.pop("hours", None)
    return r


def review_context(cfg, state, risks, date, hol, assignment, reports, fixes, tool_logs, missing, only=None, compact=False) -> str:
    parts = [f"# 晚間審閱 {fmt(date)}"]
    for p in cfg["projects"]:
        pid = p["id"]
        if only and pid != only:
            continue
        ps = state["projects"][pid]
        sched = project_schedule(p, ps, date, hol, cfg["org"]["focus_factor"])
        parts.append(project_header(p, sched, date))
        asg = next((x for x in (assignment or {}).get("projects", []) if x["project_id"] == pid), None)
        if asg:
            parts.append("### 今早派工\n" + "\n".join(
                f"- {a['task_id']}({a['priority']}) {a['today_goal']}｜驗收：{'；'.join(a['acceptance_criteria'])}" for a in asg["assignments"]))
        if pid in missing:
            parts.append("### ⚠ 工程師今天沒有送出回報（job 失敗或逾時）— 你要處理：追人、評估影響、必要時 escalate")
        elif pid in reports:
            body = (json.dumps(_compact_report(reports[pid]), ensure_ascii=False) if compact
                    else json.dumps(_slim_report(reports[pid]), ensure_ascii=False, indent=1))
            parts.append("### 工程師 EOD 回報\n```json\n" + body + "\n```")
            tl = tool_logs.get(pid) or []
            if tl:
                parts.append("### 工程師實際呼叫的工具紀錄（真實執行結果，可信）\n" + "\n".join(
                    f"- {x['tool']}: ok={x['output'].get('ok')} measures={x['output'].get('measures') or x['output'].get('stdout', '')[:300]}" for x in tl))
        if fixes.get(pid):
            parts.append("### 系統把關：程式修正/拒絕的紀錄\n" + "\n".join(f"- {n}" for n in fixes[pid]))
        parts.append("### 套用回報後的任務狀態（程式帳）")
        touched = {tu["task_id"] for tu in (reports.get(pid) or {}).get("task_updates", [])}
        for t in sorted(ps["tasks"].values(), key=lambda x: x["due"]):
            if t["status"] == "done" or (compact and t["id"] not in touched):
                continue
            parts.append(task_block(t, sched, hol, date, full_specs=True, limit=6 if compact else 99))
        parts.append("### Risk register\n" + risks_block(risks, pid, compact))
    return "\n\n".join(parts)


def weekly_context(cfg, state, risks, date, hol, dailies) -> str:
    parts = [f"# 週報 — 週五 {date.isoformat()}（ISO week {date.isocalendar()[1]}）"]
    for p in cfg["projects"]:
        pid = p["id"]
        ps = state["projects"][pid]
        sched = project_schedule(p, ps, date, hol, cfg["org"]["focus_factor"])
        parts.append(project_header(p, sched, date))
        deltas = []
        for t in ps["tasks"].values():
            h = [x for x in t["history"] if x["date"] >= (date - dt.timedelta(days=7)).isoformat()]
            if h:
                first = h[0]["progress"]
                deltas.append(f"{t['id']}: →{t['progress']:.0f}%（本週內變化起點 {first:.0f}%），status={t['status']}")
        parts.append("### 本週任務變化\n" + ("\n".join(f"- {d}" for d in deltas) or "- （無）"))
        parts.append("### 本週每日紀錄\n" + digest_prev(dailies, pid))
        parts.append("### Risk register\n" + risks_block(risks, pid))
    return "\n\n".join(parts)
