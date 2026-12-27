"""LLM backends for the research agents.

Order of preference:
  1. Anthropic SDK  (if `anthropic` is installed and ANTHROPIC_API_KEY is set)
  2. Claude Code CLI (`claude -p`, uses the logged-in Claude subscription)
  3. offline        (deterministic heuristics; lets the pipeline run with no model)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

MODELS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}


@dataclass
class Reply:
    text: str
    model: str
    cost_usd: float = 0.0


def backend() -> str:
    forced = os.environ.get("PBOPT_LLM")
    if forced:
        return forced
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            import anthropic  # noqa: F401
            return "sdk"
        except ImportError:
            pass
    if shutil.which("claude"):
        return "cli"
    return "offline"


def ask(tier: str, system: str, prompt: str, max_tokens: int = 4000, timeout: int = 600) -> Reply:
    model = MODELS[tier]
    b = backend()
    if b == "sdk":
        import anthropic
        client = anthropic.Anthropic()
        msg = client.messages.create(model=model, max_tokens=max_tokens, system=system,
                                     messages=[{"role": "user", "content": prompt}])
        text = "".join(getattr(c, "text", "") for c in msg.content)
        return Reply(text, model)
    if b == "cli":
        # prompt goes through stdin (Windows command lines are length-limited)
        cmd = ["claude", "-p", "--model", tier, "--output-format", "json", "--system-prompt", system,
               "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]
        with tempfile.TemporaryDirectory() as td:
            p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                               timeout=timeout, cwd=td)
        if p.returncode != 0:
            raise RuntimeError(f"claude CLI failed ({p.returncode}): {p.stderr[:500]}")
        d = json.loads(p.stdout)
        if d.get("is_error"):
            raise RuntimeError(f"claude CLI error: {str(d.get('result'))[:500]}")
        return Reply(d.get("result", ""), model, d.get("total_cost_usd") or 0.0)
    raise RuntimeError("offline backend: caller must use heuristics")


def parse_json(text: str):
    """Pull the first JSON object/array out of a model reply."""
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("no JSON in reply")
    opener = text[start]
    closer = "}" if opener == "{" else "]"
    depth, ins, esc = 0, False, False
    for j in range(start, len(text)):
        ch = text[j]
        if ins:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                ins = False
            continue
        if ch == '"':
            ins = True
        elif ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return json.loads(text[start:j + 1])
    raise ValueError("unterminated JSON in reply")
