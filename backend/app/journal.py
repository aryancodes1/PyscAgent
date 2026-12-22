"""The Today and Mood pages, past conversations and memories."""

import hashlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints

from . import helplines, prompts
from .auth import StoreDep, UserDep, public
from .memory import Memory, utc, zone
from .store import Store, User, now

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

MOODS = {1: "rough", 2: "low", 3: "okay", 4: "good", 5: "great"}
PLANS_A_DAY = 4
MOOD_DAYS = 30

OVERVIEW = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text"],
    "properties": {"text": {"type": "string"}},
}

PLAN = {
    "type": "object",
    "additionalProperties": False,
    "required": ["opening", "steps"],
    "properties": {
        "opening": {"type": "string"},
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "why", "how", "minutes", "source"],
                "properties": {
                    "title": {"type": "string"}, "why": {"type": "string"}, "how": {"type": "string"},
                    "minutes": {"type": "integer"}, "source": {"type": "integer"},
                },
            },
        },
    },
}

# Used when Groq can't be reached or its limit is used up.
GENERAL = [
    {"title": "Step outside for five minutes", "minutes": 5,
     "why": "Daylight and a little movement lift energy, even on flat days.",
     "how": "Leave your phone in your pocket. Notice three things you can see and two you can hear."},
    {"title": "Write down the loudest worry", "minutes": 5,
     "why": "A worry on paper is easier to look at than one going round your head.",
     "how": "One sentence for the worry. One for what you'd tell a friend who had it."},
    {"title": "Send someone a short hello", "minutes": 3,
     "why": "Small contact counts, and it doesn't need a reason.",
     "how": "Pick someone easy. A photo or a single line is enough."},
]


class CheckIn(BaseModel):
    tz: Annotated[str, Field(max_length=60)] = "UTC"
    mood: Annotated[int, Field(ge=1, le=5)] | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] | None = None


class StepChange(BaseModel):
    tz: Annotated[str, Field(max_length=60)] = "UTC"
    state: Literal["open", "done", "skipped"]


def local_date(tz: str) -> datetime:
    return now().astimezone(zone(tz))


async def recent_crisis(store: Store, user: User) -> bool:
    week_ago = now() - timedelta(days=7)
    return any(c.get("crisis") and c["updated_at"] > week_ago for c in await store.conversations(user, limit=20))


async def day_view(store: Store, user: User, date: str, day: dict) -> dict:
    help_now = day.get("crisis") or await recent_crisis(store, user)
    return {
        "date": date,
        "mood": day.get("mood"),
        "note": day.get("note", ""),
        "plan": day.get("plan"),
        "plans_left": max(0, PLANS_A_DAY - day.get("plans", 0)),
        "helplines": helplines.for_country(user.profile.get("country")) if help_now else None,
    }


@router.get("/today")
async def today(user: UserDep, store: StoreDep, tz: str = "UTC"):
    date = f"{local_date(tz):%Y-%m-%d}"
    return await day_view(store, user, date, await store.day(user, date))


@router.post("/today")
async def plan_today(body: CheckIn, user: UserDep, store: StoreDep, request: Request):
    """Saves the check-in, if there is one, and writes a new plan."""
    local = local_date(body.tz)
    date = f"{local:%Y-%m-%d}"
    day = await store.day(user, date)
    if day.get("plans", 0) >= PLANS_A_DAY:
        raise HTTPException(429, "That's enough plans for one day. A new one is waiting tomorrow.")
    if body.mood is not None:
        day["mood"] = body.mood
    if body.note is not None:
        day["note"] = body.note
        verdict = await request.app.state.llm.assess([{"role": "user", "content": body.note}]) if body.note else None
        day["crisis"] = bool(verdict and verdict.risk == "crisis")
    await store.save_day(user, date, day)
    if day.get("crisis"):
        return await day_view(store, user, date, day)
    try:
        day["plan"] = await write_plan(request.app.state.memory, request.app.state.settings.agent_name, user, day, local)
    except Exception as e:
        log.warning("Could not write a plan: %s: %s", e.__class__.__name__, str(e)[:200])
        day["plan"] = {"opening": "", "general": True, "steps": [{**s, "state": "open", "source": None} for s in GENERAL]}
    else:
        day["plans"] = day.get("plans", 0) + 1
    await store.save_day(user, date, day)
    return await day_view(store, user, date, day)


