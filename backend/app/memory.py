"""What the agent knows at each moment, and what it keeps afterwards.

- Working memory: the conversation so far. When it nears the token budget, the oldest
  part is folded into running notes (compaction). The full text stays in MongoDB.
- Long-term memory: facts drawn from finished conversations (reflection), found again
  by meaning when they matter (recall).
- Library: passages from psychology guides, found the same way.
"""

import asyncio
import logging
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from . import prompts
from .embed import Embedder, similarity
from .guard import for_model
from .knowledge import Knowledge
from .llm import LLM
from .store import Store, User, now

log = logging.getLogger(__name__)

KEEP_RECENT = 8  # messages never folded into the notes
SAME_MEMORY = 0.9  # closer than this, a new memory replaces the old one
RECALL_SCORE = 0.6
KINDS = ["fact", "person", "goal", "struggle", "helps", "preference"]

REFLECTION = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "summary", "themes", "memories"],
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "themes": {"type": "array", "items": {"type": "string"}},
        "memories": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "text"],
                "properties": {"kind": {"type": "string", "enum": KINDS}, "text": {"type": "string"}},
            },
        },
    },
}


def tokens(text: str) -> int:
    """A quick, slightly high estimate."""
    return len(text.encode()) // 4 + 4


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ValueError, OSError, KeyError):
        return ZoneInfo("UTC")


def ago(then: datetime, today: datetime) -> str:
    days = (today.date() - then.astimezone(today.tzinfo).date()).days
    if days <= 0:
        return "earlier today"
    if days == 1:
        return "yesterday"
    return f"{days} days ago" if days < 14 else f"{days // 7} weeks ago"


def transcript(messages: list[dict], tz: ZoneInfo) -> str:
    """For notes and memories, so requests that had nothing to do with the person are left out."""
    return "\n".join(
        f"[{m['at'].astimezone(tz):%d %b %H:%M}] {'Person' if m['role'] == 'user' else 'Companion'}: {for_model(m)}"
        for m in messages if m.get("flag") != "misuse")


