"""LLM 後端：Groq（真實）與 Mock（無 API key 的 dry-run / CI 測試）。

Agent 以「工具迴圈」運作：可多次呼叫 run_ngspice / python_calc，最後必須呼叫 submit_* 工具交付
結構化結果（以 JSON Schema 驗證，不合格會把錯誤回給模型重做）。
"""
from __future__ import annotations

import copy
import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from jsonschema import Draft202012Validator

from .schemas import FINAL_TOOLS
from .tools import HANDLERS, TOOL_DEFS

DEFAULT_MODEL = os.environ.get("MTK_MODEL", "openai/gpt-oss-120b")


@dataclass
class AgentResult:
    payload: dict
    tool_log: list[dict] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    turns: int = 0



_CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")


def est_tokens(text: str) -> int:
    """粗估 token（中文約 1 字 ≈ 1 token；其他約 3.2 字元 ≈ 1 token；偏保守）。"""
    cjk = len(_CJK.findall(text))
    return int(cjk + (len(text) - cjk) / 3.2) + 1


def _strip_desc(o):
    """預算模式：移除 schema 內的 description 以省 token。"""
    if isinstance(o, dict):
        return {k: _strip_desc(v) for k, v in o.items() if k != "description" or not isinstance(v, str)}
    if isinstance(o, list):
        return [_strip_desc(x) for x in o]
    return o


COMPACT_TOOL_DESC = {
    "run_ngspice": "執行 ngspice batch（無 PDK，理想/behavioral first-order sanity）。用 .meas 或 echo 輸出 `name = value`；結果可標 provenance=ngspice。",
    "python_calc": "執行 Python（numpy/scipy/math，無網路）做公式/預算計算，用 print 輸出；結果可標 provenance=calc。",
}

def _final_tool_def(name: str) -> dict:
    desc, schema = FINAL_TOOLS[name]
    return {"name": name, "description": desc, "input_schema": schema}


def _clip(obj: Any, n: int = 6000) -> str:
    s = json.dumps(obj, ensure_ascii=False) if not isinstance(obj, str) else obj
    return s if len(s) <= n else s[:n] + f"...[截斷 {len(s) - n} 字]"