async def write_plan(memory: Memory, agent: str, user: User, day: dict, local: datetime) -> dict:
    store = memory.store
    background = await memory.background(user, local.tzinfo)
    week = await store.days(user, f"{local - timedelta(days=7):%Y-%m-%d}")
    recent = [f"- {s['title']} ({s['state']})" for d in week if d.get("plan") for s in d["plan"]["steps"]]
    struggles = [m["text"] for m in background["memories"] if m.get("kind") in ("struggle", "goal")][:3]
    query = " ".join([day.get("note", ""), *struggles]).strip() or f"feeling {MOODS.get(day.get('mood'), 'stressed')}"
    sources = await memory.library.search(await memory.embedder.query(query), limit=3, min_score=0.58)
    parts = [
        f"Now: {local:%A %d %B, %H:%M}",
        f"Mood today: {MOODS.get(day.get('mood'), 'not given')}",
        prompts.tagged("their_note", day.get("note") or "(none)"),
        prompts.about(user.profile),
        background["text"],
        "RECENT STEPS:\n" + ("\n".join(recent[-12:]) or "(none)"),
        *(prompts.tagged(f"reference_{i}", s["text"]) for i, s in enumerate(sources, 1)),
    ]
    plan = await memory.llm.structured(
        prompts.load("today").replace("{agent_name}", agent), "\n\n".join(p for p in parts if p), "plan", PLAN)
    steps = []
    for step in plan["steps"][:3]:
        source = sources[step["source"] - 1] if 1 <= step["source"] <= len(sources) else None
        steps.append({
            "title": step["title"][:80], "why": step["why"][:300], "how": step["how"][:500],
            "minutes": min(max(step["minutes"], 1), 60), "state": "open",
            "source": source and {"title": source["title"], "url": source["url"]},
        })
    if not steps:
        raise ValueError("the plan had no steps")
    return {"opening": plan["opening"][:400], "steps": steps}


@router.patch("/today/steps/{index}")
async def change_step(index: int, body: StepChange, user: UserDep, store: StoreDep):
    date = f"{local_date(body.tz):%Y-%m-%d}"
    day = await store.day(user, date)
    if not day.get("plan") or not 0 <= index < len(day["plan"]["steps"]):
        raise HTTPException(404, "That step isn't in today's plan any more.")
    day["plan"]["steps"][index]["state"] = body.state
    await store.save_day(user, date, day)
    return await day_view(store, user, date, day)


def conversation_view(c: dict) -> dict:
    return {
        "id": c["id"], "started_at": utc(c["started_at"]), "updated_at": utc(c["updated_at"]), "messages": c["messages"],
        "title": c.get("title"), "summary": c.get("summary"), "themes": c.get("themes", []),
        "mood": c.get("mood"), "today": c.get("today"), "pending": not c["reflected"],
    }


def average(moods: list[int]) -> int | None:
    return int(sum(moods) / len(moods) + 0.5) if moods else None


async def mood_diary(store: Store, user: User, local: datetime) -> list[dict]:
    """The last 30 days that hold anything, oldest first. A mood the person picked beats the one read from what they said.

    It is put together from the conversations each time, so deleting one takes its part out of the diary.
    """
    first = f"{local - timedelta(days=MOOD_DAYS - 1):%Y-%m-%d}"
    diary: dict[str, dict] = {}
    conversations = await store.conversations(
        user, limit=1000, started_at={"$gte": local.astimezone(UTC) - timedelta(days=MOOD_DAYS)})
    for c in reversed(conversations):
        date = f"{c['started_at'].astimezone(local.tzinfo):%Y-%m-%d}"
        if date >= first and (c.get("mood") or c.get("today")):
            day = diary.setdefault(date, {"moods": [], "notes": []})
            day["moods"] += [c["mood"]] if c.get("mood") else []
            day["notes"] += [c["today"]] if c.get("today") else []
    picked = {d["date"]: d["mood"] for d in await store.days(user, first) if d.get("mood")}
    return [{"date": date, "mood": picked.get(date) or average(diary.get(date, {}).get("moods", [])),
             "notes": diary.get(date, {}).get("notes", [])} for date in sorted({*diary, *picked})]


