"""把結構化輸出渲染成 Markdown 報告（GitHub 上直接可讀）。"""
from __future__ import annotations

import datetime as dt

from .calendar_util import fmt
from .state import (PROVENANCE_ICON, REPORTS, project_cfg, project_schedule, remaining_days, spec_counts,
                    task_spec_table)

LEGEND = ("> 數字來源圖例：🧪 = 本次真的執行了 ngspice / Python（可信、可重現；ngspice 為無 PDK 的 behavioral sanity check）｜"
          "🎭 = 工程師角色扮演的合理推估（模擬 Spectre/PrimeTime/Calibre 等結果，**非真實 EDA 輸出**）｜📎 = kickoff 基準值\n")
RAG = {"G": "🟢", "Y": "🟡", "R": "🔴"}
SEV = {"blocker": "⛔", "major": "🔶", "minor": "🔹", "nit": "▫️"}
VERDICT = {"ACCEPT": "✅ ACCEPT", "ACCEPT_WITH_COMMENTS": "✅ ACCEPT（附意見）", "REWORK": "❌ REWORK", "ESCALATE": "🚨 ESCALATE"}
STAT = {"PASS": "✅", "FAIL": "❌", "UNKNOWN": "❔"}


def _bullets(items) -> str:
    return "\n".join(f"- {x}" for x in items) if items else "- （無）"


def _cell(s) -> str:
    return str(s).replace("|", "\\|").replace("\n", "<br>")


def spec_table_md(task: dict) -> str:
    rows = ["| 狀態 | Spec | 目標 | 目前值 | 來源 | 條件 |", "|---|---|---|---|---|---|"]
    for r in task_spec_table(task):
        cur = "—" if r["value"] is None else f"{r['value']} {r['unit']}"
        rows.append(f"| {STAT[r['status']]} | {r['name']} | {_cell(r['target'])} | {cur} | "
                    f"{PROVENANCE_ICON.get(r['provenance'], '')} {r['date']} | {_cell(r['cond'])} |")
    return "\n".join(rows) if task["specs"] else "（此任務無量化 spec）"


