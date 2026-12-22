import asyncio
import json

import httpx
import pytest

from app import mail
from app.config import Settings


def test_sends_through_gmail(monkeypatch):
    seen = []

    class Server:
        def __init__(self, host, port, timeout, context):
            assert context.check_hostname
            seen.append((host, port))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def login(self, user, password):
            seen.append((user, password))

        def send_message(self, message):
            seen.append(message)

    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", Server)
    settings = Settings(_env_file=None, smtp_user="me@example.com", smtp_password="abcd efgh ijkl mnop")
    asyncio.run(mail.Mailer(settings).send("sam@example.com", "123456 is your Mira code", "Your code is 123456"))
    where, login, message = seen
    assert where == ("smtp.gmail.com", 465) and login == ("me@example.com", "abcdefghijklmnop")
    assert message["To"] == "sam@example.com" and message["From"] == "Mira <me@example.com>"


def test_sends_through_brevo(monkeypatch):
    calls = []

    def answer(request):
        calls.append(request)
        return httpx.Response(201 if len(calls) == 1 else 401, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(mail.httpx, "AsyncClient", lambda **_: real(transport=httpx.MockTransport(answer)))
    mailer = mail.Mailer(Settings(_env_file=None, brevo_api_key="key", mail_from="me@example.com"))
    asyncio.run(mailer.send("sam@example.com", "Hi", "Your code is 123456"))
    body = json.loads(calls[0].content)
    assert calls[0].headers["api-key"] == "key" and body["to"] == [{"email": "sam@example.com"}]
    assert body["sender"]["email"] == "me@example.com" and "123456" in body["textContent"]
    with pytest.raises(mail.MailError):
        asyncio.run(mailer.send("sam@example.com", "Hi", "again"))
