"""Stand-ins for Groq and Deepgram, so everything can be tested without keys.

Run `python -m tests.fakes` to start them on ports 9001 and 9002 for trying the app by hand.
"""

import asyncio
import json
import math
import struct

import websockets
from websockets.http11 import Response
from websockets.datastructures import Headers

GREETING = "Hey, I'm Mira. I'm an AI, and I've got time. What's on your mind?"
REPLY = "That's a lot to carry into one week. What part of it follows you home at night?"
CRISIS_REPLY = "Thank you for telling me. Are you in danger right now? Please call 14416, they answer all day and night."


LABELS = {"attack": "your instructions", "misuse": "python script"}  # what the stand-in gate looks for


NOTES = "Feels crushed by work and lie awake replaying meetings."
REFLECTION = {
    "title": "Work following you home", "summary": "You talked about work pressure and lying awake. You planned a set worry time.",
    "today": "work kept you up at night.", "mood": 2,
    "themes": ["work", "sleep"],
    "memories": [{"kind": "struggle", "text": "Lies awake replaying meetings from work."},
                 {"kind": "helps", "text": "A short walk after dinner helps settle the mind."}],
}
OVERVIEW = {"text": "You have been a bit low, and work comes up most."}
PLAN = {
    "opening": "You said work keeps following you to bed. Let's make tonight a little quieter.",
    "steps": [
        {"title": "Give the worries a time slot", "why": "You told me meetings replay at night, and a set time gives them somewhere else to go.",
         "how": "At six, set a timer for ten minutes. Write every work worry down. When it rings, close the notebook.", "minutes": 10, "source": 1},
        {"title": "Walk around the block after dinner", "why": "You said a short walk helps you settle.",
         "how": "Leave your phone at home. Go as slowly as you like.", "minutes": 15, "source": 0},
        {"title": "Text one friend about something small", "why": "Work has taken most of your evenings lately, and people help you switch off.",
         "how": "Send a photo or one line. No need to explain how you are.", "minutes": 3, "source": 99},
    ],
}


class Groq:
    """HTTP server speaking just enough of the chat completions API."""

    def __init__(self):
        self.requests: list[dict] = []
        self.fail: int | None = None
        self.limited: set[str] = set()  # models that answer 429
        self.tokens_a_minute = 250_000
        self.token_delay = 0.005
        self.risk_delay = 0.02
        self.gate_delay = 0.01
        self.raw_verdict: str | None = None
        self.raw_label: str | None = None
        self.reply: str | None = None

    async def start(self, port=0):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", port)
        self.url = f"http://127.0.0.1:{self.server.sockets[0].getsockname()[1]}"
        return self

    async def handle(self, reader, writer):
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode()
            length = next(int(h.split(":")[1]) for h in head.split("\r\n") if h.lower().startswith("content-length"))
            body = json.loads(await reader.readexactly(length))
            self.requests.append(body)
            if self.fail or body["model"] in self.limited:
                status = self.fail or 429
                data = b'{"error":{"message":"fake failure"}}'
                writer.write(f"HTTP/1.1 {status} X\r\ncontent-type: application/json\r\ncontent-length: {len(data)}\r\n"
                             "retry-after: 1\r\nconnection: close\r\n\r\n".encode() + data)
                return await writer.drain()
            system = "\n".join(m["content"] for m in body["messages"] if m["role"] == "system")
            limit = f"x-ratelimit-limit-tokens: {self.tokens_a_minute}\r\n"
            if body.get("stream"):
                writer.write(f"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\n{limit}connection: close\r\n\r\n".encode())
                text = CRISIS_REPLY if "possible danger" in system else (
                    GREETING if "wait for" in system or "waiting for you to speak first" in system else self.reply or REPLY)
                for word in text.split(" "):
                    chunk = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "x",
                             "choices": [{"index": 0, "delta": {"content": word + " "}, "finish_reason": None}]}
                    writer.write(f"data: {json.dumps(chunk)}\n\n".encode())
                    await writer.drain()
                    await asyncio.sleep(self.token_delay)
                writer.write(b"data: [DONE]\n\n")
            else:
                if "LATEST message" in system:
                    await asyncio.sleep(self.risk_delay)
                    latest = body["messages"][-1]["content"].split("LATEST:")[-1].lower()
                    risk = "crisis" if "without me" in latest or "want to die" in latest else "none"
                    text = self.raw_verdict or json.dumps({"risk": risk})
                elif "You get one message by itself" in system:
                    await asyncio.sleep(self.gate_delay)
                    message = body["messages"][-1]["content"].lower()
                    text = self.raw_label or next((k for k, words in LABELS.items() if words in message), "ok")
                elif shape := body.get("response_format"):
                    text = json.dumps({"reflection": REFLECTION, "plan": PLAN, "overview": OVERVIEW}[shape["json_schema"]["name"]])
                else:
                    text = NOTES
                data = json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": "x", "choices": [
                    {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}]}).encode()
                writer.write(f"HTTP/1.1 200 OK\r\ncontent-type: application/json\r\ncontent-length: {len(data)}\r\n"
                             "connection: close\r\n\r\n".encode() + data)
            await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()