# ---------------------------------------------------------------- 晨間派工
def render_assignment(payload: dict, cfg: dict, state: dict, date: dt.date, hol: dict, notes: list[str]) -> str:
    L = [f"# ☀️ 晨間派工 — {fmt(date)}", f"**主管：{cfg['org']['manager']['name']}**　{cfg['org']['manager']['title']}", "", LEGEND,
         "## 晨會開場", payload["morning_brief"], ""]
    if payload.get("cross_project_notes"):
        L += ["**跨專案注意事項**", _bullets(payload["cross_project_notes"]), ""]
    for pr in payload["projects"]:
        p = project_cfg(cfg, pr["project_id"])
        ps = state["projects"][p["id"]]
        sched = project_schedule(p, ps, date, hol, cfg["org"]["focus_factor"])
        ms = "｜".join(f"{m['name']} **T-{m['workdays_left']}**（{m['date']}）" for m in sched["milestones"] if not m["passed"])
        L += [f"---\n## {RAG[pr['rag']]} {p['id']} · {p['name']}",
              f"**工程師**：{p['engineer']['name']}（{p['engineer']['title']}）｜**製程**：{p['process']}｜**階段**：{p['phase']}",
              f"**里程碑倒數（上班日）**：{ms}",
              f"**程式計算排程**：整體進度 {sched['overall_progress_pct']}%｜清單內剩餘 {sched['remaining_effort_days']} + 清單外 {sched['unlisted_days']} 人天 / 容量 {sched['capacity_days']} 人天 → "
              f"餘裕 **{sched['slack_days']:+}** 人天（系統燈號 {RAG[sched['rag_calc']]}）",
              f"**主管判斷燈號**：{RAG[pr['rag']]} {pr['rag_reason']}", "",
              "### 對昨日回報的回饋", pr["yesterday_feedback"], ""]
        for a in pr["assignments"]:
            t = ps["tasks"][a["task_id"]]
            L += [f"### {a['priority']} · {a['task_id']} {t['title']}",
                  f"- **今日目標**：{a['today_goal']}",
                  f"- **目前**：進度 {t['progress']:.0f}%｜剩餘 {remaining_days(t)} 人天｜due {t['due']}",
                  "- **驗收標準**：", *[f"  - {x}" for x in a["acceptance_criteria"]],
                  "- **技術指引**：", *[f"  - {x}" for x in a["technical_guidance"]],
                  "- **交付物**：", *[f"  - {x}" for x in a["deliverables"]],
                  f"- **EOD checkpoint**：{a['eod_checkpoint']}",
                  f"- **支援**：{'；'.join(a.get('support', [])) or '—'}",
                  f"- **若 slip**：{a['risk_if_slip']}", "",
                  "<details><summary>Spec 現況（程式判定）</summary>\n", spec_table_md(t), "\n</details>\n"]
        if pr.get("meetings"):
            L += ["### 今日會議", "| 時間 | 會議 | 與會 | 議程 |", "|---|---|---|---|"]
            L += [f"| {m['time']} | {_cell(m['title'])} | {_cell('、'.join(m.get('attendees', [])))} | {_cell(m['agenda'])} |" for m in pr["meetings"]]
            L.append("")
        if pr.get("manager_actions"):
            L += ["### 主管自己要處理", _bullets(pr["manager_actions"]), ""]
        if pr.get("new_tasks"):
            L += ["### 新增任務", *[f"- **{n['title']}**（{n['effort_days']} 人天，due {n['due']}）：{n['reason']}" for n in pr["new_tasks"]], ""]
    if notes:
        L += ["---", "### 系統備註", _bullets(notes)]
    return "\n".join(L)


