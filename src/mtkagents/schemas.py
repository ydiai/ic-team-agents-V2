"""四個「最終輸出工具」的 JSON Schema（agent 必須透過 tool call 交付結構化結果）。"""
from __future__ import annotations

STR = {"type": "string"}
NUM = {"type": "number"}
STRS = {"type": "array", "items": STR}

SPEC_ITEM = {
    "type": "object",
    "properties": {
        "name": STR, "op": {"enum": [">=", "<=", "==", "between"]},
        "target": {}, "unit": STR, "cond": STR,
    },
    "required": ["name", "op", "target"],
}

ASSIGNMENT = {
    "type": "object",
    "properties": {
        "morning_brief": {"type": "string", "description": "晨會開場：今天全局重點、跨專案資源衝突、對昨日整體表現的看法（200~500 字）"},
        "projects": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "project_id": STR,
                    "rag": {"enum": ["G", "Y", "R"]},
                    "rag_reason": STR,
                    "yesterday_feedback": {"type": "string", "description": "針對昨日回報的具體技術回饋與追問（要點名 task、corner、數字）"},
                    "assignments": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "task_id": STR,
                                "priority": {"enum": ["P0", "P1", "P2"]},
                                "today_goal": STR,
                                "acceptance_criteria": {**STRS, "description": "可驗收、含數值/條件/corner 的標準"},
                                "technical_guidance": {**STRS, "description": "主管給的技術提示（debug 方向、設定、避免的坑）"},
                                "deliverables": {**STRS, "description": "今天要交的東西：檔名/路徑/run ID 命名"},
                                "eod_checkpoint": STR,
                                "support": {**STRS, "description": "跨部門資源：layout / PD / test / foundry FAE / IP vendor / CAD"},
                                "risk_if_slip": STR,
                            },
                            "required": ["task_id", "priority", "today_goal", "acceptance_criteria",
                                         "technical_guidance", "deliverables", "eod_checkpoint", "risk_if_slip"],
                        },
                    },
                    "meetings": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"time": STR, "title": STR, "attendees": STRS, "agenda": STR},
                            "required": ["time", "title", "agenda"],
                        },
                    },
                    "manager_actions": {**STRS, "description": "主管自己要幫忙擋/推的事（資源、license、foundry、往上 flag）"},
                    "new_tasks": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": STR, "phase": STR, "effort_days": NUM, "due": STR,
                                "deps": STRS, "reason": STR, "specs": {"type": "array", "items": SPEC_ITEM},
                            },
                            "required": ["title", "effort_days", "due", "reason"],
                        },
                    },
                },
                "required": ["project_id", "rag", "rag_reason", "yesterday_feedback", "assignments"],
            },
        },
        "cross_project_notes": STRS,
    },
    "required": ["morning_brief", "projects"],
}

