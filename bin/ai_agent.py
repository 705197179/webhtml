#!/usr/bin/env python3
"""AI Agent 模块 — 调用 OpenAI 兼容端点分析文章内容。"""

from __future__ import annotations

import json
import sys

from openai import OpenAI


def is_ai_enabled(config: dict) -> bool:
    """判断 AI 是否可用（配置启用 + api_key 非空）。"""
    ai = config.get("ai", {})
    return bool(ai.get("enabled") and ai.get("api_key"))


def analyze_article(
    title: str,
    content: str,
    config: dict,
    max_content_chars: int = 12000,
) -> dict | None:
    """
    调用 LLM 分析文章，返回 dict: summary, key_points, tags。
    失败时返回 None（不抛异常，保证主流程不中断）。
    """
    ai = config.get("ai", {})
    if not is_ai_enabled(config):
        return None

    # 截断过长正文，避免超 token 限制
    truncated = content[:max_content_chars]
    user_prompt = f"标题: {title}\n\n正文:\n{truncated}"

    try:
        client = OpenAI(
            base_url=ai["base_url"],
            api_key=ai["api_key"],
            timeout=ai.get("timeout", 60),
        )
        resp = client.chat.completions.create(
            model=ai.get("model", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": ai["prompt"]},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=ai.get("max_tokens", 2000),
            response_format={"type": "json_object"},
            temperature=0.3,
        )
        raw = resp.choices[0].message.content
        result = json.loads(raw)

        # 规范化返回结构
        return {
            "summary": result.get("summary", ""),
            "key_points": result.get("key_points", []),
            "tags": result.get("tags", []),
        }
    except Exception as e:
        print(f"⚠️ AI 分析失败（已降级跳过）: {e}", file=sys.stderr)
        return None