# --------------------------------------------------------- 工程師 EOD 回報
def render_engineer(rep: dict, tool_log: list, fixes: list[str], cfg: dict, state: dict, before: dict, date: dt.date) -> str:
    p = project_cfg(cfg, rep["project_id"])
    ps = state["projects"][p["id"]]
    e = p["engineer"]
    h = rep.get("hours") or {}
    L = [f"# 🛠️ 工程師 EOD 回報 — {p['id']} · {e['name']} — {fmt(date)}", f"**{e['title']}**｜{p['name']}", "", LEGEND,
         "## 摘要", rep["summary"], ""]
    if h:
        L.append("**工時**：" + "｜".join(f"{k} {v}h" for k, v in h.items()) + f"｜合計 {sum(h.values()):.1f}h\n")
    L += ["## 進度總覽", "| Task | 狀態 | 進度（今日） | 到期 |", "|---|---|---|---|"]
    for tu in rep["task_updates"]:
        t = ps["tasks"].get(tu["task_id"])
        if not t:
            continue
        b = before.get(t["id"], {})
        L.append(f"| {t['id']} {_cell(t['title'])} | {b.get('status', '?')} → **{t['status']}** | "
                 f"{b.get('progress', '?')}% → **{t['progress']}%**（回報 {tu['progress_after']}%） | {t['due']} |")
    L.append("")
    if fixes:
        L += ["> ⚠️ **系統把關（進度/狀態被程式修正）**", *[f"> - {x}" for x in fixes], ""]
    for tu in rep["task_updates"]:
        t = ps["tasks"].get(tu["task_id"])
        if not t:
            continue
        L += [f"---\n## {t['id']} {t['title']}", "### 工作紀錄",
              "| 時間 | 工具 | 動作 | 細節 |", "|---|---|---|---|"]
        L += [f"| {w['time']} | {_cell(w.get('tool', ''))} | {_cell(w['action'])} | {_cell(w['detail'])} |" for w in tu["work_log"]]
        if tu.get("findings"):
            L += ["", "### 分析 / Root cause", _bullets(tu["findings"])]
        if tu.get("design_changes"):
            L += ["", "### 設計變更", "| Block | 變更 | 原因 | 預期影響 |", "|---|---|---|---|"]
            L += [f"| {_cell(d['block'])} | {_cell(d['change'])} | {_cell(d['reason'])} | {_cell(d.get('expected_impact', ''))} |" for d in tu["design_changes"]]
        if tu.get("metrics"):
            L += ["", "### 今日量測 / 結果", "| 指標 | 值 | 條件 | 來源 | Run ID / Log |", "|---|---|---|---|---|"]
            for m in tu["metrics"]:
                L.append(f"| {_cell(m['name'])} | **{m['value']} {m['unit']}** | {_cell(m['condition'])} | "
                         f"{PROVENANCE_ICON.get(m['provenance'], '')} {m['provenance']} | {_cell((m.get('run_id') or '') + ' ' + (m.get('log_path') or ''))} |")
        L += ["", "### Spec 對照（套用今日結果後）", spec_table_md(t)]
        for a in tu.get("artifacts", []):
            L += ["", f"**📄 {a['filename']}**" + (f" — {a['note']}" if a.get("note") else ""), f"```{a['language']}", a["content"].rstrip(), "```"]
    if rep.get("blockers"):
        L += ["---", "## 🚧 Blockers", "| 問題 | 影響 | 需要誰 | Workaround | 需要時間 |", "|---|---|---|---|---|"]
        L += [f"| {_cell(b['title'])} | {_cell(b['impact'])} | {_cell(b['needs_from'])} | {_cell(b.get('workaround', ''))} | {_cell(b.get('needed_by', ''))} |" for b in rep["blockers"]]
    for title, key in [("需要主管決策", "decisions_needed"), ("風險", "risks"), ("工具鏈 / 環境問題", "toolchain_issues"),
                       ("對主管的請求", "requests_to_manager")]:
        if rep.get(key):
            L += ["", f"## {title}", _bullets(rep[key])]
    if rep.get("eta_confidence"):
        L += ["", "## ETA 信心", "| Task | Due | 信心 | 說明 |", "|---|---|---|---|"]
        L += [f"| {e_['task_id']} | {e_.get('due', '')} | {e_['confidence_pct']:.0f}% | {_cell(e_['comment'])} |" for e_ in rep["eta_confidence"]]
    L += ["", "## 明日計畫", *[f"- **{x['task_id']}**：{x['plan']}" for x in rep["tomorrow_plan"]]]
    if tool_log:
        L += ["", "## 🧪 真實工具執行紀錄"]
        for x in tool_log:
            body = x["input"].get("netlist") or x["input"].get("code") or ""
            out = x["output"]
            res = out.get("measures") or out.get("stdout") or out.get("error") or ""
            L += [f"<details><summary><b>{x['tool']}</b> — ok={out.get('ok')} — {x['input'].get('purpose', '')}</summary>\n",
                  "```spice" if x["tool"] == "run_ngspice" else "```python", body.rstrip(), "```", "**結果**", "```", str(res)[:1500], "```", "</details>"]
    return "\n".join(L)


