"""Optional email delivery over SMTP or Brevo's HTTPS API."""
import asyncio
import os
import smtplib
from email.message import EmailMessage

import httpx


BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


def _brevo_sender() -> str:
    return os.getenv("BREVO_SENDER") or os.getenv("SMTP_FROM") or ""


def _brevo_configured() -> bool:
    return bool(os.getenv("BREVO_API_KEY") and _brevo_sender())


def configured() -> bool:
    return _brevo_configured() or bool(os.getenv("SMTP_HOST"))


def _send(to: str, subject: str, body: str):
    msg = EmailMessage()
    msg["From"] = os.getenv("SMTP_FROM") or os.getenv("SMTP_USER") or "no-reply@neurolearn.local"
    msg["To"], msg["Subject"] = to, subject
    if body.isascii():
        msg.set_content(body, cte="7bit")          # keep long links on one unbroken line
    else:
        msg.set_content(body)
    with smtplib.SMTP(os.getenv("SMTP_HOST"), int(os.getenv("SMTP_PORT", "587")), timeout=15) as s:
        if os.getenv("SMTP_TLS", "1") != "0":
            s.starttls()
        if os.getenv("SMTP_USER"):
            s.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASS", ""))
        s.send_message(msg)


async def send(to: str, subject: str, body: str):
    api_key = os.getenv("BREVO_API_KEY")
    if api_key and _brevo_sender():
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                BREVO_API_URL,
                headers={"api-key": api_key, "accept": "application/json"},
                json={
                    "sender": {
                        "name": os.getenv("BREVO_SENDER_NAME", "NeuroLearn"),
                        "email": _brevo_sender(),
                    },
                    "to": [{"email": to}],
                    "subject": subject,
                    "textContent": body,
                },
            )
            response.raise_for_status()
        return
    await asyncio.to_thread(_send, to, subject, body)
