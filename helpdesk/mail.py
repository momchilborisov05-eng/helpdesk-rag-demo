"""Sends the questions without an answer to the owner of the company, several in one email.

A question is marked as sent only after the mail server took the letter, so nothing is lost while the mail is down. The
chat never writes to the customers: the owner sees their addresses and answers them.
"""

from __future__ import annotations

import asyncio
import logging
import os
import smtplib
import ssl
import sys
import time
from collections.abc import Callable, Mapping
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

from .book import AnswerBook
from .business import Mail, load_business

log = logging.getLogger("helpdesk")
ROUND_SECONDS = 30.0  # how often the postman looks for new questions
PAUSE_SECONDS = 600.0  # the shortest time between two letters
TIMEOUT = 20.0


def letter(mail: Mail, company: str, subject: str, text: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = Address(display_name=f"{company} chat", addr_spec=mail.sender)
    message["To"] = mail.to
    message["Subject"] = subject
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=mail.sender.rpartition("@")[2])
    message["Auto-Submitted"] = "auto-generated"  # keeps out-of-office replies away
    message.set_content(text)
    return message


def questions_letter(mail: Mail, company: str, address: str, items: list[dict]) -> EmailMessage:
    lines = ["Customers asked this in the chat, and your pages have no answer to it.", ""]
    for n, item in enumerate(items, 1):
        lines.append(f"{n}. {item['question']}")
        if item["times"] > 1:
            lines.append(f"   Asked {item['times']} times.")
        if item["before"]:
            lines.append(f"   Asked after: {item['before']}")
        lines += [f"   Waits for your answer at: {c['email']}" for c in item["contacts"]]
        lines.append("")
    if address:
        lines += ["Answer the questions here, and the chat uses your answer from then on:", f"{address}/owner", ""]
    if any(item["contacts"] for item in items):
        lines += ["The chat does not write to customers. Please reply to the ones who left an address.", ""]
    lines.append("Visitors wrote the questions, so be careful with links in them.")
    many = f"{len(items)} new questions" if len(items) > 1 else "1 new question"
    message = letter(mail, company, f"{many} in the chat of {company}", "\n".join(lines) + "\n")
    if len(items) == 1 and len(items[0]["contacts"]) == 1:  # else a reply would show one customer another's question
        message["Reply-To"] = items[0]["contacts"][0]["email"]
    return message


def deliver(mail: Mail, message: EmailMessage) -> None:
    secure = ssl.create_default_context()
    if mail.security == "tls":
        server = smtplib.SMTP_SSL(mail.host, mail.port, timeout=TIMEOUT, context=secure)
    else:
        server = smtplib.SMTP(mail.host, mail.port, timeout=TIMEOUT)
    with server:
        if mail.security == "starttls":
            server.starttls(context=secure)  # raises when the server has no encryption, before the password is sent
        if mail.user:
            server.login(mail.user, mail.password)
        server.send_message(message, from_addr=mail.sender, to_addrs=[mail.to])


class Postman:
    def __init__(self, book: AnswerBook, mail: Mail, *, company: str, address: str,
                 clock: Callable[[], float] = time.monotonic):
        self._book, self._mail, self._company, self._address = book, mail, company, address
        self._clock, self._next = clock, float("-inf")
        self.state = "ok"

    async def round(self) -> None:
        """One letter with what is new, unless the last one left a moment ago."""
        if self._clock() < self._next:
            return
        try:
            items = self._book.unsent()
            if not items:
                return
            self._next = self._clock() + PAUSE_SECONDS
            message = questions_letter(self._mail, self._company, self._address, items)
            await asyncio.to_thread(deliver, self._mail, message)
            self._book.mark_sent(items)
            self.state = "ok"
        except Exception as e:  # whatever went wrong, the questions stay for the next round
            self.state = "failing"
            log.warning("mail_error type=%s", type(e).__name__)  # the message may hold an address

    async def work(self) -> None:
        while True:
            await self.round()
            await asyncio.sleep(ROUND_SECONDS)


def main(argv: list[str], env: Mapping[str, str]) -> int:
    """Sends one test email with the settings in the file, so that they can be checked before the first customer."""
    if len(argv) != 1:
        print("Usage: python -m helpdesk.mail business.toml")
        return 2
    try:
        business = load_business(Path(argv[0]), env)
    except (OSError, ValueError) as e:
        print(e)
        return 1
    if business.mail is None:
        print("The file has no [mail] section, so there is nothing to test.")
        return 1
    text = "This is a test. The questions that your chat cannot answer will arrive at this address.\n"
    try:
        deliver(business.mail, letter(business.mail, business.name, "The chat can send you email", text))
    except (OSError, smtplib.SMTPException) as e:
        print(f"The email was not sent. {type(e).__name__}: {e}")
        return 1
    print(f"A test email is on its way to {business.mail.to}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