# ------------------------------------------------------------- 晚間審閱
def render_review(review: dict, cfg: dict, state: dict, date: dt.date, hol: dict, missing: list[str], notes: list[str]) -> str:
    L = [f"# 🔍 主管晚間審閱 — {fmt(date)}", f"**{cfg['org']['manager']['name']}**", "", "## 總評", review["overall_comment"], ""]
    for pr in review["projects"]:
        p = project_cfg(cfg, pr["project_id"])
        ps = state["projects"][p["id"]]
        sched = project_schedule(p, ps, date, hol, cfg["org"]["focus_factor"])
        L += [f"---\n## {p['id']} · {p['engineer']['name']} — {VERDICT[pr['verdict']]}",
              f"餘裕 **{sched['slack_days']:+}** 人天｜整體進度 {sched['overall_progress_pct']}%｜系統燈號 {RAG[sched['rag_calc']]}",
              "### 審閱意見", "| 嚴重度 | Task | 意見 | 明天要補 |", "|---|---|---|---|"]
        L += [f"| {SEV[c['severity']]} {c['severity']} | {c['task_id']} | {_cell(c['comment'])} | {_cell(c['required_action'])} |" for c in pr["review_comments"]]
        if pr.get("task_verdicts"):
            L += ["", "### Task 判定", *[f"- **{v['task_id']}** → `{v['verdict']}`" + (f"（進度壓回 ≤{v['progress_cap']}%）" if v.get('progress_cap') is not None else "") + f"：{v['reason']}" for v in pr["task_verdicts"]]]
        L += ["", "### 排程預測", pr["schedule_forecast"]]
        if pr.get("risk_updates"):
            L += ["", "### Risk register 更新", "| ID | 風險 | 機率 | 衝擊 | 對策 | Owner | 狀態 |", "|---|---|---|---|---|---|---|"]
            L += [f"| {r['id']} | {_cell(r['title'])} | {r['probability']} | {r['impact']} | {_cell(r['mitigation'])} | {_cell(r['owner'])} | {r['status']} |" for r in pr["risk_updates"]]
        if pr.get("next_day_focus"):
            L += ["", "### 明日重點", _bullets(pr["next_day_focus"])]
        if pr.get("coaching"):
            L += ["", f"**Coaching**：{pr['coaching']}"]
    if missing:
        L += ["---", f"⚠️ 未收到回報的專案：{', '.join(missing)}"]
    if review.get("escalations"):
        L += ["", "## 🚨 Escalations", _bullets(review["escalations"])]
    L += ["", "## 📨 給處長的簡訊", "> " + review["report_to_director"].replace("\n", "\n> ")]
    if notes:
        L += ["", "### 系統備註", _bullets(notes)]
    return "\n".join(L)


def render_weekly(w: dict, cfg: dict) -> str:
    L = [f"# 📈 週報（給處長）— {w['week']}", "", f"**{w['headline']}**", ""]
    for pr in w["projects"]:
        p = project_cfg(cfg, pr["project_id"])
        L += [f"## {RAG[pr['rag']]} {p['id']} · {p['name']}（tape-out 信心 {pr['tapeout_confidence_pct']:.0f}%）",
              "**成果**", _bullets(pr["achievements"]), "**落差**", _bullets(pr["misses"]), "**下週**", _bullets(pr["next_week"])]
        if pr.get("asks"):
            L += ["**需要支援**", _bullets(pr["asks"])]
        L.append("")
    L += ["## 前幾大風險", _bullets(w["top_risks"])]
    if w.get("decisions_needed_from_director"):
        L += ["", "## 需要處長決策", _bullets(w["decisions_needed_from_director"])]
    return "\n".join(L)