ENGINEER_REPORT = {
    "type": "object",
    "properties": {
        "project_id": STR,
        "engineer_id": STR,
        "summary": {"type": "string", "description": "給主管的 EOD 摘要（3~6 句，先講結論與數字）"},
        "hours": {
            "type": "object",
            "properties": {"design": NUM, "sim_wait": NUM, "debug": NUM, "meeting": NUM, "doc": NUM},
        },
        "task_updates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "task_id": STR,
                    "progress_after": {"type": "number", "minimum": 0, "maximum": 100},
                    "status": {"enum": ["in_progress", "blocked", "review", "done", "rework", "todo"]},
                    "work_log": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"time": STR, "tool": STR, "action": STR, "detail": STR},
                            "required": ["time", "action", "detail"],
                        },
                    },
                    "findings": {**STRS, "description": "root cause / 觀察 / 與預期差異的分析"},
                    "design_changes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"block": STR, "change": STR, "reason": STR, "expected_impact": STR},
                            "required": ["block", "change", "reason"],
                        },
                    },
                    "metrics": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string", "description": "請盡量與 spec 名稱一致"},
                                "value": NUM, "unit": STR, "condition": {"type": "string", "description": "corner/溫度/電壓/post-layout?"},
                                "provenance": {"enum": ["ngspice", "calc", "roleplay"],
                                               "description": "ngspice/calc 僅限本次真的呼叫工具得到的數字；其餘一律 roleplay"},
                                "run_id": STR, "log_path": STR,
                            },
                            "required": ["name", "value", "unit", "condition", "provenance"],
                        },
                    },
                    "artifacts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "filename": STR,
                                "language": {"type": "string", "description": "spice/tcl/sdc/upf/systemverilog/python/yaml/text"},
                                "content": {"type": "string", "description": "實際可讀的片段（<=60 行）"},
                                "note": STR,
                            },
                            "required": ["filename", "language", "content"],
                        },
                    },
                },
                "required": ["task_id", "progress_after", "status", "work_log", "metrics"],
            },
        },
        "blockers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": STR, "impact": STR, "needs_from": STR, "workaround": STR, "needed_by": STR,
                },
                "required": ["title", "impact", "needs_from"],
            },
        },
        "decisions_needed": STRS,
        "risks": STRS,
        "toolchain_issues": STRS,
        "eta_confidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"task_id": STR, "due": STR, "confidence_pct": NUM, "comment": STR},
                "required": ["task_id", "confidence_pct", "comment"],
            },
        },
        "tomorrow_plan": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"task_id": STR, "plan": STR},
                "required": ["task_id", "plan"],
            },
        },
        "requests_to_manager": STRS,
    },
    "required": ["project_id", "summary", "task_updates", "tomorrow_plan"],
}

MANAGER_REVIEW = {
    "type": "object",
    "properties": {
        "overall_comment": STR,
        "projects": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "project_id": STR,
                    "verdict": {"enum": ["ACCEPT", "ACCEPT_WITH_COMMENTS", "REWORK", "ESCALATE"]},
                    "review_comments": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "task_id": STR,
                                "severity": {"enum": ["blocker", "major", "minor", "nit"]},
                                "comment": STR, "required_action": STR,
                            },
                            "required": ["task_id", "severity", "comment", "required_action"],
                        },
                    },
                    "task_verdicts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "task_id": STR, "verdict": {"enum": ["accept", "rework", "hold"]},
                                "progress_cap": NUM, "reason": STR,
                            },
                            "required": ["task_id", "verdict", "reason"],
                        },
                    },
                    "schedule_forecast": STR,
                    "risk_updates": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": STR, "title": STR, "probability": {"enum": ["L", "M", "H"]},
                                "impact": {"enum": ["L", "M", "H"]}, "mitigation": STR, "owner": STR,
                                "status": {"enum": ["open", "mitigating", "closed"]},
                            },
                            "required": ["id", "title", "probability", "impact", "mitigation", "owner", "status"],
                        },
                    },
                    "next_day_focus": STRS,
                    "coaching": STR,
                },
                "required": ["project_id", "verdict", "review_comments", "task_verdicts", "schedule_forecast"],
            },
        },
        "report_to_director": {"type": "string", "description": "給處長的 3~6 行簡訊：重點/風險/需要的決策"},
        "escalations": STRS,
    },
    "required": ["overall_comment", "projects", "report_to_director"],
}

WEEKLY = {
    "type": "object",
    "properties": {
        "week": STR, "headline": STR,
        "projects": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "project_id": STR, "rag": {"enum": ["G", "Y", "R"]},
                    "achievements": STRS, "misses": STRS, "next_week": STRS,
                    "tapeout_confidence_pct": NUM, "asks": STRS,
                },
                "required": ["project_id", "rag", "achievements", "misses", "next_week", "tapeout_confidence_pct"],
            },
        },
        "top_risks": STRS,
        "decisions_needed_from_director": STRS,
    },
    "required": ["week", "headline", "projects", "top_risks"],
}

FINAL_TOOLS = {
    "submit_daily_assignment": ("提交今日派工（所有專案）。完成分析後必須呼叫一次。", ASSIGNMENT),
    "submit_engineer_report": ("提交今日 EOD 工作回報給主管。完成今天的工作後必須呼叫一次。", ENGINEER_REPORT),
    "submit_manager_review": ("提交對今日工程師回報的審閱結果。", MANAGER_REVIEW),
    "submit_weekly_report": ("提交給處長的週報。", WEEKLY),
}
