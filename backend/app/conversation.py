"""One live conversation: microphone in, turn-taking, reply, voice out.

Messages with the browser are listed in backend/CONTEXT.md.
"""

import asyncio
import contextlib
import json
import logging
import re
import time
from collections import deque
from datetime import timedelta

import groq
from fastapi import WebSocket, WebSocketDisconnect

from . import guard, helplines, prompts, safety
from .config import Settings
from .deepgram import Listener, Speaker
from .llm import LLM, LimitReached
from .memory import Memory, tokens, utc, zone
from .store import User, now

log = logging.getLogger(__name__)

# Rough speaking speed, used to work out how much of a reply was heard.
CHARS_PER_SECOND = 15
RECONNECT_DELAYS = (0, 0.5, 1.5, 3)
# Coming back within this time carries on a conversation that dropped, and remembers one that was ended word for word.
RESUME_WITHIN = timedelta(minutes=30)
BODY_TURNS = 4  # messages from them during which a symptom they mentioned stays in view
MESSAGES_A_MINUTE = 120  # from the browser, not counting sound
AUDIO_BACKLOG = 60  # 80 ms frames kept while speech recognition reconnects

# Sounds people make to show they are listening. "Yes" and "no" are left out:
# those are answers.
_BACKCHANNEL = re.compile(
    r"(?:(?:m+|h+m+|m+h+m+|mm+[\s-]*hm+|uh[\s-]*huh|u+h+|u+m+|a+h+|o+h+|yeah|yep|ok|okay|right|sure|i see|got it|haan|achh?a)[\s,.!?…-]*){1,3}",
    re.IGNORECASE,
)


def is_backchannel(text: str) -> bool:
    return bool(_BACKCHANNEL.fullmatch(text.strip()))


