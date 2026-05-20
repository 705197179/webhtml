#!/usr/bin/env python3
"""AI Agent module for article analysis with an OpenAI-compatible endpoint."""

from __future__ import annotations

import json
import sys
from typing import Any

from openai import OpenAI


DEFAULT_AGENT_PROMPT = """你是一个文章整理 agent。请分析微信公众号文章，并严格返回 JSON：
{
  "summary": "2-3句中文摘要",
  "why_it_matters": "这篇文章值得保存/关注的原因，1句中文",
  "audience": "适合阅读的人群，1句中文",
  "key_points": ["关键点1", "关键点2", "关键点3"],
  "action_items": ["可以执行的下一步1", "可以执行的下一步2"],
  "tags": ["tag-one", "tag-two"]
}

要求：
- 不要输出 JSON 以外的内容
- key_points 3-6 条，action_items 0-5 条
- tags 3-6 个，不要包含 inbox、article、wechat
- 英文标签小写，多个词用连字符连接；中文领域概念可保留中文
"""


def is_ai_enabled(config: dict) -> bool:
    """Return True when AI analysis has a configured API key."""
    ai = config.get("ai", {})
    return bool(ai.get("enabled") and ai.get("api_key"))


def _as_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return ""


def _as_list(value: Any, max_items: int = 8) -> list[str]:
    if not isinstance(value, list):
        return []
    items = []
    for item in value:
        if isinstance(item, str) and item.strip():
            items.append(item.strip())
        if len(items) >= max_items:
            break
    return items


def analyze_article(
    title: str,
    content: str,
    config: dict,
    max_content_chars: int = 12000,
) -> dict | None:
    """
    Ask the configured LLM to act as an article-organizing agent.

    Failures return None so the main capture flow can still save the article.
    """
    ai = config.get("ai", {})
    if not is_ai_enabled(config):
        return None

    truncated = content[:max_content_chars]
    user_prompt = f"标题: {title}\n\n正文:\n{truncated}"

    try:
        client = OpenAI(
            base_url=ai.get("base_url", "https://api.openai.com/v1"),
            api_key=ai["api_key"],
            timeout=ai.get("timeout", 60),
        )
        resp = client.chat.completions.create(
            model=ai.get("model", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": ai.get("prompt") or DEFAULT_AGENT_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=ai.get("max_tokens", 2000),
            response_format={"type": "json_object"},
            temperature=0.2,
        )
        raw = resp.choices[0].message.content or "{}"
        result = json.loads(raw)

        return {
            "summary": _as_text(result.get("summary")),
            "why_it_matters": _as_text(result.get("why_it_matters")),
            "audience": _as_text(result.get("audience")),
            "key_points": _as_list(result.get("key_points"), max_items=8),
            "action_items": _as_list(result.get("action_items"), max_items=8),
            "tags": _as_list(result.get("tags"), max_items=8),
        }
    except Exception as e:
        print(f"⚠️ AI 分析失败，已降级跳过: {e}", file=sys.stderr)
        return None
