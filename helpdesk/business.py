"""The chat for a real company. One file describes the company; the passwords come from the environment.

``HELPDESK_BUSINESS`` names that file (see ``business.example.toml``). Without it the app is the public demo.
A mistake in the file stops the start with a sentence that says what to change.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path

PASSWORD_LENGTH = 12
_LOCAL = r"(?:localhost|127\.0\.0\.1)"
_SITE = re.compile(rf"https://[a-z0-9-]+(\.[a-z0-9-]+)+(:\d+)?|http://{_LOCAL}(:\d+)?")
_EMAIL = re.compile(r"[^\s@<>(),;:\"\\\[\]]+@[a-z0-9-]+(\.[a-z0-9-]+)+", re.I)
_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")


def is_email(text: str) -> bool:
    return len(text) <= 254 and text.isascii() and bool(_EMAIL.fullmatch(text))


@dataclass(frozen=True)
class Mail:
    """Where the questions without an answer are sent, and through which mail server."""

    host: str
    sender: str
    to: str
    port: int = 587
    security: str = "starttls"  # or "tls" from the first byte (port 465), or "none" for a server on this computer
    user: str = ""
    password: str = field(default="", repr=False)


@dataclass(frozen=True)
class Business:
    name: str
    about: str  # finishes the sentence "You are the front desk chat of NAME, ..."
    articles: Path
    data: Path  # a folder that survives a restart: the questions and the answers are kept there
    sites: tuple[str, ...] = ()  # the websites that may show the chat
    address: str = ""  # where the chat itself lives, for the link to the owner's page in an email
    intro: str = "AI answers from our help pages. Please check anything important with us."
    suggestions: tuple[str, ...] = ()
    button: str = "Ask a question"
    colour: str = "#1d4e89"
    mail: Mail | None = None
    owner_password: str = field(default="", repr=False)


def _contrast_with_white(colour: str) -> float:
    def linear(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (linear(int(colour[i:i + 2], 16) / 255) for i in (1, 3, 5))
    return 1.05 / (0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05)


def _table(cls: type, data: dict, where: str, hidden: tuple[str, ...]) -> dict:
    """The keys of one table, checked against the fields of ``cls`` by name and type."""
    known = {f.name: f for f in fields(cls) if f.name not in hidden}
    for key in data:
        if key not in known:
            raise ValueError(f'"{key}"{where} is not a known setting. Known: {", ".join(known)}.')
    out = {}
    for name, f in known.items():
        value, kind = data.get(name), str(f.type)
        if value is None:
            if f.default is f.default_factory:  # both are MISSING: the field has no default
                raise ValueError(f'"{name}"{where} is missing.')
        elif kind.startswith("tuple"):
            if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
                raise ValueError(f'"{name}"{where} must be a list of texts, like ["one", "two"].')
            out[name] = tuple(" ".join(v.split()) for v in value)
        elif kind == "int":
            if type(value) is not int or not 0 < value < 65536:
                raise ValueError(f'"{name}"{where} must be a whole number, without quotes.')
            out[name] = value
        elif kind != "Mail | None":
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f'"{name}"{where} must be a text in quotes.')
            out[name] = " ".join(value.split())
    return out


def _mail(data: object, password: str) -> Mail:
    if not isinstance(data, dict):
        raise ValueError('"mail" must be a section of its own: [mail].')
    mail = Mail(**_table(Mail, data, " under [mail]", ("password",)), password=password)
    for name in ("sender", "to"):
        if not is_email(getattr(mail, name)):
            raise ValueError(f'"{name}" under [mail] must be one email address.')
    if mail.security not in ("starttls", "tls", "none"):
        raise ValueError('"security" under [mail] must be "starttls", "tls" or "none".')
    if mail.security == "none" and not re.fullmatch(_LOCAL, mail.host):
        raise ValueError('"security" under [mail] may be "none" only for a mail server on this computer.')
    if mail.user and not mail.password:
        raise ValueError('[mail] has a "user", so the password is needed too: set HELPDESK_SMTP_PASSWORD.')
    return mail


def _read(path: Path, env: Mapping[str, str]) -> Business:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    out = _table(Business, data, "", ("owner_password",))
    for name in ("articles", "data"):
        out[name] = path.parent / out[name]
    if not any(out["articles"].glob("*.md")):
        raise ValueError(f'"articles" must be a folder with .md pages. There are none in {out["articles"]}.')
    for site in out.get("sites", ()):
        if not _SITE.fullmatch(site):
            raise ValueError(f'"{site}" in "sites" must be an address like https://www.example.com, with nothing '
                             "after it.")
    if "address" in out and not _SITE.fullmatch(out["address"]):
        raise ValueError('"address" must be an address like https://chat.example.com, with nothing after it.')
    colour = out.get("colour", Business.colour)
    if not _COLOUR.fullmatch(colour) or _contrast_with_white(colour) < 4.5:
        raise ValueError('"colour" must be like "#1d4e89" and dark enough for white letters to be read on it.')
    password = env.get("HELPDESK_OWNER_PASSWORD", "")
    if len(password.strip()) < PASSWORD_LENGTH:
        raise ValueError(f"HELPDESK_OWNER_PASSWORD must be set and have at least {PASSWORD_LENGTH} characters.")
    if "mail" in data:
        out["mail"] = _mail(data["mail"], env.get("HELPDESK_SMTP_PASSWORD", ""))
    return Business(**out, owner_password=password)


def load_business(path: str | Path, env: Mapping[str, str]) -> Business:
    path = Path(path)
    try:
        return _read(path, env)
    except OSError as e:
        raise ValueError(f"{path.name}: the file could not be read ({e.strerror}).") from None
    except ValueError as e:  # a mistake in the TOML itself is a ValueError too
        raise ValueError(f"{path.name}: {e}") from None
