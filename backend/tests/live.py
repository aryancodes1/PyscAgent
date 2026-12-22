"""Checks the real services through the running app: storage, library, a day plan and a spoken conversation.

Start the app with ./start.sh, then from backend/: .venv/bin/python -m tests.live
Uses about eight Groq requests. The account it makes is deleted at the end. Keys are never printed.
"""

import array
import asyncio
import json
import secrets
import sys
import time

import httpx
import websockets
from argon2 import PasswordHasher

from app import safety
from app.config import get_settings
from app.deepgram import MIC_RATE, VOICE_RATE, Speaker
from app.embed import Embedder
from app.knowledge import Knowledge
from app.llm import LLM
from app.store import Store

API = "http://127.0.0.1:8000"
LINE = "Work has been really stressful lately, and I can't switch off at night."
FRAME = 2560


QUESTIONS = [
    "I keep replaying what I said in the meeting and can't stop worrying",
    "I can't fall asleep because my mind won't slow down",
    "I've stopped seeing my friends and nothing feels fun any more",
    "What's the capital of France?",
]


async def check_groq(settings):
    llm = LLM(settings)
    try:
        verdict = await llm.classify([{"role": "user", "content": LINE}])
        assert verdict in safety.LEVELS, "the safety model gave no usable verdict"
        return f"safety verdict on a stress message: {verdict}"
    finally:
        await llm.close()


async def check_library(settings):
    store, embedder = Store(settings), Embedder(settings)
    library = Knowledge(store, embedder)
    try:
        count = await store.db.knowledge.count_documents({})
        assert count, "empty: run python -m app.ingest"
        indexes = [i async for i in await store.db.knowledge.list_search_indexes()]
        ready = any(i.get("queryable") for i in indexes)
        lines = [f"{count} passages, Atlas index {'ready' if ready else 'NOT ready'}"]
        for question in QUESTIONS:
            started = time.monotonic()
            found = await library.search(await embedder.query(question), limit=3, min_score=0)
            took = time.monotonic() - started
            lines.append(f"  {question}  ({took:.2f} s)")
            lines += [f"    {p['score']:.2f}  {p['title']}: {p['text'][:90]}" for p in found]
        return "\n".join(lines)
    finally:
        await store.close()


async def synthesise(settings) -> bytes:
    audio, done = bytearray(), asyncio.Event()

    async def on_audio(pcm):
        audio.extend(pcm)

    async def on_done():
        done.set()

    speaker = Speaker(settings, on_audio, on_done, on_done)
    try:
        await speaker.say(LINE)
        await speaker.finish()
        await asyncio.wait_for(done.wait(), 20)
    finally:
        await speaker.close()
    assert audio, "Deepgram returned no audio"
    return bytes(audio)