class Memory:
    def __init__(self, store: Store, llm: LLM, embedder: Embedder, library: Knowledge):
        self.store, self.llm, self.embedder, self.library = store, llm, embedder, library

    async def background(self, user: User, tz: ZoneInfo) -> dict:
        """What to know at the start: memories, and the last few conversations with how long ago they were."""
        memories, recent = await asyncio.gather(
            self.store.memories(user), self.store.conversations(user, limit=3, reflected=True))
        today = now().astimezone(tz)
        lines = [f"- {m['text']}" for m in memories[:12]]
        lines += [f"- {ago(c['updated_at'], today).capitalize()} you talked: {c['summary']}"
                  for c in recent if c.get("summary")]
        return {"memories": memories, "text": prompts.tagged("remembered", "\n".join(lines)) if lines else ""}

    async def recall(self, text: str, memories: list[dict]) -> str:
        """Library passages and older memories that fit what was just said."""
        if len(text.split()) < 4:
            return ""
        try:
            vector = await self.embedder.query(text)
            if not vector:
                return ""
            passages = await self.library.search(vector)
        except Exception as e:
            log.warning("Recall failed: %s", e)
            return ""
        scored = sorted(((similarity(vector, m["vector"]), m) for m in memories if m.get("vector")),
                        key=lambda pair: -pair[0])
        known = [f"- ({m['at']:%d %b %Y}) {m['text']}" for score, m in scored[:3] if score >= RECALL_SCORE]
        parts = []
        if known:
            parts.append(prompts.tagged("memories_that_may_fit", "\n".join(known)))
        if passages:
            parts.append(prompts.tagged("reference", "\n---\n".join(p["text"] for p in passages)))
        return "\n\n".join(parts)

    def build(self, *, agent: str, profile: dict, background: str, notes: str, history: list[dict], live: str,
              tz: ZoneInfo) -> list[dict]:
        """The request, fixed text first: Groq reuses an unchanged beginning, which is faster,
        cheaper and doesn't count towards the limits. What changes each turn goes last."""
        messages = [
            {"role": "system", "content": prompts.core(agent)},
            {"role": "system", "content": "\n\n".join(p for p in (prompts.about(profile), background) if p)},
        ]
        if notes:
            messages.append({"role": "system", "content": prompts.tagged("earlier_in_this_conversation", notes)})
        clock = f"It is {now().astimezone(tz):%A %d %B %Y, %H:%M} where they are."
        last = {"role": "system", "content": f"{clock}\n\n{live}".strip()}
        # A safety net for when compaction is late or failed.
        room = self.llm.budget - sum(tokens(m["content"]) for m in [*messages, last])
        kept: list[dict] = []
        for message in reversed(history):
            text = for_model(message)
            room -= tokens(text)
            if room < 0 and len(kept) >= 2:
                break
            kept.append({"role": message["role"], "content": text})
        messages += reversed(kept)
        # The last user message stays last, so the model answers it.
        messages.insert(len(messages) - 1 if kept else len(messages), last)
        if not kept:
            messages.append({"role": "user", "content": "(The conversation has just opened.)"})
        return messages

    def to_fold(self, history: list[dict], notes: str, fixed: int) -> list[dict]:
        """The oldest messages to fold into the notes, or none if there is still room."""
        used = fixed + tokens(notes) + sum(tokens(m["content"]) for m in history)
        if used < self.llm.budget * 0.85 or len(history) <= KEEP_RECENT:
            return []
        room, keep = max(0, (self.llm.budget - fixed) * 0.35), 0
        for message in reversed(history):
            room -= tokens(message["content"])
            if room < 0 and keep >= KEEP_RECENT:
                break
            keep += 1
        return history[: len(history) - keep]

    async def compact(self, notes: str, old: list[dict], tz: ZoneInfo) -> str:
        text = f"EARLIER NOTES:\n{notes or '(none)'}\n\nMESSAGES:\n{transcript(old, tz)}"
        return await self.llm.write(prompts.load("compact"), text)

    async def reflect(self, user: User, conversation: dict, tz: ZoneInfo) -> None:
        """Turns a finished conversation into a title, a summary and lasting memories."""
        messages = await self.store.messages(user, conversation["id"], conversation["compacted"])
        if sum(m["role"] == "user" and not m.get("flag") for m in messages) < 2 and not conversation["compacted"]:
            await self.store.update_conversation(user, conversation["id"], reflected=True)
            return
        memories = await self.store.memories(user)
        known = "\n".join(f"- {m['text']}" for m in memories[:25]) or "(nothing)"
        room = self.llm.budget * 3  # characters, leaving space for the instructions and the answer
        text = (f"KNOWN:\n{known}\n\nNOTES ON THE EARLIER PART:\n{conversation.get('notes') or '(none)'}\n\n"
                f"TRANSCRIPT:\n{transcript(messages, tz)[-room:]}")
        result = await self.llm.structured(prompts.load("reflect"), text, "reflection", REFLECTION)
        await self.store.update_conversation(
            user, conversation["id"], reflected=True,
            data={"title": result["title"][:80], "summary": result["summary"][:900],
                  "themes": [t[:30] for t in result["themes"][:3]]})
        fresh = [m for m in result["memories"][:5] if m["text"].strip()]
        vectors = await self.embedder.passages([m["text"] for m in fresh]) if fresh else []
        for memory, vector in zip(fresh, vectors or [None] * len(fresh), strict=True):
            same = next((m for m in memories if vector and m.get("vector")
                         and similarity(vector, m["vector"]) > SAME_MEMORY), None)
            await self.store.save_memory(
                user, {"kind": memory["kind"], "text": memory["text"][:300], "vector": vector},
                conversation["id"], same and same["id"])

    async def catch_up(self, user: User, tz: ZoneInfo, skip: str | None = None) -> None:
        """Finishes notes that were missed, for example because a limit was reached or the app was closed."""
        for conversation in await self.store.conversations(user, limit=3, reflected=False):
            idle = (now() - conversation["updated_at"]).total_seconds()
            if conversation["id"] != skip and idle > 60:
                try:
                    await self.reflect(user, conversation, tz)
                except Exception as e:
                    log.warning("Could not reflect on a conversation: %s", e.__class__.__name__)
                    return


def utc(at: datetime) -> str:
    return at.astimezone(UTC).isoformat()
