"""CLI：python -m mtkagents.cli <command>"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import agents, render
from .calendar_util import is_workday, to_date, today_taipei
from .llm import get_llm
from .state import (CONFIG, REPORTS, load_config, load_daily, load_risks, load_state, project_cfg, save_risks,
                    save_state)
from .calendar_util import load_holidays


def _env_out(**kv):
    p = os.environ.get("GITHUB_OUTPUT")
    if p:
        with open(p, "a", encoding="utf-8") as f:
            for k, v in kv.items():
                f.write(f"{k}={v}\n")
    for k, v in kv.items():
        print(f"{k}={v}")


def _ctx(args):
    date = to_date(args.date) if getattr(args, "date", None) else today_taipei()
    cfg = load_config()
    hol = load_holidays(CONFIG)
    return date, cfg, hol, load_state(cfg), load_risks()


def _refresh_views(cfg, state, risks, date, hol):
    (REPORTS / "DASHBOARD.md").write_text(render.render_dashboard(cfg, state, risks, date, hol) + "\n", encoding="utf-8")
    (REPORTS / "INDEX.md").write_text(render.render_index() + "\n", encoding="utf-8")


def cmd_check(args):
    date, cfg, hol, *_ = _ctx(args)
    ok = is_workday(date, hol) or args.force
    _env_out(workday=str(ok).lower(), date=date.isoformat(), friday=str(date.weekday() == 4).lower(),
             reason=hol.get(date, "週末" if date.weekday() >= 5 else ""))


def cmd_projects(args):
    cfg = load_config()
    _env_out(projects=json.dumps([p["id"] for p in cfg["projects"]]))


def cmd_init(args):
    date, cfg, hol, state, risks = _ctx(args)
    save_state(state, date)
    _refresh_views(cfg, state, risks, date, hol)
    print("state initialised:", {k: len(v["tasks"]) for k, v in state["projects"].items()})


def cmd_assign(args):
    date, cfg, hol, state, risks = _ctx(args)
    if not (is_workday(date, hol) or args.force):
        print(f"{date} 非上班日，略過（--force 可強制）")
        return
    llm = get_llm(args.mock or None)
    payload = agents.run_assign(cfg, state, risks, date, hol, llm)
    notes = load_daily(date).get("assignment_notes", [])
    save_state(state, date)
    path = render.write_report(date, "01_manager_assignment.md", render.render_assignment(payload, cfg, state, date, hol, notes))
    _refresh_views(cfg, state, risks, date, hol)
    _env_out(report=path)


def cmd_engineer(args):
    date, cfg, hol, state, risks = _ctx(args)
    llm = get_llm(args.mock or None)
    result = agents.run_engineer(cfg, state, risks, args.project, date, hol, llm)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"eng_{args.project}.json").write_text(agents.dump(result), encoding="utf-8")
    print(f"wrote {out / f'eng_{args.project}.json'}; usage={result['usage']}")


def _load_outputs(in_dir: Path, date):
    reports, logs, usage = {}, {}, {}
    for f in sorted(in_dir.glob("**/eng_*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        if r.get("date") != date.isoformat():
            continue
        reports[r["project_id"]] = r["report"]
        logs[r["project_id"]] = r["tool_log"]
        usage[r["project_id"]] = r["usage"]
    return reports, logs, usage


def cmd_review(args):
    date, cfg, hol, state, risks = _ctx(args)
    if not (is_workday(date, hol) or args.force):
        print(f"{date} 非上班日，略過")
        return
    llm = get_llm(args.mock or None)
    reports, logs, usage = _load_outputs(Path(args.inp), date)
    review = agents.run_review(cfg, state, risks, date, hol, llm, reports, logs, usage)
    daily = load_daily(date)
    for pid, rep in reports.items():
        md = render.render_engineer(rep, logs.get(pid, []), daily["engineer_fixes"].get(pid, []), cfg, state, daily["before"], date)
        render.write_report(date, f"10_eng_{pid}.md", md)
    render.write_report(date, "20_manager_review.md",
                        render.render_review(review, cfg, state, date, hol, daily["missing_reports"], daily.get("review_notes", [])))
    summary = render.render_daily_summary(daily, cfg, state, date, hol)
    path = render.write_report(date, "00_DAILY_SUMMARY.md", summary)
    save_state(state, date)
    save_risks(risks)
    _refresh_views(cfg, state, risks, date, hol)
    _env_out(summary=path, missing=",".join(daily["missing_reports"]))


def cmd_weekly(args):
    date, cfg, hol, state, risks = _ctx(args)
    llm = get_llm(args.mock or None)
    w = agents.run_weekly(cfg, state, risks, date, hol, llm)
    iso = date.isocalendar()
    p = REPORTS / "weekly" / f"{iso[0]}-W{iso[1]:02d}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render.render_weekly(w, cfg) + "\n", encoding="utf-8")
    _refresh_views(cfg, state, risks, date, hol)
    _env_out(weekly=str(p))


def cmd_run_day(args):
    """本機/測試：同一天依序跑 派工 → 全部工程師 → 審閱（→ 週五週報）。"""
    date, cfg, hol, state, risks = _ctx(args)
    if not (is_workday(date, hol) or args.force):
        print(f"{date} 非上班日，略過")
        return
    import tempfile
    llm = get_llm(args.mock or None)
    agents.run_assign(cfg, state, risks, date, hol, llm)
    notes = load_daily(date).get("assignment_notes", [])
    asg = load_daily(date)["manager_assignment"]
    save_state(state, date)
    render.write_report(date, "01_manager_assignment.md", render.render_assignment(asg, cfg, state, date, hol, notes))
    with tempfile.TemporaryDirectory() as td:
        for p in cfg["projects"]:
            r = agents.run_engineer(cfg, state, risks, p["id"], date, hol, llm)
            (Path(td) / f"eng_{p['id']}.json").write_text(agents.dump(r), encoding="utf-8")
        ns = argparse.Namespace(date=date.isoformat(), mock=args.mock, force=args.force, inp=td)
        cmd_review(ns)
    if date.weekday() == 4:
        cmd_weekly(argparse.Namespace(date=date.isoformat(), mock=args.mock))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mtkagents")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, project=False, io=None):
        sp = sub.add_parser(name)
        sp.add_argument("--date")
        sp.add_argument("--mock", action="store_true", help="不呼叫 API（dry-run）")
        sp.add_argument("--force", action="store_true", help="假日也執行")
        if project:
            sp.add_argument("--project", required=True)
        if io == "out":
            sp.add_argument("--out", default="out")
        if io == "in":
            sp.add_argument("--in", dest="inp", default="out")
        sp.set_defaults(fn=fn)

    add("check", cmd_check)
    add("projects", cmd_projects)
    add("init", cmd_init)
    add("assign", cmd_assign)
    add("engineer", cmd_engineer, project=True, io="out")
    add("review", cmd_review, io="in")
    add("weekly", cmd_weekly)
    add("run-day", cmd_run_day)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
