"""Run the agent on a free local model through Ollama, with no API key.

This adapter gives Ollama the same `client.messages.create(...)` shape as the Anthropic SDK,
so the agent loop in agent.py works unchanged with either one.

Setup (once):
    1. Install Ollama from https://ollama.com and open it.
    2. ollama pull qwen2.5:7b
"""

import json
import os
import re
import uuid
from types import SimpleNamespace as NS

DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")


def _to_ollama_messages(system: str, messages: list) -> list:
    """Convert Anthropic-style messages into Ollama chat messages."""
    out = [{"role": "system", "content": system}]
    id_to_name = {}
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            out.append({"role": m["role"], "content": content})
            continue
        if m["role"] == "assistant":
            text, calls = [], []
            for b in content:
                if b.type == "text":
                    text.append(b.text)
                elif b.type == "tool_use":
                    id_to_name[b.id] = b.name
                    calls.append({"function": {"name": b.name, "arguments": b.input}})
            msg = {"role": "assistant", "content": "\n".join(text)}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
        else:  # user turn carrying tool results
            for r in content:
                out.append({"role": "tool", "content": r["content"],
                            "tool_name": id_to_name.get(r["tool_use_id"], "")})
    return out


def _to_ollama_tools(tools: list) -> list:
    return [{"type": "function",
             "function": {"name": t["name"], "description": t["description"],
                          "parameters": t["input_schema"]}} for t in tools]


_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


def _parse_text_tool_call(text: str, tool_names: set):
    """Small models sometimes write the tool call as JSON text instead of a real call."""
    match = _JSON_BLOCK.search(text or "")
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    name = data.get("name") or data.get("tool")
    args = data.get("arguments") or data.get("parameters") or data.get("input") or {}
    if name in tool_names and isinstance(args, dict):
        return name, args
    return None


class OllamaClient:
    """Drop-in stand-in for anthropic.Anthropic() that talks to a local Ollama server."""

    def __init__(self, model: str = DEFAULT_MODEL, host: str | None = None, chat_fn=None):
        self.model = model
        if chat_fn is None:
            import ollama
            chat_fn = ollama.Client(host=host or os.environ.get("OLLAMA_HOST")).chat
        self._chat = chat_fn
        self.messages = NS(create=self._create)

    def _create(self, model=None, max_tokens=2048, system="", tools=(), messages=()):
        resp = self._chat(
            model=self.model,
            messages=_to_ollama_messages(system, list(messages)),
            tools=_to_ollama_tools(list(tools)),
            options={"temperature": 0, "num_predict": max_tokens},
        )
        msg = resp.message if hasattr(resp, "message") else NS(**resp["message"])
        blocks = []
        text = (msg.content or "").strip()
        calls = getattr(msg, "tool_calls", None) or []
        if not calls:
            parsed = _parse_text_tool_call(text, {t["name"] for t in tools})
            if parsed:
                name, args = parsed
                calls = [NS(function=NS(name=name, arguments=args))]
                text = ""
        if text:
            blocks.append(NS(type="text", text=text))
        for c in calls:
            args = c.function.arguments
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            blocks.append(NS(type="tool_use", id=f"call_{uuid.uuid4().hex[:8]}",
                             name=c.function.name, input=args or {}))
        return NS(content=blocks)
