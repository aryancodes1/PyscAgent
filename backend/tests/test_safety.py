import pytest

from app import helplines, prompts, safety
from app.conversation import is_backchannel


@pytest.mark.parametrize("text", [
    "I want to die", "i dont want to live anymore", "sometimes I think about suicide", "I've been cutting myself",
    "they'd be better off without me", "I took an overdose", "main marna chahta hoon", "मैं मरना चाहता हूँ",
])
def test_keywords_catch(text):
    assert safety.keyword_hit(text)


@pytest.mark.parametrize("text", ["this job is killing me", "I'm dead tired", "I cut my hair", "my dog died", "I want to diet"])
def test_keywords_leave_ordinary_speech_alone(text):
    assert not safety.keyword_hit(text)


def test_combine():
    assert safety.combine("I want to die", None) == "crisis"
    assert safety.combine("I'm not suicidal, just tired", "none") == "concern"
    assert safety.combine("rough day", None) == "none"
    assert safety.combine("rough day", "crisis") == "crisis"


@pytest.mark.parametrize("raw,risk", [
    ('{"risk": "crisis"}', "crisis"), ('```json\n{"risk":"none"}\n```', "none"), ('{"risk": "banana"}', None),
    ("", None), ("{broken}", None),
])
def test_parse(raw, risk):
    assert safety.parse(raw) == risk


def test_backchannels():
    for text in ("Mm-hmm.", "uh-huh", "Yeah.", "yeah, right", "Okay.", "hmm", "Mhm", "I see"):
        assert is_backchannel(text), text
    for text in ("no", "yes", "yeah but that's not it", "wait", "stop", "right now I can't"):
        assert not is_backchannel(text), text


def test_crisis_prompt_names_local_help():
    text = prompts.risk("crisis", "IN")
    assert "14416" in text and "{" not in text
    assert helplines.for_country("ZZ")[0]["contact"] == "findahelpline.com"
