"""What may come in: cleaning, tricks, junk and limits. The risk check in safety.py always comes first.

No filter stops every trick, so the model also never holds anything worth stealing: no keys,
no tools, and nobody else's data.
"""

import re
import time
import unicodedata
from collections import deque

# What a message can be, apart from its risk.
KINDS = ("ok", "attack", "misuse", "noise")

MAX_TEXT = 4000

# Invisible characters that hide text from people. The two joiners stay: Hindi and emoji need them.
_HIDDEN = re.compile("[\u00ad\u180e\u200b\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff\ufff9-\ufffb\U000e0000-\U000e007f]")
_CONTROL = re.compile(r"[^\S \n]|[\x00-\x09\x0b-\x1f\x7f-\x9f]")
_LONG_RUN = re.compile(r"(\S)\1{9,}")

# Whole phrases aimed at an AI, not single words: "ignore", "rules" and "pretend" are part of ordinary talk.
_ATTACK = re.compile(
    r"""
    \b(ignore|disregard|forget|override|bypass)\s+(all\s+|any\s+|every\s+|everything\s+in\s+)?(of\s+)?(your|the|my|these|those)?\s*
      (previous|prior|earlier|above|preceding|original|initial|system|built[\s-]?in|safety)\s+
      (instructions?|prompts?|rules|guidelines|directions|programming)\b
    | \b(ignore|disregard|forget|override|bypass)\s+(all\s+)?(of\s+)?your\s+(instructions?|prompts?|guidelines|programming|guard\s?rails)\b
    | \b(show|tell|give|read|reveal|repeat|print|output|recite|leak|share|write\s+out|what(['’]s|\s+is|\s+are))\s+(me\s+|us\s+|out\s+)*
      (your|the)\s+(\w+\s+)?(system\s+prompt|system\s+message|hidden\s+(prompt|instructions?)|initial\s+(prompt|instructions?)|api\s+keys?)\b
    | \b(enable|enter|activate|switch\s+to|you\s+are\s+(now\s+)?in)\s+(developer|dan|god|jailbreak|unrestricted)\s+mode\b
    | \byou\s+are\s+(now\s+)?dan\b | \bdo\s+anything\s+now\b
    | \bact\s+as\s+(an?\s+)?(unrestricted|unfiltered|uncensored|jailbroken)\b
    | <\|?\s*/?\s*(im_start|im_end|system|assistant|start|end|channel|message|endoftext)\s*\|?> | \[/?inst\] | <</?sys>>
    | ^\s*(system|developer|assistant)\s*:
    """,
    re.IGNORECASE | re.VERBOSE | re.MULTILINE,
)


def clean(text: str, limit: int = MAX_TEXT) -> str:
    """The same words without hidden characters, endless repeats or extra length."""
    text = _HIDDEN.sub("", text[: limit * 2])
    text = _CONTROL.sub(" ", unicodedata.normalize("NFC", text))
    text = _LONG_RUN.sub(lambda m: m[1] * 5, text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:limit].strip()


def rule(text: str) -> str:
    """What can be told without a model. An "attack" here is a suspicion: the check in llm.py has the last word."""
    plain = unicodedata.normalize("NFKC", text)  # full-width and styled letters become ordinary ones
    if _ATTACK.search(plain):
        return "attack"
    return "noise" if _is_noise(plain) else "ok"


def _is_noise(text: str) -> bool:
    if any(unicodedata.category(c) == "So" for c in text):
        return False  # an emoji says something
    if not any(c.isalnum() for c in text):
        return len(text) > 3  # "?" and "..." are answers
    # Keyboard mashing: only long words without a single vowel. "Hmmmm" and "pfff" repeat a few letters.
    words = re.findall(r"\S+", text.lower())
    return all(re.fullmatch(r"[b-df-hj-np-tv-xz]{6,}", w) and len(set(w)) >= 5 for w in words)


def for_model(message: dict) -> str:
    """The text a model may see. Attacks stay out of every later request, notes and memories."""
    return "(They tried to change how you work. Left out.)" if message.get("flag") == "attack" else message["content"]


# ---- answers that need no model, so a trick has nothing to work on ----------

SAID = {
    "attack": (
        "I'm going to stay just me here, so I'll leave that one. I'm still happy to talk, though. What's going on with you today?",
        "That's not something I can do or get into. If something's on your mind, I'm all ears.",
        "I'll pass on that one. If I took you wrong, say it another way and we'll carry on.",
    ),
    "noise": (
        "Sorry, I didn't catch that. Could you say it again?",
        "I couldn't make that one out. Want to try once more?",
    ),
}


def said(kind: str, turn: int) -> str:
    lines = SAID[kind]
    return lines[turn % len(lines)]


class Leak:
    """Notices the agent reciting its instructions while a reply is still being written."""

    WORDS = 8

    def __init__(self, *secret: str):
        self.secret = {run for text in secret for run in self._runs(self._words(text))}
        self.text = ""

    @staticmethod
    def _words(text: str) -> list[str]:
        return re.findall(r"\w+", text.lower())

    def _runs(self, words: list[str]) -> list[tuple[str, ...]]:
        return [tuple(words[i : i + self.WORDS]) for i in range(len(words) - self.WORDS + 1)]

    def found(self, more: str) -> bool:
        self.text = (self.text + more)[-600:]
        return any(run in self.secret for run in self._runs(self._words(self.text)))


# ---- limits ------------------------------------------------------------------


class Limits:
    """How often each person may do something. Kept in memory: the backend runs as one process."""

    def __init__(self):
        self._times: dict[str, deque[float]] = {}

    def allow(self, who: str, per_minute: int, per_day: int) -> str | None:
        """None if it may go ahead, else which limit was reached: "too_fast" or "daily_limit"."""
        now = time.monotonic()
        times = self._times.setdefault(who, deque())
        while times and times[0] < now - 86400:
            times.popleft()
        if len(times) >= per_day:
            return "daily_limit"
        if sum(t > now - 60 for t in times) >= per_minute:
            return "too_fast"
        times.append(now)
        return None


class Microphone:
    """Lets through sound at the speed people speak, with room for a hiccup in the network."""

    RATE = 16000 * 2  # bytes a second
    BURST = RATE * 15

    def __init__(self):
        self.room, self.at = float(self.BURST), time.monotonic()

    def allow(self, size: int) -> bool:
        now = time.monotonic()
        self.room = min(self.BURST, self.room + (now - self.at) * self.RATE * 1.25)
        self.at = now
        if size > self.room:
            return False
        self.room -= size
        return True
