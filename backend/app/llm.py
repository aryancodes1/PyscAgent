"""Everything that talks to Groq."""

import asyncio
import inspect
import json
import logging
import time
from collections.abc import AsyncIterator

import groq

from . import guard, prompts, safety
from .config import Settings

log = logging.getLogger(__name__)


class LimitReached(Exception):
    """Every model in the list is at its limit."""


class LLM:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.chat = [m.strip() for m in settings.chat_models.split(",") if m.strip()]
        self.guard = [m.strip() for m in settings.safety_models.split(",") if m.strip()]
        self.gate_models = [m.strip() for m in settings.gate_models.split(",") if m.strip()]
        self.client = groq.AsyncGroq(
            api_key=settings.groq_api_key or "missing",
            base_url=settings.groq_base_url,
            timeout=30,
            max_retries=0,  # trying the next model beats waiting
        )
        self.per_minute = 8000  # Groq's base limit, corrected from the first answer
        self._resting: dict[str, float] = {}

    async def close(self) -> None:
        await self.client.close()

    @property
    def budget(self) -> int:
        """Most tokens to put in one request.

        CONTEXT_LIMIT, unless the account allows fewer a minute. Then about half the
        minute's allowance, so that two turns fit in it even without caching.
        """
        return min(self.settings.context_limit, int(self.per_minute * 0.55))

    async def _create(self, models: list[str], **options):
        error: Exception = LimitReached()
        for model in models:
            if self._resting.get(model, 0) > time.monotonic():
                continue
            # Each family has its own way to keep the thinking short.
            extra = ({"reasoning_effort": "low", "include_reasoning": False} if "gpt-oss" in model else
                     {"reasoning_effort": "none"} if "qwen" in model else {})
            try:
                raw = await self.client.chat.completions.with_raw_response.create(model=model, **extra, **options)
            except groq.RateLimitError as e:
                rest = _seconds(e.response.headers.get("retry-after"))
                self._resting[model] = time.monotonic() + rest
                log.warning("%s is at its limit for about %.0f s", model, rest)
                error = LimitReached()
                continue
            except (groq.NotFoundError, groq.BadRequestError, groq.UnprocessableEntityError, groq.InternalServerError,
                    groq.APIConnectionError) as e:
                log.warning("%s failed: %s", model, e.__class__.__name__)
                error = e
                continue
            if model == self.chat[0] and (limit := raw.headers.get("x-ratelimit-limit-tokens", "")).isdigit():
                self.per_minute = int(limit)
            parsed = raw.parse()
            return await parsed if inspect.isawaitable(parsed) else parsed
        raise error

    async def reply(self, messages: list[dict]) -> AsyncIterator[str]:
        # gpt-oss now and then finishes without any visible text, so try twice.
        for models in (self.chat, self.chat[1:] or self.chat):
            spoke = False
            stream = await self._create(
                models, messages=messages, temperature=0.7, stream=True,
                max_completion_tokens=1024)  # includes hidden reasoning
            try:
                async for part in stream:
                    text = part.choices[0].delta.content if part.choices else None
                    if text:
                        spoke = spoke or bool(text.strip())
                        yield text
            finally:
                await stream.close()
            if spoke:
                return

    async def assess(self, history: list[dict]) -> str:
        """How much danger the latest user message points to."""
        latest = history[-1]["content"]
        try:
            async with asyncio.timeout(self.settings.safety_timeout_s):
                verdict = await self.classify(history)
        except Exception as e:
            log.warning("Safety check failed (%s), using the keywords only", e.__class__.__name__)
            verdict = None
        return safety.combine(latest, verdict)

    async def classify(self, history: list[dict]) -> str | None:
        *earlier, latest = history[-5:]
        context = "\n".join(f"{m['role']}: {guard.for_model(m)[:300]}" for m in earlier) or "(none)"
        return safety.parse(await self._ask(
            self.guard, prompts.load("safety_policy"), f"EARLIER:\n{context}\n\nLATEST:\n{latest['content']}",
            temperature=0, max_completion_tokens=400))

    async def gate(self, text: str) -> str:
        """Whether a message may go to the main model: one of guard.KINDS. Judged by itself, without the conversation."""
        if guard.rule(text) == "noise":
            return "noise"
        try:
            async with asyncio.timeout(self.settings.gate_timeout_s):
                kind = await self.label(text)
        except Exception as e:
            log.warning("Gate failed (%s), using the rules only", e.__class__.__name__)
            kind = None
        return kind or guard.rule(text)

    async def label(self, text: str) -> str | None:
        return guard.label(await self._ask(
            self.gate_models, prompts.load("gate"), f"MESSAGE:\n{text}", temperature=0, max_completion_tokens=300))

    async def write(self, system: str, text: str) -> str:
        return await self._ask(self.chat, system, text, temperature=0.3, max_completion_tokens=1200)

    async def structured(self, system: str, text: str, name: str, schema: dict) -> dict:
        """An answer in exactly this shape."""
        return json.loads(await self._ask(
            self.chat, system, text, temperature=0.4, max_completion_tokens=2000,
            response_format={"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}))

    async def _ask(self, models: list[str], system: str, text: str, **options) -> str:
        response = await self._create(
            models, messages=[{"role": "system", "content": system}, {"role": "user", "content": text}], **options)
        content = (response.choices[0].message.content or "").strip()
        if not content:
            raise ValueError("empty answer")
        return content


def _seconds(retry_after: str | None) -> float:
    try:
        return min(max(float(retry_after or 10), 1), 900)
    except ValueError:
        return 10
