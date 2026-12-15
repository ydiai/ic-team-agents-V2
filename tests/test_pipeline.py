import os, shutil, subprocess, sys, tempfile
from pathlib import Path
import pytest

SRC = Path(__file__).resolve().parents[1]


@pytest.fixture()
def root(tmp_path):
    dst = tmp_path / "repo"
    shutil.copytree(SRC, dst, ignore=shutil.ignore_patterns(".git", "state", "reports", "__pycache__", "out"))
    (dst / "state").mkdir(); (dst / "reports").mkdir()
    return dst


def run(root, *args):
    env = {**os.environ, "MTK_ROOT": str(root), "PYTHONPATH": str(root / "src"), "MTK_MOCK": "1"}
    return subprocess.run([sys.executable, "-m", "mtkagents", *args], cwd=root, env=env, capture_output=True, text=True)


def test_multi_day_and_weekend(root):
    for d in ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]:  # 含週五（週報）
        r = run(root, "run-day", "--date", d, "--mock")
        assert r.returncode == 0, r.stderr
        assert (root / "reports" / d / "20_manager_review.md").exists()
    assert list((root / "reports" / "weekly").glob("*.md"))
    r = run(root, "run-day", "--date", "2026-12-19", "--mock")  # 週六略過
    assert "非上班日" in r.stdout
    assert not (root / "reports" / "2026-12-19").exists()


def test_progress_guard(root):
    import json
    sys.path.insert(0, str(root / "src"))
    os.environ["MTK_ROOT"] = str(root)
    import importlib, mtkagents.state as st
    importlib.reload(st)
    import datetime as dt
    cfg = st.load_config(); s = st.init_state(cfg)
    rep = {"project_id": "PRJ-A1", "task_updates": [{"task_id": "A-101", "progress_after": 100, "status": "done", "metrics": []}]}
    notes = st.apply_engineer_report(s, rep, dt.date(2026, 12, 15))
    t = s["projects"]["PRJ-A1"]["tasks"]["A-101"]
    assert t["progress"] <= 75.0 and t["status"] == "review" and notes


def test_groq_loop_with_stub(monkeypatch):
    """用假的 Groq client 驗證 tool-call 迴圈：先呼叫 python_calc，再 submit。"""
    import json, types
    sys.path.insert(0, str(SRC / "src"))
    from mtkagents import llm as L

    def call(i, name, args):
        return types.SimpleNamespace(id=f"c{i}", function=types.SimpleNamespace(name=name, arguments=json.dumps(args)))

    seq = [
        [call(1, "python_calc", {"code": "print(1+1)"})],
        [call(2, "submit_weekly_report", {"week": "W1", "headline": "h", "projects": [], "top_risks": []})],
    ]

    class Stub:
        def __init__(self):
            self.chat = types.SimpleNamespace(completions=types.SimpleNamespace(create=self.create))
        def create(self, **kw):
            msg = types.SimpleNamespace(content="", tool_calls=seq.pop(0))
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)],
                                         usage=types.SimpleNamespace(prompt_tokens=10, completion_tokens=5))

    g = L.GroqLLM.__new__(L.GroqLLM)
    g.client, g.model, g.max_tokens, g.reasoning, g.tpm, g.window = Stub(), "openai/gpt-oss-120b", 1000, "medium", 0, []
    res = g.run(role="t", system="s", user="u", final="submit_weekly_report", use_tools=True)
    assert res.payload["week"] == "W1" and res.tool_log[0]["output"]["stdout"].strip() == "2"
