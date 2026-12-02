"""Claude integration (Anthropic Python SDK).

- Chat: a tool-use loop we host ourselves; tools run in-process against our own services with
  the end user's JWT (see app/tools.py). Read-only tools, bounded rounds.
- Recommend: one call with structured output (JSON schema) over offers we priced ourselves.
- Ask (RAG): retrieved knowledge-base passages go in as `search_result` blocks, so Claude's
  answer carries native citations that we map back to our sources.

Every API failure becomes `AIUnavailableError(reason)` so routes can fall back to the offline
engine — the feature degrades, it never breaks checkout.
"""

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any

import anthropic

from app.config import Settings
from app.prompts import ASK_SYSTEM, CHAT_SYSTEM, RECOMMEND_SCHEMA, RECOMMEND_SYSTEM
from app.rag.answering import search_result_blocks
from app.rag.index import Hit
from app.tools import TOOLS, ToolExecutor

logger = logging.getLogger("insurehub")

# Server-side refusal fallback: if Claude Opus 5.5 declines, the API re-runs the request on a
# suitable fallback model inside the same call ("default" routes by refusal category).
FALLBACK_BETA = "server-side-fallback-2026-07-01"
CREDENTIAL_ENV_VARS = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_PROFILE",
    "ANTHROPIC_FEDERATION_RULE_ID",
)


class AIUnavailableError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0

    def add(self, usage: Any) -> None:
        if usage is None:
            return
        self.input_tokens += getattr(usage, "input_tokens", 0) or 0
        self.output_tokens += getattr(usage, "output_tokens", 0) or 0
        self.cache_read_tokens += getattr(usage, "cache_read_input_tokens", 0) or 0


@dataclass
class ChatResult:
    reply: str
    usage: Usage = field(default_factory=Usage)
    cited: list[str] = field(default_factory=list)  # search_result sources, in [n] order


@dataclass
class AskResult:
    answer: str
    cited: list[str]
    usage: Usage = field(default_factory=Usage)


@dataclass
class RecommendResult:
    data: dict[str, Any]
    usage: Usage = field(default_factory=Usage)


def credentials_configured(settings: Settings) -> bool:
    return bool(settings.anthropic_api_key) or any(os.environ.get(v) for v in CREDENTIAL_ENV_VARS)


def _text_of(content: list[Any]) -> str:
    return "\n".join(b.text for b in content if getattr(b, "type", None) == "text").strip()


def render_cited(content: list[Any]) -> tuple[str, list[str]]:
    """Join text blocks, appending [n] after each cited span.

    With search_result inputs Claude splits its answer into text blocks; a block that relies on a
    passage carries `citations` of type `search_result_location` naming that passage's `source`.
    Sources are numbered in order of first use; the UI lists them under the answer.
    """
    order: list[str] = []
    parts: list[str] = []
    for block in content:
        if getattr(block, "type", None) != "text":
            continue
        marks = _citation_numbers(block, order)
        text = block.text.rstrip() if marks else block.text
        parts.append(text + "".join(f" [{n}]" for n in marks))
    return "".join(parts).strip(), order


def _citation_numbers(block: Any, order: list[str]) -> list[int]:
    """Numbers of the search results a text block cites; registers new sources in `order`."""
    marks: list[int] = []
    for cite in getattr(block, "citations", None) or []:
        if getattr(cite, "type", None) != "search_result_location":
            continue
        if cite.source not in order:
            order.append(cite.source)
        n = order.index(cite.source) + 1
        if n not in marks:
            marks.append(n)
    return marks