class GroqLLM:
    """Groq（OpenAI 相容 chat.completions + function calling）。"""

    def __init__(self, model: str = DEFAULT_MODEL, max_tokens: int = 16000):
        from groq import Groq  # 延遲 import：mock 模式不需要

        self.client = Groq(max_retries=8, timeout=300.0)  # SDK 會依 429 的 retry-after 退避重試
        self.model = model
        self.max_tokens = max_tokens
        self.reasoning = os.environ.get("MTK_REASONING", "medium")
        self.tpm = int(os.environ.get("MTK_TPM_LIMIT", "0") or 0)  # >0 啟用預算模式與節流
        self.window: list[tuple[float, int]] = []
        if self.tpm:
            self.reasoning = os.environ.get("MTK_REASONING", "low")

    def _tools(self, defs: list[dict]) -> list[dict]:
        out = []
        for d in defs:
            desc, params = d["description"], d["input_schema"]
            if self.tpm:
                desc = COMPACT_TOOL_DESC.get(d["name"], desc[:60])
                params = _strip_desc(copy.deepcopy(params))
            out.append({"type": "function", "function": {"name": d["name"], "description": desc, "parameters": params}})
        return out

    def _pace(self, need: int) -> None:
        """滑動視窗節流：確保 60 秒內（已用 + 本次預估）不超過 TPM 上限。"""
        limit = int(self.tpm * 0.92)
        while True:
            now = time.time()
            self.window = [(t, n) for t, n in self.window if now - t < 60]
            used = sum(n for _, n in self.window)
            if used + need <= limit:
                return
            wait = 60 - (now - self.window[0][0]) + 1 if self.window else 1
            print(f"[pace] TPM {used}+{need}>{limit}，等待 {wait:.0f}s", flush=True)
            time.sleep(max(wait, 1))

    def run(self, *, role: str, system: str, user: str, final: str, use_tools: bool,
            max_turns: int = 12, context: dict | None = None) -> AgentResult:
        defs = (TOOL_DEFS if use_tools else []) + [_final_tool_def(final)]
        tools = self._tools(defs)
        validator = Draft202012Validator(FINAL_TOOLS[final][1])
        messages: list[dict] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        log: list[dict] = []
        usage = {"input": 0, "output": 0, "cache_read": 0}

        for turn in range(1, max_turns + 1):
            max_out = self.max_tokens
            need = 0
            if self.tpm:
                prompt_est = est_tokens(json.dumps(messages, ensure_ascii=False)) + est_tokens(json.dumps(tools, ensure_ascii=False))
                max_out = min(self.max_tokens, 4500, self.tpm - prompt_est - 300)
                if max_out < 1200:
                    raise RuntimeError(f"{role}: 預估 prompt {prompt_est} tokens，扣掉輸出後超過 TPM={self.tpm}。"
                                       "請升級方案（調高 MTK_TPM_LIMIT）或精簡 prompts。")
                need = prompt_est + max_out
                self._pace(need)
            kwargs: dict[str, Any] = dict(model=self.model, messages=messages, tools=tools,
                                          max_completion_tokens=max_out, temperature=0.6)
            kwargs["tool_choice"] = ({"type": "function", "function": {"name": final}}
                                     if turn == max_turns else "auto")
            if self.model.startswith(("openai/gpt-oss", "qwen/")) and self.reasoning:
                kwargs["reasoning_effort"] = self.reasoning
            resp = self.client.chat.completions.create(**kwargs)
            u = getattr(resp, "usage", None)
            if self.tpm:
                self.window.append((time.time(), getattr(u, "total_tokens", None) or need))
            if u:
                usage["input"] += getattr(u, "prompt_tokens", 0) or 0
                usage["output"] += getattr(u, "completion_tokens", 0) or 0
            msg = resp.choices[0].message
            calls = list(getattr(msg, "tool_calls", None) or [])
            amsg: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
            if calls:
                amsg["tool_calls"] = [{"id": c.id, "type": "function",
                                       "function": {"name": c.function.name, "arguments": c.function.arguments or "{}"}}
                                      for c in calls]
            messages.append(amsg)

            if not calls:
                messages.append({"role": "user", "content": f"請呼叫 {final} 工具交付結果（不要只用文字回覆）。"})
                continue

            done_payload = None
            for c in calls:
                name = c.function.name
                try:
                    args = json.loads(c.function.arguments or "{}")
                except json.JSONDecodeError as e:
                    messages.append({"role": "tool", "tool_call_id": c.id, "content": f"參數不是合法 JSON：{e}。請重新呼叫。"})
                    continue
                if name == final:
                    errs = sorted(validator.iter_errors(args), key=lambda e: list(e.path))
                    if errs:
                        txt = "Schema 驗證失敗，請修正後重新呼叫：\n" + "\n".join(
                            f"- {'/'.join(map(str, e.path)) or '(root)'}: {e.message[:200]}" for e in errs[:10])
                        messages.append({"role": "tool", "tool_call_id": c.id, "content": txt})
                    else:
                        done_payload = args
                        messages.append({"role": "tool", "tool_call_id": c.id, "content": "received"})
                elif name in HANDLERS:
                    try:
                        out = HANDLERS[name](args)
                    except Exception as e:  # noqa: BLE001
                        out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
                    log.append({"tool": name, "input": args, "output": out})
                    messages.append({"role": "tool", "tool_call_id": c.id, "content": _clip(out, 800 if self.tpm else 6000)})
                else:
                    messages.append({"role": "tool", "tool_call_id": c.id, "content": f"未知工具 {name}"})
            if done_payload is not None:
                return AgentResult(done_payload, log, usage, turn)
        raise RuntimeError(f"{role}: 超過 {max_turns} 回合仍未取得合法的 {final}")


def get_llm(mock: bool | None = None):
    """明確指定 mock 或 MTK_MOCK=1 才使用 mock；否則必須有 GROQ_API_KEY（避免 CI 靜默產出假資料）。"""
    if mock is None:
        mock = os.environ.get("MTK_MOCK") == "1"
    if mock:
        from .mock import MockLLM
        return MockLLM()
    if not os.environ.get("GROQ_API_KEY"):
        raise SystemExit("缺少 GROQ_API_KEY（請設定 repo secret），或加 --mock 做 dry-run。")
    return GroqLLM()
