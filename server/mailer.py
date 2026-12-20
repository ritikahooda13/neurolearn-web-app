"""Tiny SMTP mailer (optional). Configure SMTP_HOST/PORT/USER/PASS/FROM in .env to enable password-reset emails."""
import asyncio
import os
import smtplib
from email.message import EmailMessage


def configured() -> bool:
    return bool(os.getenv("SMTP_HOST"))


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
    await asyncio.to_thread(_send, to, subject, body)