class ClaudeAdvisor:
    def __init__(self, client: Any, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    @classmethod
    def from_settings(cls, settings: Settings) -> "ClaudeAdvisor":
        client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key or None,  # None -> SDK resolves env/profile
            timeout=settings.ai_timeout_seconds,
            max_retries=2,
        )
        return cls(client, settings)

    @property
    def model(self) -> str:
        return self.settings.ai_model

    def _create(self, **params: Any) -> Any:
        try:
            return self.client.beta.messages.create(
                model=self.settings.ai_model,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                thinking={"type": "adaptive"},
                cache_control={"type": "ephemeral"},  # caches the stable system + tools prefix
                **params,
            )
        except anthropic.AuthenticationError as exc:
            raise AIUnavailableError("auth") from exc
        except anthropic.PermissionDeniedError as exc:
            raise AIUnavailableError("permission") from exc
        except anthropic.RateLimitError as exc:
            raise AIUnavailableError("rate_limited") from exc
        except anthropic.APITimeoutError as exc:
            raise AIUnavailableError("timeout") from exc
        except anthropic.APIConnectionError as exc:
            raise AIUnavailableError("connection") from exc
        except anthropic.APIStatusError as exc:
            logger.warning("claude_api_error", extra={"extra_fields": {"status": exc.status_code}})
            raise AIUnavailableError(f"api_{exc.status_code}") from exc

    # ---------------------------------------------------------------- chat

    def chat(self, history: list[dict[str, str]], message: str, tools: ToolExecutor) -> ChatResult:
        usage = Usage()
        messages: list[dict[str, Any]] = [*history, {"role": "user", "content": message}]
        params = {
            "system": CHAT_SYSTEM,
            "tools": TOOLS,
            "max_tokens": 16000,
            "output_config": {"effort": self.settings.chat_effort},
        }
        for _ in range(self.settings.chat_max_tool_rounds):
            response = self._create(messages=messages, **params)
            usage.add(response.usage)
            if response.stop_reason == "refusal":
                return ChatResult(
                    "Sorry, I can't help with that. I can answer questions about insurance plans, "
                    "quotes, policies and claims on InsureHub.",
                    usage,
                )
            # Keep the full content (thinking + tool_use blocks) - it must be echoed back as-is.
            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "pause_turn":
                continue
            if response.stop_reason != "tool_use":
                if response.stop_reason == "max_tokens":
                    logger.warning("chat_truncated")
                reply, cited = render_cited(response.content)
                return ChatResult(reply or "Sorry, I didn't catch that.", usage, cited)

            results = []
            for block in response.content:
                if getattr(block, "type", None) != "tool_use":
                    continue
                outcome = tools.run(block.name, dict(block.input))
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": outcome.content,
                        "is_error": outcome.is_error,
                    }
                )
            messages.append({"role": "user", "content": results})  # all results in ONE message

        # Round budget spent: ask for a final answer without further tool calls.
        response = self._create(messages=messages, tool_choice={"type": "none"}, **params)
        usage.add(response.usage)
        reply, cited = render_cited(response.content)
        return ChatResult(reply or "Sorry, that took too many steps.", usage, cited)

    # ---------------------------------------------------------------- recommend

    def recommend(self, payload: dict[str, Any]) -> RecommendResult:
        response = self._create(
            system=RECOMMEND_SYSTEM,
            max_tokens=16000,
            output_config={
                "effort": self.settings.recommend_effort,
                "format": {"type": "json_schema", "schema": RECOMMEND_SCHEMA},
            },
            messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        )
        usage = Usage()
        usage.add(response.usage)
        if response.stop_reason in {"refusal", "max_tokens"}:
            raise AIUnavailableError(str(response.stop_reason))
        try:
            data = json.loads(_text_of(response.content))
        except json.JSONDecodeError as exc:
            raise AIUnavailableError("bad_output") from exc
        return RecommendResult(data, usage)

    # ---------------------------------------------------------------- ask (RAG)

    def ask(self, question: str, hits: list[Hit]) -> AskResult:
        response = self._create(
            system=ASK_SYSTEM,
            max_tokens=16000,
            output_config={"effort": self.settings.chat_effort},
            messages=[
                {
                    "role": "user",
                    "content": [*search_result_blocks(hits), {"type": "text", "text": question}],
                }
            ],
        )
        usage = Usage()
        usage.add(response.usage)
        if response.stop_reason in {"refusal", "max_tokens"}:
            raise AIUnavailableError(str(response.stop_reason))
        answer, cited = render_cited(response.content)
        if not answer:
            raise AIUnavailableError("bad_output")
        return AskResult(answer, cited, usage)