class Conversation:
    def __init__(self, ws: WebSocket, settings: Settings, memory: Memory, llm: LLM, user: User, tz: str, topic: str,
                 limits: guard.Limits):
        self.ws, self.settings, self.memory, self.llm, self.user = ws, settings, memory, llm, user
        self.store, self.limits = memory.store, limits
        self.profile = user.profile
        self.tz = zone(tz)
        self.topic = topic
        self.saving = bool(user.profile.get("remember", True))
        self.id: str | None = None  # in MongoDB, once there is something to save
        self.history: list[dict] = []  # messages not yet folded into the notes
        self.notes = ""  # running notes on the folded part
        self.seq = 0
        self.known: dict = {"memories": [], "text": ""}
        self.opening = "greeting"
        self.compacting: asyncio.Task | None = None
        self.risk = "none"
        self.turn = 0
        self.leaving: int | None = None  # the code this conversation is closed with
        self.spoke_at = time.monotonic()
        self.microphone = guard.Microphone()
        self.messages: deque[float] = deque(maxlen=MESSAGES_A_MINUTE)

        self.reply: asyncio.Task | None = None
        self.check: asyncio.Task | None = None
        self.confirmed = asyncio.Event()  # set once the user's turn is really over
        self.draft_text: str | None = None  # what an early draft is answering

        self.voice = False
        self.listener: Listener | None = None
        self.speaker: Speaker | None = None
        self.playing = False  # the browser still has audio to play
        self.ducked = False
        self.backlog: deque[bytes] = deque(maxlen=AUDIO_BACKLOG)
        self.background: set[asyncio.Task] = set()
        self._send_lock = asyncio.Lock()
        self._save_lock = asyncio.Lock()
        self.saves: set[asyncio.Task] = set()

    # ---- lifecycle -------------------------------------------------------

    async def run(self, voice: bool) -> None:
        try:
            await self.prepare()
            await self.send("ready", agent=self.settings.agent_name)
            if voice:
                await self.set_voice(True)
            self.respond(None)
            self.spawn(self.watch_clock())
            while True:
                message = await self.ws.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if (audio := message.get("bytes")) is not None:
                    await self.on_microphone(audio)
                elif text := message.get("text"):
                    if self.is_flood():
                        await self.leave(4429)
                    if self.leaving or not await self.on_message(text):
                        break
        except WebSocketDisconnect:
            pass
        finally:
            await self.cancel_reply()
            await self.set_voice(False)
            await self.wrap_up()
            for task in self.background:
                task.cancel()

    async def leave(self, code: int) -> None:
        """Close from this side. The reason goes in a message too, because some hosts drop the code."""
        if self.leaving:
            return
        self.leaving = code
        await self.send("refused", code=code)
        with contextlib.suppress(Exception):
            await self.ws.close(code)

    async def watch_clock(self) -> None:
        """A forgotten tab shouldn't keep a microphone and two paid connections open."""
        started = time.monotonic()
        while not self.leaving:
            await asyncio.sleep(min(5, self.settings.idle_minutes * 20))
            idle = time.monotonic() - self.spoke_at > self.settings.idle_minutes * 60
            if idle or time.monotonic() - started > self.settings.longest_minutes * 60:
                await self.leave(4408)

    def is_flood(self) -> bool:
        now = time.monotonic()
        self.messages.append(now)
        return len(self.messages) == MESSAGES_A_MINUTE and now - self.messages[0] < 60

    async def on_message(self, raw: str) -> bool:
        try:
            message = json.loads(raw)
            kind = message["type"]
        except (ValueError, TypeError, KeyError):
            return True
        if kind == "text" and (text := guard.clean(str(message.get("text", "")))):
            await self.interrupt()
            await self.take_turn(text)
        elif kind == "hush":
            await self.interrupt()
        elif kind == "voice":
            await self.set_voice(bool(message.get("on")))
        elif kind == "played" and message.get("turn") == self.turn:
            self.playing = False
        elif kind == "heard":
            self.trim(message.get("turn"), message.get("ms"))
        elif kind == "end" and (self.id or self.saves):
            self.save(lambda: self.store.update_conversation(self.user, self.id, ended=True))
        return kind != "end"

    async def send(self, kind: str, **data) -> None:
        await self._send(self.ws.send_json, {"type": kind, **data})

    async def _send(self, method, payload) -> None:
        async with self._send_lock:
            try:
                await method(payload)
            except (WebSocketDisconnect, RuntimeError):
                pass  # the browser has gone; run() will notice

    def spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self.background.add(task)
        task.add_done_callback(self.background.discard)
        return task

    # ---- memory ----------------------------------------------------------

    async def prepare(self) -> None:
        """Load what is known about this person. A conversation that dropped is picked up again;
        after End, a new one starts."""
        if not self.saving:
            return
        try:
            recent = [c for c in await self.store.conversations(self.user, limit=5)
                      if now() - c["updated_at"] < RESUME_WITHIN]
            last = recent[0] if recent else None
            carry_on = last and not last["ended"] and not self.topic
            self.known = await self.memory.background(self.user, self.tz, just_ended=None if carry_on else last)
            # Starting afresh right after a crisis doesn't mean the danger has passed.
            if any(c.get("crisis") for c in recent):
                self.risk = "crisis"
            if carry_on:
                self.id, self.notes = last["id"], last.get("notes", "")
                messages = await self.store.messages(self.user, self.id)
                self.history = [{**m, "saved": True} for m in messages if m["seq"] >= last["compacted"]]
                self.seq = messages[-1]["seq"] + 1 if messages else 0
                self.opening = "returning"
                await self.send("history", lines=[
                    {"role": m["role"], "text": m["content"], "at": utc(m["at"])} for m in messages[-60:]])
            if self.risk == "crisis":
                await self.send("crisis", helplines=helplines.for_country(self.profile.get("country")))
        except Exception:
            log.exception("Could not load earlier conversations")
        self.spawn(self.memory.catch_up(self.user, self.tz, skip=self.id))

    def add(self, role: str, content: str) -> dict:
        message = {"role": role, "content": content, "at": now(), "seq": self.seq}
        self.seq += 1
        self.history.append(message)
        return message

    def save(self, work) -> None:
        """Runs a database write in the background, in order."""
        async def run():
            async with self._save_lock:
                try:
                    if self.id is None:
                        self.id = await self.store.create_conversation(self.user)
                    await work()
                except Exception:
                    log.exception("Could not save part of the conversation")

        if self.saving:
            task = asyncio.create_task(run())
            self.saves.add(task)
            task.add_done_callback(self.saves.discard)

    def save_message(self, message: dict) -> None:
        # Nothing is stored until the person has said something.
        if any(m["role"] == "user" for m in self.history) or self.notes:
            unsaved = [m for m in self.history if not m.get("saved")]
            for m in {id(m): m for m in [*unsaved, message]}.values():
                m["saved"] = True
                copy = dict(m)
                self.save(lambda copy=copy: self.store.save_message(self.user, self.id, copy))

    async def compact(self) -> None:
        """Fold the oldest messages into the running notes when the token budget is nearly used."""
        fixed = tokens(prompts.core(self.settings.agent_name)) + tokens(self.known["text"]) + 700
        old = self.memory.to_fold(self.history, self.notes, fixed)
        if not old:
            return
        try:
            notes = await self.memory.compact(self.notes, old, self.tz)
        except Exception as e:
            log.warning("Could not compact the conversation yet: %s", e.__class__.__name__)
            return
        folded = {m["seq"] for m in old}
        self.notes = notes
        self.history = [m for m in self.history if m["seq"] not in folded]
        upto = max(folded) + 1
        self.save(lambda: self.store.update_conversation(self.user, self.id, {"notes": notes}, compacted=upto))
        log.info("Compacted %d messages", len(old))

    async def wrap_up(self) -> None:
        if self.saves:
            await asyncio.wait(self.saves, timeout=10)
        if not self.id:
            return
        try:
            conversation = await self.store.conversation(self.user, self.id)
            if conversation and not conversation["reflected"]:
                await self.memory.reflect(self.user, conversation, self.tz)
        except Exception as e:
            # catch_up() tries again next time.
            log.warning("Could not reflect on the conversation: %s", e.__class__.__name__)

    # ---- turn-taking -----------------------------------------------------

    @property
    def agent_active(self) -> bool:
        """The agent is speaking, or preparing a reply to a finished turn."""
        replying = self.reply is not None and not self.reply.done() and self.confirmed.is_set()
        return replying or self.playing or bool(self.speaker and self.speaker.busy)

    async def on_speech(self, event: str, transcript: str) -> None:
        transcript = guard.clean(transcript)
        if transcript:
            self.spoke_at = time.monotonic()

        if event in ("StartOfTurn", "Update"):
            if self.agent_active:
                if not transcript:
                    return
                if is_backchannel(transcript):
                    # Lower the voice, but keep going unless they really mean to talk.
                    if not self.ducked:
                        self.ducked = True
                        await self.send("duck", on=True)
                    return
                await self.interrupt()
            if transcript:
                await self.send("user_partial", text=transcript)

        elif event == "EagerEndOfTurn":
            if transcript and not self.agent_active:
                await self.cancel_reply()
                self.draft_text = transcript
                self.respond(transcript, confirmed=False)

        elif event == "TurnResumed":
            if self.draft_text is not None:
                await self.cancel_reply()

        elif event == "EndOfTurn":
            if self.agent_active:
                if not transcript or is_backchannel(transcript):
                    await self.unduck()
                    return
                await self.interrupt()
            await self.unduck()
            if not transcript:
                return
            if self.draft_text != transcript or not self.reply:
                await self.cancel_reply()
            await self.take_turn(transcript)

    async def unduck(self) -> None:
        if self.ducked:
            self.ducked = False
            await self.send("duck", on=False)

    async def take_turn(self, text: str) -> None:
        """Answer a finished turn, unless this person is over their limit. Words that point to danger always count."""
        self.spoke_at = time.monotonic()
        settings = self.settings
        over = self.limits.allow(f"turn:{self.user.id}", settings.turns_a_minute, settings.turns_a_day)
        if over and not safety.keyword_hit(text):
            await self.send("user_partial", text="")
            await self.send("notice", code=over)
            await self.cancel_reply()
            return
        await self.accept(text)
        if self.draft_text == text:  # an early draft is already answering this
            self.draft_text = None
            self.confirmed.set()
        else:
            self.respond(text)

    async def accept(self, text: str) -> None:
        self.save_message(self.add("user", text))
        await self.send("user_final", text=text)

    async def interrupt(self) -> None:
        was_active = self.agent_active
        await self.cancel_reply()
        # Silence the source before telling the browser, so no late audio slips through.
        if self.speaker and self.speaker.busy:
            self.speaker.reset()
            self.spawn(self.warm_up())
        self.playing = self.ducked = False
        if was_active:
            await self.send("interrupt")

    async def cancel_reply(self) -> None:
        self.draft_text = None
        if self.reply and not self.reply.done():
            self.reply.cancel()
            await asyncio.wait([self.reply])
        # A check on a finished turn runs on, so interrupting can't hide a warning sign.
        if self.check and not self.confirmed.is_set():
            self.check.cancel()
        self.reply = self.check = None

    def trim(self, turn, ms) -> None:
        """Cut an interrupted reply back to roughly what the user heard."""
        if not isinstance(ms, (int, float)):
            return
        for i, message in enumerate(self.history):
            if message.get("turn") != turn or turn is None:
                continue
            keep = int(ms / 1000 * CHARS_PER_SECOND)
            if ms < 300:
                del self.history[i]
                if message.get("saved"):
                    self.save(lambda: self.store.delete_message(self.user, self.id, message["seq"]))
            elif keep < len(message["content"]):
                message["content"] = message["content"][:keep].rsplit(" ", 1)[0] + "—"
                if message.get("saved"):
                    self.save_message(message)
            return

    # ---- replying --------------------------------------------------------

    def respond(self, text: str | None, confirmed: bool = True) -> None:
        self.confirmed = asyncio.Event()
        if confirmed:
            self.confirmed.set()
        self.check = None
        history = list(self.history)
        if text is not None:
            if not confirmed:
                history.append({"role": "user", "content": text})
            self.check = self.spawn(self.assess(history, self.confirmed))
        self.reply = asyncio.create_task(self._reply(history, self.check, self.confirmed))

    async def assess(self, history: list[dict], confirmed: asyncio.Event) -> str:
        """What the message is, apart from its risk, which goes to self.risk."""
        text = history[-1]["content"]
        if guard.rule(text) == "noise":
            return "noise"  # nothing to judge, so save the request
        risk, kind = await self.llm.assess(history)
        await confirmed.wait()
        self.risk = safety.highest(self.risk, risk)
        if risk == "crisis":
            self.save(lambda: self.store.update_conversation(self.user, self.id, {"crisis": True}))
            await self.send("crisis", helplines=helplines.for_country(self.profile.get("country")))
        if kind in ("attack", "misuse"):
            log.info("Turned away: %s", kind)
            message = next((m for m in reversed(self.history) if m["role"] == "user" and m["content"] == text), None)
            if message:
                message["flag"] = kind
                self.save_message(message)
        return kind

    async def _reply(self, history: list[dict], check: asyncio.Task | None, confirmed: asyncio.Event) -> None:
        drafts: list[asyncio.Task] = []
        greeting = check is None

        def draft(risk: str, kind: str = "ok") -> asyncio.Queue:
            queue: asyncio.Queue = asyncio.Queue()
            if kind in guard.SAID:
                queue.put_nowait(guard.said(kind, self.turn))
                queue.put_nowait(None)
            else:
                drafts.append(asyncio.create_task(self._draft(risk, kind, greeting, history, queue)))
            return queue

        try:
            # Write the reply and check for risk at the same time. If the check
            # finds something, that draft is thrown away unheard.
            risk, kind = self.risk, "ok"
            suspect = not greeting and guard.rule(history[-1]["content"]) != "ok"
            queue = None if suspect else draft(risk)
            if check:
                kind = await asyncio.shield(check)
            await confirmed.wait()
            again = queue is None or self.risk != risk or kind != "ok"
            if self.risk == "crisis" and kind != "noise":
                kind = "ok"  # after a crisis, never turn them away
            if again:
                for task in drafts:
                    task.cancel()
                queue = draft(self.risk, kind)
            await self._deliver(queue)
            if self.risk == "concern":
                self.risk = "none"  # asked about; a crisis stays for the whole conversation
            if self.compacting is None or self.compacting.done():
                self.compacting = self.spawn(self.compact())
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Reply failed")
            await self.send("notice", code="error")
        finally:
            for task in drafts:
                task.cancel()

    async def _draft(self, risk: str, kind: str, greeting: bool, history: list[dict], queue: asyncio.Queue) -> None:
        try:
            live = prompts.risk(risk, self.profile.get("country"))
            if not live and kind == "misuse":
                live = prompts.load("misuse")
            elif not live and not greeting and self.body_came_up(history):
                live = prompts.load("body").replace("{emergency}", helplines.emergency(self.profile.get("country")))
            elif not live and not greeting and guard.asks_to_hold(history[-1]["content"]):
                live = prompts.load("breathing")
            elif not live and greeting:
                live = prompts.load("topic").replace("{topic}", self.topic) if self.topic else prompts.load(self.opening)
            elif not live:
                live = await self.memory.recall(history[-1]["content"], self.known["memories"])
            messages = self.memory.build(
                agent=self.settings.agent_name, profile=self.profile, background=self.known["text"], notes=self.notes,
                history=history, live=live, tz=self.tz)
            async for text in self.llm.reply(messages):
                queue.put_nowait(text)
            queue.put_nowait(None)
        except Exception as e:
            queue.put_nowait(e)

    @staticmethod
    def body_came_up(history: list[dict]) -> bool:
        """Also for a few messages afterwards: the answer to "is it new?" rarely names the symptom again."""
        recent = [m["content"] for m in history if m["role"] == "user"][-BODY_TURNS:]
        return any(guard.about_the_body(text) for text in recent)

    async def _deliver(self, queue: asyncio.Queue) -> None:
        self.turn += 1
        message: dict = {"content": ""}
        turn = self.turn
        speaker = self.speaker if self.voice else None

        async def emit(text: str) -> None:
            nonlocal speaker, message
            if not message["content"]:
                text = text.lstrip()
                if not text:
                    return
                message = self.add("assistant", "")
                message["turn"] = turn
                await self.send("assistant_start", turn=turn)
            message["content"] += text
            await self.send("assistant_delta", text=text)
            if speaker and self.speaker is speaker:  # voice may be switched off mid-reply
                try:
                    await speaker.say(text)
                except Exception as e:
                    log.warning("Could not speak: %s", e)
                    speaker = None
                    await self.send("notice", code="no_speech")

        try:
            await self._speak_queue(queue, emit)
            if not message["content"]:
                await emit(self.fallback())
        finally:
            if message["content"]:
                self.save_message(message)  # also what was said before an interruption
        if speaker and self.speaker is speaker:
            try:
                await speaker.finish()
            except Exception as e:
                log.warning("Could not finish speaking: %s", e)
        await self.send("assistant_done")

    async def _speak_queue(self, queue: asyncio.Queue, emit) -> None:
        leak, breath = guard.Leak(prompts.load("persona"), prompts.load("safety_policy")), guard.Breath()
        while (item := await queue.get()) is not None:
            if isinstance(item, Exception):
                log.warning("Groq failed: %s: %s", item.__class__.__name__, item)
                await self.send("notice", code=_explain(item))
                break
            if leak.found(item):
                log.warning("Stopped a reply that recited the instructions")
                await emit("... " + guard.said("attack", self.turn))
                break
            if ready := breath.pass_on(item):
                await emit(ready)
        else:
            if last := breath.rest():
                await emit(last)

    def fallback(self) -> str:
        if self.risk == "crisis":
            contact = helplines.for_country(self.profile.get("country"))[0]
            return (
                "I'm really glad you told me. I'm having trouble finding my words right now, and you deserve "
                f"a real person with you. Please contact {contact['name']}, at {contact['contact']}, now. "
                "If you're in immediate danger, call your local emergency number."
            )
        if not self.history:
            return f"Hi, I'm {self.settings.agent_name}. I'm an AI you can talk things through with. What's on your mind?"
        return "Sorry, I lost my train of thought for a moment. Could you say that again?"

    # ---- voice -----------------------------------------------------------

    async def set_voice(self, on: bool) -> None:
        if on == self.voice:
            return
        if on:
            if not self.settings.deepgram_api_key:
                await self.send("voice", on=False)
                await self.send("notice", code="voice_unavailable")
                return
            self.speaker = Speaker(self.settings, self.on_audio, self.on_audio_end, self.on_audio_end)
            try:
                await asyncio.gather(self.open_listener(), self.speaker.open())
            except Exception as e:
                log.warning("Voice could not start: %s", e)
                await self._close_voice()
                await self.send("voice", on=False)
                await self.send("notice", code="voice_unavailable")
                return
            self.voice = True
        else:
            self.voice = False
            self.playing = self.ducked = False
            await self._close_voice()
        await self.send("voice", on=on)

    async def _close_voice(self) -> None:
        listener, speaker = self.listener, self.speaker
        self.listener = self.speaker = None
        self.backlog.clear()
        if listener:
            await listener.close()
        if speaker:
            await speaker.close()

    async def open_listener(self) -> None:
        terms = [t for t in (self.settings.agent_name, self.profile.get("name")) if t]
        listener = Listener(self.settings, terms, self.on_speech, self.on_listener_lost)
        await listener.open()
        self.listener = listener

    async def on_listener_lost(self) -> None:
        self.listener = None
        for delay in RECONNECT_DELAYS:
            await asyncio.sleep(delay)
            if not self.voice:
                return
            try:
                await self.open_listener()
            except Exception as e:
                log.warning("Reconnecting to speech recognition failed: %s", e)
                continue
            while self.backlog and self.listener:
                await self.listener.send(self.backlog.popleft())
            return
        await self.send("notice", code="voice_lost")
        await self.set_voice(False)

    async def on_microphone(self, pcm: bytes) -> None:
        if not self.voice or len(pcm) > 65536 or len(pcm) % 2 or not self.microphone.allow(len(pcm)):
            return
        if self.listener:
            await self.listener.send(pcm)
        else:
            self.backlog.append(pcm)

    async def warm_up(self) -> None:
        """Reconnect after an interruption while the user is still talking."""
        try:
            if self.speaker:
                await self.speaker.open()
        except Exception as e:
            log.warning("Could not reconnect the voice: %s", e)

    async def on_audio(self, pcm: bytes) -> None:
        if not self.playing:
            self.playing = True
            await self.send("audio_start", turn=self.turn)
        await self._send(self.ws.send_bytes, pcm)

    async def on_audio_end(self) -> None:
        await self.send("audio_end", turn=self.turn)


def _explain(error: Exception) -> str:
    if isinstance(error, LimitReached):
        return "rate_limit"
    if isinstance(error, (groq.AuthenticationError, groq.PermissionDeniedError)):
        return "groq_key"
    return "error"
