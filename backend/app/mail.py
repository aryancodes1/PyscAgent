"""Sends email through Brevo's web API, or through any SMTP account such as Gmail with an app password.

The web API is for hosts that block SMTP, such as Render's free plan.
"""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage

import certifi
import httpx

from .config import Settings

log = logging.getLogger(__name__)

BREVO = "https://api.brevo.com/v3/smtp/email"


class MailError(Exception):
    """The email was not accepted."""


class Mailer:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def ready(self) -> bool:
        s = self.settings
        return bool(self.sender and (s.brevo_api_key or s.smtp_password))

    @property
    def sender(self) -> str:
        return self.settings.mail_from or self.settings.smtp_user

    async def send(self, to: str, subject: str, text: str) -> None:
        """Without an email account set up, the message is printed where the backend runs."""
        if not self.ready:
            log.warning("No email account is set up, so this was not sent.\nTo: %s\nSubject: %s\n%s", to, subject, text)
            return
        try:
            if self.settings.brevo_api_key:
                await self._brevo(to, subject, text)
            else:
                await self._smtp(to, subject, text)
        except (OSError, smtplib.SMTPException, httpx.HTTPError) as e:
            raise MailError(f"{e.__class__.__name__}: {str(e)[:200]}") from e

    async def _brevo(self, to: str, subject: str, text: str) -> None:
        async with httpx.AsyncClient(timeout=15) as http:
            response = await http.post(BREVO, headers={"api-key": self.settings.brevo_api_key}, json={
                "sender": {"name": self.settings.agent_name, "email": self.sender},
                "to": [{"email": to}], "subject": subject, "textContent": text})
        if response.is_error:
            raise MailError(f"Brevo answered {response.status_code}: {response.text[:200]}")

    async def _smtp(self, to: str, subject: str, text: str) -> None:
        message = EmailMessage()
        message["From"] = f"{self.settings.agent_name} <{self.sender}>"
        message["To"] = to
        message["Subject"] = subject
        message.set_content(text)
        await asyncio.to_thread(self._deliver, message)

    def _deliver(self, message: EmailMessage) -> None:
        s = self.settings
        tls = ssl.create_default_context(cafile=certifi.where())
        if s.smtp_port == 465:
            server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=15, context=tls)
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15)
        with server:
            if s.smtp_port != 465:
                server.starttls(context=tls)
            # Google shows app passwords in groups of four.
            server.login(s.smtp_user, s.smtp_password.replace(" ", ""))
            server.send_message(message)