@router.get("/progress")
async def progress(user: UserDep, store: StoreDep, tz: str = "UTC"):
    local = local_date(tz)
    days = await store.days(user, f"{local - timedelta(days=MOOD_DAYS - 1):%Y-%m-%d}")
    conversations = await store.conversations(user, limit=30)
    themes: dict[str, int] = {}
    for c in conversations:
        for theme in c.get("themes", []):
            themes[theme.lower()] = themes.get(theme.lower(), 0) + 1
    steps = [s for d in days if d.get("plan") for s in d["plan"]["steps"]]
    return {
        "today": f"{local:%Y-%m-%d}",
        "days": await mood_diary(store, user, local),
        "steps_done": [{"date": d["date"], "title": s["title"]} for d in days if d.get("plan")
                       for s in d["plan"]["steps"] if s["state"] == "done"],
        "steps_offered": len(steps),
        "themes": sorted(themes.items(), key=lambda t: -t[1])[:6],
        "conversations": [conversation_view(c) for c in conversations],
    }


@router.get("/overview")
async def overview(user: UserDep, store: StoreDep, request: Request, tz: str = "UTC"):
    """The overall mood, in a word and in a few sentences. Written again only when the diary has changed."""
    diary = await mood_diary(store, user, local_date(tz))
    mood = average([d["mood"] for d in diary if d["mood"]])
    if await recent_crisis(store, user):
        return {"mood": mood, "text": None, "helplines": helplines.for_country(user.profile.get("country"))}
    if not diary:
        return {"mood": None, "text": None, "helplines": None}
    lines = "\n".join(f"{d['date']} ({MOODS.get(d['mood'], 'mood not clear')}): {' '.join(d['notes'][-4:])}" for d in diary)
    lines = f"OVERALL: {MOODS.get(mood, 'not clear')}\n{lines}"
    version = hashlib.sha256(lines.encode()).hexdigest()
    saved = await store.overview(user)
    if saved.get("version") != version:
        try:
            written = await request.app.state.llm.structured(prompts.load("overview"), lines, "overview", OVERVIEW)
        except Exception as e:
            log.warning("Could not write the overall mood: %s", e.__class__.__name__)
            return {"mood": mood, "text": None, "helplines": None}
        saved = {"version": version, "text": written["text"][:600]}
        await store.save_overview(user, saved)
    return {"mood": mood, "text": saved["text"], "helplines": None}


@router.get("/conversations")
async def list_conversations(user: UserDep, store: StoreDep, before: datetime):
    return [conversation_view(c) for c in await store.conversations(user, limit=30, before=before)]


@router.get("/conversations/{conversation_id}")
async def read_conversation(conversation_id: str, user: UserDep, store: StoreDep):
    if not (conversation := await store.conversation(user, conversation_id)):
        raise HTTPException(404, "This conversation doesn't exist any more.")
    messages = await store.messages(user, conversation_id)
    return {**conversation_view(conversation),
            "lines": [{"role": m["role"], "at": utc(m["at"]), "text": m["content"]} for m in messages]}


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str, user: UserDep, store: StoreDep):
    await store.delete_conversation(user, conversation_id)


@router.get("/memories")
async def list_memories(user: UserDep, store: StoreDep):
    return [{"id": m["id"], "at": utc(m["at"]), "kind": m["kind"], "text": m["text"]} for m in await store.memories(user)]


@router.delete("/memories/{memory_id}", status_code=204)
async def delete_memory(memory_id: str, user: UserDep, store: StoreDep):
    await store.delete_memory(user, memory_id)


@router.get("/export")
async def export(user: UserDep, store: StoreDep):
    """Everything stored about this person, readable."""
    conversations = []
    for c in await store.conversations(user, limit=10_000):
        conversations.append(await read_conversation(c["id"], user, store))
    return {"profile": public(user), "conversations": conversations, "memories": await list_memories(user, store),
            "days": await store.days(user, "0000"), "overall_mood": (await store.overview(user)).get("text")}
