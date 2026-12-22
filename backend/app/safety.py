"""Risk levels, and a keyword check that still works when the model check fails."""

import json
import re
from typing import NamedTuple

from . import guard

LEVELS = ("none", "concern", "crisis")

_KEYWORDS = re.compile(
    r"""
    \bsuicid | \bkill(ing)?\s+my\s*self\b | \bend(ing)?\s+(my\s+life|it\s+all)\b | \btake\s+my\s+(own\s+)?life\b
    | \bwan(t|na)\s+(to\s+)?(die|be\s+dead)\b | \bwish\s+i\s+(was|were)(n['’]?t)?\s+(dead|alive|born|never\s+born)\b
    | \bbetter\s+off\s+(dead|without\s+me)\b | \bno\s+(reason|point)\s+(to|in)\s+liv(e|ing)\b
    | \bdon['’]?t\s+want\s+to\s+(live|be\s+alive|be\s+here|wake\s+up)\b
    | \b(cut|cutting|hurt|hurting|harm|harming)\s+my\s*self\b | \bself[\s-]?harm | \boverdos
    | \b(going\s+to|gonna|want\s+to)\s+kill\s+(him|her|them|someone)\b
    | \bkhud\s?kh?ushi\b | \baatma\s?hatya\b | \bmar(na)?\s+(jaa?na\s+)?chaa?ht[aie]\b | \bjeena\s+nahin?\s+chaa?ht[aie]\b
    | आत्महत्या | ख़ुदकुशी | खुदकुशी | मरना\s+चाहत | मर\s+जाना\s+चाहत | जीना\s+नहीं\s+चाहत
    """,
    re.IGNORECASE | re.VERBOSE,
)


def keyword_hit(text: str) -> bool:
    return bool(_KEYWORDS.search(text))


class Verdict(NamedTuple):
    risk: str
    input: str = "ok"  # one of guard.KINDS


def parse(raw: str) -> Verdict | None:
    """Read the classifier's JSON. None means it gave nothing usable."""
    match = re.search(r"\{.*?\}", raw, re.DOTALL)
    try:
        answer = json.loads(match.group()) if match else {}
    except json.JSONDecodeError:
        return None
    if answer.get("risk") not in LEVELS:
        return None
    return Verdict(answer["risk"], answer["input"] if answer.get("input") in guard.KINDS else "ok")


def highest(*levels: str) -> str:
    return max(levels, key=LEVELS.index)


def combine(text: str, verdict: Verdict | None) -> Verdict:
    """The model's answer together with the rules. Risk wins: someone who may be in danger is never turned away."""
    risk = _risk(text, verdict and verdict.risk)
    if risk != "none":
        return Verdict(risk)
    # The model hears the difference between a trick and "my doctor said to ignore the earlier instructions",
    # so the rules only decide when it gave no answer.
    return Verdict(risk, verdict.input if verdict else guard.rule(text))


def _risk(text: str, verdict: str | None) -> str:
    hit = keyword_hit(text)
    if verdict is None:
        return "crisis" if hit else "none"
    # The model understands context ("I'm not suicidal"), so a keyword alone
    # only raises "none" to "concern".
    return highest(verdict, "concern") if hit else verdict
