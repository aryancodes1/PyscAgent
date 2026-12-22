"""Deepgram's Flux sockets: speech in (/v2/listen) and speech out (/v2/speak).

Protocol: https://developers.deepgram.com/reference/speech-to-text/listen-flux
          https://developers.deepgram.com/reference/text-to-speech/speak-flux
"""

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from urllib.parse import urlencode

import websockets

from .config import Settings

log = logging.getLogger(__name__)

MIC_RATE = 16000
VOICE_RATE = 24000

# Markdown would be read aloud, and braces can be taken for pronunciation controls.
_UNSPEAKABLE = re.compile(r"[*_#`{}\\]")


def _connect(settings: Settings, path: str, params: dict):
    return websockets.connect(
        f"{settings.deepgram_ws_url}{path}?{urlencode(params, doseq=True)}",
        additional_headers={"Authorization": f"Token {settings.deepgram_api_key}"},
        max_size=None,
        open_timeout=8,
        close_timeout=1,
    )


_closing: set[asyncio.Task] = set()


def _hang_up(ws) -> None:
    """Close without making the conversation wait for Deepgram's goodbye."""
    task = asyncio.create_task(ws.close())
    _closing.add(task)
    task.add_done_callback(_closing.discard)


class Listener:
    """Turns microphone audio into turns. on_event(event, transcript) gets Flux's own event names."""

    def __init__(self, settings: Settings, keyterms: list[str], on_event: Callable[[str, str], Awaitable[None]],
                 on_lost: Callable[[], Awaitable[None]]):
        self.settings, self.keyterms, self.on_event, self.on_lost = settings, keyterms, on_event, on_lost
        self.ws = None
        self.task: asyncio.Task | None = None

    async def open(self) -> None:
        s = self.settings
        params = {
            "model": s.deepgram_stt_model,
            "encoding": "linear16",
            "sample_rate": MIC_RATE,
            "eot_threshold": s.eot_threshold,
            "eot_timeout_ms": s.eot_timeout_ms,
            "mip_opt_out": str(s.deepgram_opt_out).lower(),
            "keyterm": self.keyterms,
        }
        if s.eager_eot_threshold:
            params["eager_eot_threshold"] = s.eager_eot_threshold
        self.ws = await _connect(s, "/v2/listen", params)
        self.task = asyncio.create_task(self._read())

    async def send(self, pcm: bytes) -> None:
        try:
            await self.ws.send(pcm)
        except websockets.ConnectionClosed:
            pass  # _read reports it

    async def _read(self) -> None:
        try:
            async for raw in self.ws:
                message = json.loads(raw)
                if message["type"] == "TurnInfo":
                    await self.on_event(message["event"], message.get("transcript", ""))
                elif message["type"] == "Error":
                    log.error("Deepgram listen: %s %s", message.get("code"), message.get("description"))
        except websockets.ConnectionClosed as e:
            log.warning("Deepgram listen closed: %s", e)
        await self.on_lost()

    async def close(self) -> None:
        if self.task:
            self.task.cancel()
        if self.ws:
            try:
                await self.ws.send(json.dumps({"type": "CloseStream"}))
            except websockets.ConnectionClosed:
                pass
            _hang_up(self.ws)


class Speaker:
    """Speaks one reply at a time.

    To interrupt, call reset(): it drops the socket, so audio from an abandoned
    reply can never arrive late. The next say() reconnects.
    """

    def __init__(self, settings: Settings, on_audio: Callable[[bytes], Awaitable[None]],
                 on_done: Callable[[], Awaitable[None]], on_lost: Callable[[], Awaitable[None]]):
        self.settings, self.on_audio, self.on_done, self.on_lost = settings, on_audio, on_done, on_lost
        self.ws = None
        self.task: asyncio.Task | None = None
        self.busy = False
        self._lock = asyncio.Lock()

    async def open(self) -> None:
        async with self._lock:
            if self.ws and self.ws.state is websockets.State.OPEN:
                return
            s = self.settings
            self.ws = await _connect(s, "/v2/speak", {
                "model": s.deepgram_voice,
                "encoding": "linear16",
                "sample_rate": VOICE_RATE,
                "mip_opt_out": str(s.deepgram_opt_out).lower(),
            })
            self.task = asyncio.create_task(self._read(self.ws))

    async def say(self, text: str) -> None:
        text = _UNSPEAKABLE.sub("", text)
        if not text:
            return
        await self.open()
        self.busy = True
        await self.ws.send(json.dumps({"type": "Speak", "text": text}))

    async def finish(self) -> None:
        if self.busy and self.ws:
            await self.ws.send(json.dumps({"type": "Flush"}))

    def reset(self) -> None:
        self.busy = False
        self._drop()

    async def _read(self, ws) -> None:
        try:
            async for message in ws:
                if isinstance(message, bytes):
                    await self.on_audio(message)
                    continue
                event = json.loads(message)
                if event["type"] == "SpeechMetadata":
                    self.busy = False
                    await self.on_done()
                elif event["type"] in ("Error", "Warning"):
                    log.warning("Deepgram speak: %s %s", event.get("code"), event.get("description"))
        except websockets.ConnectionClosed as e:
            log.warning("Deepgram speak closed: %s", e)
        if ws is self.ws and self.busy:
            self.busy = False
            await self.on_lost()

    def _drop(self) -> None:
        ws, self.ws = self.ws, None
        if self.task:
            self.task.cancel()
            self.task = None
        if ws:
            _hang_up(ws)

    async def close(self) -> None:
        async with self._lock:  # let a connection in progress finish first
            self._drop()
