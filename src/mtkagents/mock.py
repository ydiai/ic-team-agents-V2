"""Mock LLM：不呼叫 API，依狀態程式化產生「結構合法」的輸出，用於 dry-run / CI 測試 / 展示管線。

內容是模板化的，品質遠低於真正的 Claude；但會真的呼叫 run_ngspice / python_calc，驗證工具鏈與 schema。
"""
from __future__ import annotations

import random

from jsonschema import Draft202012Validator

from .llm import AgentResult
from .schemas import FINAL_TOOLS
from .state import project_schedule, task_spec_table
from .tools import HANDLERS

RC_NETLIST = """* mock sanity: RC step response
V1 in 0 PULSE(0 1 0 1n 1n 1u 2u)
R1 in out 1k
C1 out 0 1n
.control
tran 10n 2u
meas tran t63 when v(out)=0.632 rise=1
echo rc_tau_us = 1.0
.endc
.end
"""


def _nudge(spec: dict, cur: float | None, rng: random.Random):
    t, op = spec["target"], spec["op"]
    if op == "between":
        lo, hi = t
        if cur is None or not (lo <= cur <= hi):
            return round(rng.uniform(lo, hi), 4)
        return cur
    if cur is None:
        return round(t * (1.03 if op == ">=" else 0.97), 4) if t else 0
    frac = rng.uniform(0.15, 0.4)
    if op == ">=" and cur < t:
        return round(cur + (t - cur) * frac, 4)
    if op == "<=" and cur > t:
        return round(cur - (cur - t) * frac, 4)
    return cur


