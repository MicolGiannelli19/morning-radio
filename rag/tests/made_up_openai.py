"""What a made-up OpenAI server answers, for tests of what calls the Responses API."""

from typing import Any

import httpx


def answer(content: dict[str, Any], status: str = "completed") -> httpx.Response:
    message = {
        "type": "message",
        "id": "msg_1",
        "role": "assistant",
        "status": status,
        "content": [content],
    }
    body = {
        "id": "resp_1",
        "object": "response",
        "created_at": 1746489600,
        "model": "gpt-5.6-luna",
        "status": status,
        "output": [message],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
    }
    return httpx.Response(200, json=body)


def said(text: str) -> httpx.Response:
    return answer({"type": "output_text", "text": text, "annotations": []})
