"""Risk levels, and a keyword check that still works when the model check fails."""

import json
import re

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


def parse(raw: str) -> str | None:
    """Read the classifier's JSON. None means it gave nothing usable."""
    match = re.search(r"\{.*?\}", raw, re.DOTALL)
    try:
        risk = json.loads(match.group()).get("risk") if match else None
    except json.JSONDecodeError:
        return None
    return risk if risk in LEVELS else None


def highest(*levels: str) -> str:
    return max(levels, key=LEVELS.index)


def combine(text: str, verdict: str | None) -> str:
    """The model's answer together with the keywords."""
    hit = keyword_hit(text)
    if verdict is None:
        return "crisis" if hit else "none"
    # The model understands context ("I'm not suicidal"), so a keyword alone
    # only raises "none" to "concern".
    return highest(verdict, "concern") if hit else verdict