# ----------------------------------------------------------------- dashboard
def render_dashboard(cfg: dict, state: dict, risks: dict, date: dt.date, hol: dict) -> str:
    L = [f"# 📊 專案 Dashboard — 更新於 {fmt(date)}", "",
         "| 專案 | 領域 | 階段 | 整體進度 | 剩餘人天 | 餘裕 | 燈號 | 下個里程碑 |", "|---|---|---|---|---|---|---|---|"]
    for p in cfg["projects"]:
        s = project_schedule(p, state["projects"][p["id"]], date, hol, cfg["org"]["focus_factor"])
        nxt = next((m for m in s["milestones"] if not m["passed"]), None)
        L.append(f"| {p['id']} | {p['domain']} | {_cell(p['phase'])} | {s['overall_progress_pct']}% | {s['remaining_effort_days']} | {s['slack_days']:+} | "
                 f"{RAG[s['rag_calc']]} | {nxt['name'] + ' T-' + str(nxt['workdays_left']) if nxt else '—'} |")
    for p in cfg["projects"]:
        ps = state["projects"][p["id"]]
        s = project_schedule(p, ps, date, hol, cfg["org"]["focus_factor"])
        L += ["", f"## {p['id']} {p['name']}", "| Task | 狀態 | 進度 | Due | Spec P/F/? | EDF slip |", "|---|---|---|---|---|---|"]
        for t in sorted(ps["tasks"].values(), key=lambda x: x["due"]):
            c = spec_counts(t)
            sl = s["per_task"].get(t["id"], {}).get("slip_workdays", "—")
            L.append(f"| {t['id']} {_cell(t['title'])} | {t['status']} | {t['progress']:.0f}% | {t['due']} | {c['PASS']}/{c['FAIL']}/{c['UNKNOWN']} | {sl} |")
        rl = [r for r in risks.get(p["id"], []) if r.get("status") != "closed"]
        if rl:
            L += ["", "**Open risks**", *[f"- {r['id']} [{r['probability']}/{r['impact']}] {r['title']}（{r['owner']}）" for r in rl]]
    return "\n".join(L)


def write_report(date: dt.date, name: str, text: str) -> str:
    p = REPORTS / date.isoformat() / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text + "\n", encoding="utf-8")
    return str(p)


def render_daily_summary(daily: dict, cfg: dict, state: dict, date: dt.date, hol: dict) -> str:
    review = daily.get("manager_review") or {}
    before = daily.get("before", {})
    L = [f"# 🗓️ 每日總覽 — {fmt(date)}", "",
         "| 專案 | 工程師 | 今日進度變化 | 審閱結論 | 餘裕 | Blockers |", "|---|---|---|---|---|---|"]
    for p in cfg["projects"]:
        pid = p["id"]
        ps = state["projects"][pid]
        s = project_schedule(p, ps, date, hol, cfg["org"]["focus_factor"])
        rep = (daily.get("engineer_reports") or {}).get(pid)
        pr = next((x for x in review.get("projects", []) if x["project_id"] == pid), None)
        deltas = []
        if rep:
            for tu in rep["task_updates"]:
                t = ps["tasks"].get(tu["task_id"])
                if t:
                    deltas.append(f"{t['id']} {before.get(t['id'], {}).get('progress', '?')}→{t['progress']}%")
        bl = "；".join(b["title"] for b in (rep or {}).get("blockers", [])) or "—"
        verdict = VERDICT[pr["verdict"]] if pr else ("⚠️ 未回報" if pid in daily.get("missing_reports", []) else "—")
        L.append(f"| {pid} | {p['engineer']['name']} | {_cell('<br>'.join(deltas) or '—')} | {verdict} | {s['slack_days']:+} | {_cell(bl)} |")
    if review:
        L += ["", "## 📨 給處長的簡訊", "> " + review["report_to_director"].replace("\n", "\n> ")]
        if review.get("escalations"):
            L += ["", "## 🚨 Escalations", _bullets(review["escalations"])]
    L += ["", "詳細：`01_manager_assignment.md`、`10_eng_*.md`、`20_manager_review.md`"]
    return "\n".join(L)


def render_index() -> str:
    days = sorted([p.name for p in REPORTS.iterdir() if p.is_dir() and p.name[:2] == "20" and len(p.name) == 10], reverse=True)
    L = ["# 報告索引", "", "[📊 Dashboard](DASHBOARD.md)", ""]
    for d in days:
        files = sorted(f.name for f in (REPORTS / d).glob("*.md"))
        L.append(f"- **{d}**：" + "、".join(f"[{f}]({d}/{f})" for f in files))
    wk = sorted((REPORTS / "weekly").glob("*.md"), reverse=True) if (REPORTS / "weekly").exists() else []
    if wk:
        L += ["", "## 週報", *[f"- [{w.stem}](weekly/{w.name})" for w in wk]]
    return "\n".join(L)