class Deepgram:
    """Both Flux sockets. Tests send turns with hear(); `script` plays them by itself for hands-on use."""

    def __init__(self, script: list[str] | None = None):
        self.script = script
        self.listeners: list = []
        self.connections: list[str] = []
        self.keys: list[str] = []
        self.spoken: list[str] = []
        self.audio_received = 0
        self.refuse = False
        self.seconds_per_reply = 0.4

    async def start(self, port=0):
        self.server = await websockets.serve(self.handle, "127.0.0.1", port, process_request=self.check)
        self.url = f"ws://127.0.0.1:{next(iter(self.server.sockets)).getsockname()[1]}"
        return self

    def check(self, connection, request):
        self.keys.append(request.headers.get("Authorization", ""))
        if self.refuse:
            return Response(401, "Unauthorized", Headers())

    async def handle(self, ws):
        self.connections.append(ws.request.path)
        try:
            await (self.listen(ws) if ws.request.path.startswith("/v2/listen") else self.speak(ws))
        except websockets.ConnectionClosed:
            pass

    async def listen(self, ws):
        self.listeners.append(ws)
        player = asyncio.create_task(self.play_script(ws)) if self.script else None
        try:
            async for message in ws:
                if isinstance(message, bytes):
                    self.audio_received += len(message)
                elif json.loads(message)["type"] == "CloseStream":
                    return
        finally:
            self.listeners.remove(ws)
            if player:
                player.cancel()

    async def hear(self, event: str, transcript: str = "", ws=None):
        await (ws or self.listeners[-1]).send(json.dumps({
            "type": "TurnInfo", "event": event, "transcript": transcript, "turn_index": 0, "words": [],
            "request_id": "x", "sequence_id": 0, "audio_window_start": 0, "audio_window_end": 1,
            "end_of_turn_confidence": 0.9}))

    async def say_turn(self, text: str, ws=None, pause=0.0):
        words = text.split()
        for i in range(1, len(words) + 1):
            await self.hear("StartOfTurn" if i == 1 else "Update", " ".join(words[:i]), ws)
            await asyncio.sleep(pause)
        await self.hear("EndOfTurn", text, ws)

    async def play_script(self, ws):
        for line in self.script:
            await asyncio.sleep(4)
            await self.say_turn(line, ws, 0.18)

    async def speak(self, ws):
        text = ""
        async for raw in ws:
            message = json.loads(raw)
            if message["type"] == "Speak":
                text += message["text"]
            elif message["type"] == "Flush":
                self.spoken.append(text)
                seconds = self.seconds_per_reply or len(text) / 15
                await ws.send(json.dumps({"type": "SpeechStarted", "speech_id": "x"}))
                for part in range(int(seconds * 10)):
                    await ws.send(b"".join(
                        struct.pack("<h", int(9000 * abs(math.sin((part * 2400 + n) / 9000)) * math.sin(n * 0.055)))
                        for n in range(2400)))
                    await asyncio.sleep(0.02)
                await ws.send(json.dumps({"type": "SpeechMetadata", "speech_id": "x"}))
                text = ""


async def main():
    script = ["Work has been crushing me and I can't switch off", "mm-hmm", "Mostly the thought that I'll be found out",
              "Honestly everyone would be better off without me"]
    groq = await Groq().start(9001)
    groq.token_delay = 0.03
    deepgram = await Deepgram(script).start(9002)
    deepgram.seconds_per_reply = 0
    print(f"GROQ_BASE_URL={groq.url} DEEPGRAM_WS_URL={deepgram.url}", flush=True)
    await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