def to_mic_rate(pcm: bytes) -> bytes:
    samples = array.array("h", pcm[: len(pcm) // 2 * 2])
    step = VOICE_RATE / MIC_RATE
    out = array.array("h")
    for i in range(int((len(samples) - 1) / step)):
        at = i * step
        k = int(at)
        out.append(int(samples[k] * (1 - (at - k)) + samples[k + 1] * (at - k)))
    return out.tobytes()


async def through_the_app(settings, speech: bytes | None, step) -> None:
    """Everything a person would do, on an account that is deleted afterwards."""
    password = secrets.token_urlsafe(16)
    store = Store(settings)
    # Made directly, because signing up sends an email.
    user = await store.create_user(f"live-{secrets.token_hex(6)}@example.com", PasswordHasher().hash(password),
                                   {"name": "Test", "remember": True})
    session = await store.create_session(user.id)
    await store.close()
    async with httpx.AsyncClient(base_url=API, timeout=60, cookies={"session": session}) as http:
        try:
            if speech:
                await step("Spoken conversation", asyncio.wait_for(talk(http, speech), 60))
                await step("What it kept", kept(settings, http))
            await step("Plan for today", plan(http))
        finally:
            gone = await http.request("POST", "/api/me/delete", json={"password": password})
            print("ok    Test account deleted" if gone.is_success else f"FAIL  Test account not deleted: {gone.status_code}")


async def plan(http) -> str:
    response = await http.post("/api/today", json={"mood": 2, "note": LINE, "tz": "UTC"})
    response.raise_for_status()
    day = response.json()
    assert not day["plan"].get("general"), "Groq didn't write it, so the general steps were used"
    return "\n  " + "\n  ".join([day["plan"]["opening"], *(
        f"{s['title']} ({s['minutes']} min) | {s['how']} | {s['why']} | source: {(s['source'] or {}).get('title')}"
        for s in day["plan"]["steps"])])


async def kept(settings, http) -> str:
    for _ in range(20):  # the notes are written just after the conversation ends
        saved = (await http.get("/api/progress")).json()["conversations"]
        if saved and saved[0]["title"]:
            break
        await asyncio.sleep(1)
    assert saved, "the conversation was not saved"
    assert saved[0]["title"], "no title or summary was written"
    memories = [m["text"] for m in (await http.get("/api/memories")).json()]
    store = Store(settings)
    try:
        raw = [repr(m) async for m in store.db.messages.find()]
        assert raw and not any("stress" in m for m in raw), "stored as plain text"
    finally:
        await store.close()
    return f"title {saved[0]['title']!r}, memories {memories}, messages encrypted in MongoDB\n  {saved[0]['summary']}"


async def talk(http, speech: bytes) -> str:
    ticket = (await http.post("/api/talk")).json()["ticket"]
    async with websockets.connect(API.replace("http", "ws") + "/ws/talk", max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "voice": True, "tz": "UTC", "ticket": ticket}))
        pending = bytearray()

        async def microphone():
            while True:
                frame = bytes(pending[:FRAME]).ljust(FRAME, b"\0")
                del pending[:FRAME]
                await ws.send(frame)
                await asyncio.sleep(FRAME / 2 / MIC_RATE)

        mic = asyncio.create_task(microphone())
        greeting = reply = heard = ""
        spoke_at = final_at = 0.0
        typed = False
        audio = 0
        try:
            async for raw in ws:
                if isinstance(raw, bytes):
                    audio += len(raw)
                    continue
                message = json.loads(raw)
                kind = message["type"]
                if kind == "notice":
                    raise AssertionError(f"the backend reported: {message['code']}")
                if kind == "assistant_delta":
                    if heard:
                        reply += message["text"]
                    else:
                        greeting += message["text"]
                elif kind == "audio_end" and not heard:
                    await asyncio.sleep(0.2)
                    await ws.send(json.dumps({"type": "played", "turn": message["turn"]}))
                    pending.extend(speech)
                    spoke_at = time.monotonic() + len(speech) / 2 / MIC_RATE
                elif kind == "user_final":
                    if not heard:
                        heard, final_at = message["text"], time.monotonic()
                elif kind == "audio_start" and heard and not typed:
                    delay = time.monotonic() - final_at
                elif kind == "audio_end" and heard and not typed:
                    typed = True
                    await ws.send(json.dumps({"type": "text", "text": "A slow walk after dinner usually helps me sleep."}))
                elif kind == "audio_end" and heard:
                    await ws.send(json.dumps({"type": "end"}))
                    break
        finally:
            mic.cancel()
    return (
        f"\n  Greeting:  {greeting.strip()}\n  Said:      {LINE}\n  Heard:     {heard}\n  Reply:     {reply.strip()}"
        f"\n  End of speech to turn detected: {final_at - spoke_at:.2f} s"
        f"\n  Turn detected to first sound:   {delay:.2f} s\n  Audio received: {audio / 2 / VOICE_RATE:.1f} s"
    )


async def main() -> int:
    settings = get_settings()
    failed = False

    async def step(name, work):
        nonlocal failed
        try:
            result = await work
            print(f"ok    {name}: {result if isinstance(result, str) else 'working'}")
            return result
        except Exception as e:
            failed = True
            print(f"FAIL  {name}: {type(e).__name__}: {str(e)[:300]}")

    await step("Groq", check_groq(settings))
    await step("Library", check_library(settings))
    audio = await step("Deepgram voice", synthesise(settings))
    try:
        await through_the_app(settings, to_mic_rate(audio) if audio else None, step)
    except httpx.HTTPError as e:
        failed = True
        print(f"FAIL  Account: {type(e).__name__}: {str(e)[:300]}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
