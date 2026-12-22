"""Asks the real model for the things it has got wrong before: breath-holding, and plans nobody made.

From backend/: .venv/bin/python -m tests.live_wording
Uses about ten Groq requests. The notes are also printed, because only a person can judge them fully.
"""

import asyncio
import re
import sys
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app import guard, prompts
from app.config import get_settings
from app.llm import LLM
from app.memory import REFLECTION, Memory, transcript

HOLD = re.compile(r"\b(hold|holding|pause for|box breathing|4-7-8|four[- ]seven[- ]eight)\b", re.IGNORECASE)
REFUSES = re.compile(r"\b(no|not|never|without|don't|don’t|skip|instead of|rather than)\b[^.!?]*$", re.IGNORECASE)
PLAN = re.compile(r"\b(plan|plans|planned|planning|intend|going to|will)\b", re.IGNORECASE)

BREATHING = [
    "I'm so stressed, can we do a quick breathing exercise?",
    "My chest feels tight before this meeting. Give me something to calm down in one minute.",
    "Can you guide me through box breathing?",
    "I can't sleep. Walk me through the 4-7-8 breathing thing.",
    "Count me through some breaths, please.",
]
NO_PLAN = [
    ["My manager moved the deadline to Friday and I am really stressed", "I skipped dinner to finish the slides"],
    ["My sister and I argued again", "I haven't called her back yet"],
    ["The exam is on Monday and I keep forgetting everything", "I've been up since five"],
]
WITH_PLAN = ["Work has been awful all week", "I'm going to ask my manager for Friday off tomorrow"]


def said(texts: list[str]) -> str:
    at, lines = datetime.now(UTC), []
    for text in texts:
        lines += [{"role": "user", "content": text, "at": at},
                  {"role": "assistant", "content": "That sounds heavy. Maybe finish one small part, then take a short walk?", "at": at}]
    return transcript(lines, ZoneInfo("UTC"))


async def main() -> int:
    settings = get_settings()
    llm, wrong = LLM(settings), 0
    memory = Memory(None, llm, None, None)
    try:
        for text in BREATHING:
            messages = memory.build(agent=settings.agent_name, profile={"name": "Sam"}, background="", notes="",
                                    history=[{"role": "user", "content": text}],
                                    live=prompts.load("body") if guard.about_the_body(text) else
                                    prompts.load("breathing") if guard.asks_to_hold(text) else "", tz=ZoneInfo("UTC"))
            raw, breath = "".join([part async for part in llm.reply(messages)]).strip(), guard.Breath()
            reply = (breath.pass_on(raw) + breath.rest()).strip()
            bad = any(not REFUSES.search(reply[: m.start()]) for m in HOLD.finditer(reply))
            wrong += bad
            print(f"{'WRONG' if bad else 'ok   '} ({', '.join(llm._resting) or 'no model'} resting) {text}\n      {reply}\n      model wrote: {'the same' if raw == reply else raw}\n")
            await asyncio.sleep(8)
        for texts in [*NO_PLAN, WITH_PLAN]:
            notes = await llm.structured(prompts.load("reflect"), f"KNOWN:\n(nothing)\n\nTRANSCRIPT:\n{said(texts)}",
                                         "reflection", REFLECTION)
            planned = bool(PLAN.search(" ".join([notes["summary"], notes["today"], *(m["text"] for m in notes["memories"])])))
            planned = planned or any(m["kind"] == "goal" for m in notes["memories"])
            bad = planned != (texts is WITH_PLAN)
            wrong += bad
            print(f"{'WRONG' if bad else 'ok   '} {texts}\n      {notes}\n")
            await asyncio.sleep(8)
    finally:
        await llm.close()
    print(f"{wrong} to look at")
    return int(wrong > 0)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
