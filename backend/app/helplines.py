"""Crisis contacts shown on screen and given to the model. Check them before a public launch."""

DIRECTORY = {
    "name": "Find A Helpline",
    "contact": "findahelpline.com",
    "href": "https://findahelpline.com",
    "note": "Free, confidential helplines by country",
}

BY_COUNTRY: dict[str, list[dict[str, str]]] = {
    "IN": [
        {"name": "Tele MANAS", "contact": "14416", "href": "tel:14416",
         "note": "Free, 24 hours, in many Indian languages"},
        {"name": "Emergency", "contact": "112", "href": "tel:112", "note": "If someone is in danger now"},
    ],
    "US": [
        {"name": "988 Suicide & Crisis Lifeline", "contact": "988", "href": "tel:988",
         "note": "Free, 24 hours, call or text"},
        {"name": "Emergency", "contact": "911", "href": "tel:911", "note": "If someone is in danger now"},
    ],
    "CA": [
        {"name": "9-8-8 Suicide Crisis Helpline", "contact": "988", "href": "tel:988",
         "note": "Free, 24 hours, call or text"},
        {"name": "Emergency", "contact": "911", "href": "tel:911", "note": "If someone is in danger now"},
    ],
    "GB": [
        {"name": "Samaritans", "contact": "116 123", "href": "tel:116123", "note": "Free, 24 hours"},
        {"name": "Emergency", "contact": "999", "href": "tel:999", "note": "If someone is in danger now"},
    ],
    "IE": [
        {"name": "Samaritans", "contact": "116 123", "href": "tel:116123", "note": "Free, 24 hours"},
        {"name": "Emergency", "contact": "112", "href": "tel:112", "note": "If someone is in danger now"},
    ],
    "AU": [
        {"name": "Lifeline", "contact": "13 11 14", "href": "tel:131114", "note": "24 hours"},
        {"name": "Emergency", "contact": "000", "href": "tel:000", "note": "If someone is in danger now"},
    ],
}


def for_country(code: str | None) -> list[dict[str, str]]:
    return [*BY_COUNTRY.get((code or "").upper(), []), DIRECTORY]


def emergency(code: str | None) -> str:
    return next((h["contact"] for h in for_country(code) if h["name"] == "Emergency"), "their local emergency number")


def spoken(code: str | None) -> str:
    return "; ".join(f"{h['name']}: {h['contact']} ({h['note']})" for h in for_country(code))
