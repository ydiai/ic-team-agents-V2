"""工程師 agent 可呼叫的「真工具」：ngspice 與 Python 計算。

誠實原則：只有這兩個工具的輸出才能標記 provenance=ngspice/calc。
沙盒內沒有 foundry PDK，ngspice 只能做 behavioral / 理想元件的 first-order sanity check。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

MAX_LOG = 5000
_SAFE_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": "/tmp"}

_NG_FORBIDDEN = re.compile(r"(?im)^\s*(shell|unixcom|system|source|cd|rusage|write\s+/|wrdata\s+/)\b|\.(include|inc|lib)\s+['\"]?(/|\.\.)")
_PY_FORBIDDEN = re.compile(r"(?i)\b(socket|requests|urllib|http\.client|subprocess|os\.system|os\.popen|shutil\.rmtree|ctypes|__import__)\b")

_MEAS = re.compile(r"^\s*([A-Za-z_][\w\.\(\)#:]*)\s*=\s*([-+]?\d+\.?\d*(?:[eE][-+]?\d+)?)\b", re.M)


def run_ngspice(netlist: str, timeout: int = 45) -> dict:
    exe = shutil.which("ngspice")
    if not exe:
        return {"ok": False, "error": "ngspice 未安裝於此 runner（workflow 會 apt-get install ngspice）"}
    if _NG_FORBIDDEN.search(netlist):
        return {"ok": False, "error": "netlist 含不允許的指令（shell/source/絕對路徑 include 等）"}
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "t.cir").write_text(netlist, encoding="utf-8")
        try:
            p = subprocess.run([exe, "-b", "-o", "t.log", "t.cir"], cwd=d, capture_output=True, text=True,
                               timeout=timeout, env=_SAFE_ENV)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"ngspice timeout {timeout}s（簡化電路或縮短 .tran）"}
        log = (Path(d) / "t.log").read_text(errors="replace") if (Path(d) / "t.log").exists() else p.stdout
    meas = {m.group(1): float(m.group(2)) for m in _MEAS.finditer(log)}
    err = [l for l in log.splitlines() if re.search(r"(?i)error|fatal|singular|no such", l)]
    return {"ok": p.returncode == 0 and not err, "returncode": p.returncode, "measures": meas,
            "errors": err[:8], "log_tail": log[-MAX_LOG:]}


def python_calc(code: str, timeout: int = 20) -> dict:
    if _PY_FORBIDDEN.search(code):
        return {"ok": False, "error": "程式碼含不允許的模組/呼叫（網路、subprocess、系統指令）"}
    with tempfile.TemporaryDirectory() as d:
        try:
            p = subprocess.run(["python3", "-I", "-c", code], cwd=d, capture_output=True, text=True,
                               timeout=timeout, env=_SAFE_ENV)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"timeout {timeout}s"}
    return {"ok": p.returncode == 0, "stdout": p.stdout[-MAX_LOG:], "stderr": p.stderr[-1500:]}


TOOL_DEFS = [
    {
        "name": "run_ngspice",
        "description": (
            "在沙盒執行 ngspice（batch）。沒有 foundry PDK：請用理想/behavioral/level-1 元件做 first-order sanity check "
            "（例：bandgap 溫度曲線、LDO/Buck 平均模型迴路、RC/LC 網路、comparator 簡化模型、PLL 線性模型）。"
            "用 .meas 或 .control 內 `print`/`echo` 輸出關鍵數字，輸出格式 `name = value` 會被解析成 measures。"
            "此工具的數字可標 provenance=ngspice，並請在 metrics 註明這是「behavioral sanity check，非 PDK signoff」。"
        ),
        "input_schema": {
            "type": "object",
            "properties": {"netlist": {"type": "string", "description": "完整 netlist，含 .control ... run ... .endc 與 .end"},
                           "purpose": {"type": "string"}},
            "required": ["netlist"],
        },
    },
    {
        "name": "python_calc",
        "description": (
            "執行 Python（可用 numpy/scipy/math；無網路）做公式計算：ENOB/SNDR、Walden FoM、VCO FoM、PLL 雜訊整合與 jitter、"
            "Buck 電感漣波/補償 pole-zero、PDN target impedance、timing budget 等。用 print 輸出。"
            "此工具的數字可標 provenance=calc。"
        ),
        "input_schema": {
            "type": "object",
            "properties": {"code": {"type": "string"}, "purpose": {"type": "string"}},
            "required": ["code"],
        },
    },
]

HANDLERS = {
    "run_ngspice": lambda a: run_ngspice(a["netlist"]),
    "python_calc": lambda a: python_calc(a["code"]),
}