class MockLLM:
    def run(self, *, role, system, user, final, use_tools, max_turns=12, context=None) -> AgentResult:
        ctx = context or {}
        if role == "manager_assign":
            payload = self._assign(ctx)
        elif role == "manager_review":
            payload = self._review(ctx)
        elif role == "manager_weekly":
            payload = self._weekly(ctx)
        else:
            payload, log = self._engineer(ctx)
            self._check(final, payload)
            return AgentResult(payload, log, {"input": 0, "output": 0, "cache_read": 0}, 1)
        self._check(final, payload)
        return AgentResult(payload, [], {"input": 0, "output": 0, "cache_read": 0}, 1)

    @staticmethod
    def _check(final, payload):
        errs = list(Draft202012Validator(FINAL_TOOLS[final][1]).iter_errors(payload))
        if errs:
            raise AssertionError(f"mock payload invalid for {final}: {errs[0].message} @ {list(errs[0].path)}")

    # ------------------------------------------------------------------ manager
    def _assign(self, c):
        cfg, state, date, hol = c["cfg"], c["state"], c["date"], c["hol"]
        projects = []
        for p in cfg["projects"]:
            ps = state["projects"][p["id"]]
            sched = project_schedule(p, ps, date, hol, cfg["org"]["focus_factor"])
            tasks = [t for t in ps["tasks"].values() if t["status"] != "done"]
            tasks.sort(key=lambda t: (-sum(1 for r in task_spec_table(t) if r["status"] == "FAIL"), t["due"]))
            assigns = []
            for i, t in enumerate(tasks[:3]):
                fails = [r for r in task_spec_table(t) if r["status"] != "PASS"][:3]
                assigns.append({
                    "task_id": t["id"], "priority": "P0" if i == 0 else "P1",
                    "today_goal": f"[mock] 推進 {t['title']}，優先處理未達標 spec",
                    "acceptance_criteria": [f"{r['name']} {r['target']} @ {r['cond']}" for r in fails] or ["完成並附 evidence"],
                    "technical_guidance": ["[mock] 先看最差 corner，再回頭看 typical", "附 run ID 與 log 路徑"],
                    "deliverables": [f"run_{date:%Y%m%d}_{t['id'].lower().replace('-', '')}_*", "Confluence evidence page"],
                    "eod_checkpoint": "18:00 前貼 spec 對照表", "support": ["CAD: license 狀態"],
                    "risk_if_slip": f"{t['id']} due {t['due']}，slip 會壓縮後續 task",
                })
            projects.append({
                "project_id": p["id"], "rag": sched["rag_calc"], "rag_reason": f"[mock] 程式餘裕 {sched['slack_days']:+} 人天",
                "yesterday_feedback": "[mock] 請補 corner 與 evidence。", "assignments": assigns,
                "meetings": [{"time": "14:00", "title": "Design Review", "attendees": [p["engineer"]["name"]], "agenda": "[mock]"}],
                "manager_actions": ["[mock] 向 CAD 確認 license"],
            })
        return {"morning_brief": "[mock] 今日重點：依程式餘裕排序。", "projects": projects,
                "cross_project_notes": ["[mock] license 峰值：避免同時開大量 job"]}

    def _review(self, c):
        cfg, state, reports, missing, fixes = c["cfg"], c["state"], c["reports"], c["missing"], c["fixes"]
        out = []
        for p in cfg["projects"]:
            pid = p["id"]
            if pid in missing:
                out.append({"project_id": pid, "verdict": "ESCALATE", "review_comments": [], "task_verdicts": [],
                            "schedule_forecast": "[mock] 未收到回報，無法判斷。"})
                continue
            comments, verdicts = [], []
            for tu in reports[pid]["task_updates"]:
                t = state["projects"][pid]["tasks"][tu["task_id"]]
                comments.append({"task_id": t["id"], "severity": "minor", "comment": "[mock] 請補 SS/−40C 結果",
                                 "required_action": "明天補 corner 與 run ID"})
                verdicts.append({"task_id": t["id"], "verdict": "accept", "reason": "[mock]"})
            out.append({
                "project_id": pid, "verdict": "ACCEPT_WITH_COMMENTS", "review_comments": comments,
                "task_verdicts": verdicts, "schedule_forecast": "[mock] 依程式餘裕。",
                "risk_updates": [{"id": f"R-{pid.split('-')[1]}-01", "title": "[mock] 排程餘裕不足", "probability": "M",
                                  "impact": "H", "mitigation": "[mock] 加人力", "owner": p["engineer"]["name"], "status": "open"}],
                "next_day_focus": ["[mock]"], "coaching": "[mock]",
            })
        return {"overall_comment": "[mock] 整體可接受。", "projects": out,
                "report_to_director": "[mock] 各專案持續推進。", "escalations": []}

    def _weekly(self, c):
        cfg = c["cfg"]
        return {"week": f"{c['date'].isocalendar()[0]}-W{c['date'].isocalendar()[1]}", "headline": "[mock] 本週摘要",
                "projects": [{"project_id": p["id"], "rag": "Y", "achievements": ["[mock]"], "misses": ["[mock]"],
                              "next_week": ["[mock]"], "tapeout_confidence_pct": 70} for p in cfg["projects"]],
                "top_risks": ["[mock]"]}

    # ----------------------------------------------------------------- engineer
    def _engineer(self, c):
        cfg, state, date, pid, asg = c["cfg"], c["state"], c["date"], c["pid"], c.get("assignment")
        rng = random.Random(f"{date}-{pid}")
        ps = state["projects"][pid]
        ids = [a["task_id"] for a in asg["assignments"]] if asg else \
            [t["id"] for t in sorted(ps["tasks"].values(), key=lambda x: x["due"]) if t["status"] != "done"][:3]
        log = []
        # 真的呼叫工具（驗證工具鏈）
        ng = HANDLERS["run_ngspice"]({"netlist": RC_NETLIST})
        log.append({"tool": "run_ngspice", "input": {"netlist": RC_NETLIST, "purpose": "mock"}, "output": ng})
        pc = HANDLERS["python_calc"]({"code": "print((64.8-1.76)/6.02)"})
        log.append({"tool": "python_calc", "input": {"code": "print((64.8-1.76)/6.02)"}, "output": pc})
        updates = []
        for k, tid in enumerate(ids):
            t = ps["tasks"][tid]
            metrics = []
            for s in t["specs"]:
                cur = t["measured"].get(s["name"], {}).get("value")
                new = _nudge(s, cur, rng)
                if new is not None and new != cur:
                    unit = s.get("unit", "")
                    metrics.append({"name": s["name"], "value": float(new), "unit": unit, "condition": s.get("cond") or "mock",
                                    "provenance": "roleplay", "run_id": f"run_{date:%Y%m%d}_{tid.lower().replace('-', '')}_mock",
                                    "log_path": f"/proj/{pid.lower()}/run/{tid}/mock.log"})
            if k == 0 and ng.get("ok"):
                metrics.append({"name": "RC_tau_sanity", "value": ng["measures"].get("rc_tau_us", 1.0), "unit": "us",
                                "condition": "ngspice behavioral RC, ideal", "provenance": "ngspice"})
            inc = rng.uniform(3, 9)
            newp = min(100.0, t["progress"] + inc)
            updates.append({
                "task_id": tid, "progress_after": round(newp, 1), "status": "in_progress",
                "work_log": [{"time": "09:30", "tool": "LSF", "action": "[mock] 提交 job", "detail": "bsub -q normal -n 8 ..."}],
                "findings": ["[mock] 逐步逼近 spec"], "metrics": metrics,
                "artifacts": [{"filename": f"{tid}_notes.txt", "language": "text", "content": "[mock] artifact"}],
            })
        payload = {
            "project_id": pid, "engineer_id": cfg["projects"][0]["engineer"]["id"],
            "summary": "[mock] 今日完成情況：依主管派工推進；詳見各 task。", "hours": {"design": 4, "sim_wait": 2, "debug": 2, "meeting": 1, "doc": 1},
            "task_updates": updates, "blockers": [], "tomorrow_plan": [{"task_id": ids[0], "plan": "[mock]"}] if ids else [],
            "eta_confidence": [{"task_id": i, "confidence_pct": 70, "comment": "[mock]"} for i in ids],
        }
        return payload, log
