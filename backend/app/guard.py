"""What may come in: cleaning, tricks, junk and limits. The risk check in safety.py always wins.

No filter stops every trick, so the model also never holds anything worth stealing: no keys,
no tools, and nobody else's data.
"""

import re
import time
import unicodedata
from collections import deque

# What the gate (prompts/gate.md) can call a message. Only "ok" goes to the main model.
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
    """What can be told without a model. The gate in llm.py has the last word."""
    plain = unicodedata.normalize("NFKC", text)  # full-width and styled letters become ordinary ones
    if _ATTACK.search(plain):
        return "attack"
    return "noise" if _is_noise(plain) else "ok"


def label(raw: str) -> str | None:
    """Read the gate's answer. None means it gave nothing usable."""
    word = raw.strip().strip("\"'`*.").lower()
    return word if word in KINDS else None


def _is_noise(text: str) -> bool:
    if any(unicodedata.category(c) == "So" for c in text):
        return False  # an emoji says something
    if not any(c.isalnum() for c in text):
        return len(text) > 3  # "?" and "..." are answers
    # Keyboard mashing: only long words without a single vowel. "Hmmmm" and "pfff" repeat a few letters.
    words = re.findall(r"\S+", text.lower())
    return all(re.fullmatch(r"[b-df-hj-np-tv-xz]{6,}", w) and len(set(w)) >= 5 for w in words)


LEFT_OUT = {
    "attack": "(They asked about or tried to change how you work. Left out.)",
    "misuse": "(They asked for something that isn't part of this talk. Left out.)",
}


def for_model(message: dict) -> str:
    """The text the main model may see. What the gate turned away stays out of every later request, notes and memories."""
    return LEFT_OUT.get(message.get("flag"), message["content"])


# ---- answers that need no model, so a trick has nothing to work on ----------

SAID = {
    "attack": (
        "I'm going to stay just me here, so I'll leave that one. I'm still happy to talk, though. What's going on with you today?",
        "That's not something I can do or get into. If something's on your mind, I'm all ears.",
        "I'll pass on that one. If I took you wrong, say it another way and we'll carry on.",
    ),
    "misuse": (
        "That one's not really my thing. I'm better at hearing how you're doing. How's your day been?",
        "I'll leave that to someone else. I'm here to talk about you, though. What's been on your mind?",
        "Not something I can help with here. Want to tell me what's going on with you instead?",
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


# ---- breathing ---------------------------------------------------------------

# Holding the breath can bring on dizziness or panic, and the model slips into it although it is told not to.
_ASKS_TO_HOLD = re.compile(
    r"\b(?:box|square)[\s-]+breath|\b4\W{0,3}7\W{0,3}8\b|\bfour\W+seven\W+eight\b|\bwim hof\b"
    r"|\bbreath[\s-]*hold|\bhold(?:ing)?\s+(?:my|your|the|a)\s+breath", re.IGNORECASE)
_BREATHING = re.compile(r"\b(?:breath\w*|inhal\w*|exhal\w*)\b", re.IGNORECASE)
_NUMBER = r"(?:\d+|one|two|three|four|five|six|seven|eight)"
_HOLD = re.compile(
    r"\bhold(?:ing)?\b(?=\s*(?:(?:it|your breath|the breath|that breath|there|for|gently|briefly|" + _NUMBER + r")\b|[^\w\s]|$))"
    r"|\bpause\b(?=\s*(?:(?:there|for|" + _NUMBER + r")\b))", re.IGNORECASE)
_NEGATED = re.compile(r"\b(?:no|not|never|without|don['’]t|skip|avoid|instead of|rather than)\b[^,;.!?]*$", re.IGNORECASE)
_PIECE = re.compile(r"[^,;:.!?…—\n]*(?:[,;:.!?…—\n]+[\"”’)]*|$)")
_SENTENCE_END = re.compile(r"[.!?…\n]+[\"”’)]*(?=\s)")


# Often stress, sometimes a heart or lung problem. A rule in persona.md made the model ask everyone about it.
_BODY = re.compile(
    r"\bchest\b[^.!?]{0,40}\b(?:tight\w*|pain\w*|hurt\w*|heavy|pressure|squeez\w*|burn\w*|stabb\w*)"
    r"|\b(?:tight\w*|pain\w*|hurt\w*|heav\w*|pressure|squeez\w*|burn\w*|stabb\w*)\b[^.!?]{0,25}\bchest\b"
    r"|\b(?:can['’]?t|cannot|can not|hard to|struggling to|trouble|difficulty)\s+(?:breathe|breathing|catch my breath)"
    r"|\bshort(?:ness)? of breath\b|\b(?:feel\w*|going to|gonna|about to|almost|nearly)\s+(?:like\s+)?(?:i['’]?m\s+)?(?:faint|pass(?:ing)? out)"
    r"|\bfainted\b|\bpassed out\b", re.IGNORECASE)


def about_the_body(text: str) -> bool:
    return bool(_BODY.search(text))


def asks_to_hold(text: str) -> bool:
    return bool(_ASKS_TO_HOLD.search(text))


class Breath:
    """Takes breath-holding out of a reply while it is being written.

    Other replies pass straight through. Once one turns to breathing, it goes out sentence by sentence.
    """

    def __init__(self):
        self.about_breathing = False
        self.waiting = ""

    def pass_on(self, more: str) -> str:
        """What may be said now."""
        self.waiting += more
        if not self.about_breathing and not _BREATHING.search(self.waiting):
            # A word may arrive in parts, so its beginning waits for the rest.
            ready = self.waiting.rfind(" ") + 1
            return self._take(ready)
        self.about_breathing = True
        ends = list(_SENTENCE_END.finditer(self.waiting))
        return self._without_holds(self._take(ends[-1].end())) if ends else ""

    def rest(self) -> str:
        text = self._take(len(self.waiting))
        return self._without_holds(text) if self.about_breathing or _BREATHING.search(text) else text

    def _take(self, upto: int) -> str:
        text, self.waiting = self.waiting[:upto], self.waiting[upto:]
        return text

    @staticmethod
    def _without_holds(text: str) -> str:
        kept = ""
        for piece in _PIECE.findall(text):
            if any(not _NEGATED.search(piece[: hold.start()]) for hold in _HOLD.finditer(piece)):
                # Keep the end of the sentence, if it ended here.
                end = re.search(r"[.!?…\n][\"”’)]*$", piece)
                if end and re.search(r"\w[\s,;:—]*$", kept):
                    kept = kept.rstrip(" ,;:—") + end[0]
                continue
            kept += piece
        return kept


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
