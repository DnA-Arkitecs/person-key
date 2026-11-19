"""Canonical forms for the identifiers that describe one human across channels."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

CONSUMER_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "outlook.com", "hotmail.com", "live.com", "msn.com",
    "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "gmx.com", "mail.com", "fastmail.com"})
DOT_INSENSITIVE_DOMAINS = frozenset({"gmail.com"})
DOMAIN_ALIASES = {"googlemail.com": "gmail.com"}
ROLE_LOCALS = frozenset({
    "info", "sales", "support", "admin", "hello", "contact", "team", "office", "billing", "accounts", "hr",
    "jobs", "careers", "marketing", "press", "help", "service", "enquiries", "inquiries", "mail", "postmaster",
    "abuse", "webmaster", "noreply", "no-reply", "donotreply", "reception", "legal", "finance"})
NICKNAMES = {
    "bob": "robert", "rob": "robert", "bobby": "robert", "bill": "william", "will": "william", "billy": "william",
    "liz": "elizabeth", "beth": "elizabeth", "betty": "elizabeth", "mike": "michael", "jim": "james",
    "jimmy": "james", "tom": "thomas", "tommy": "thomas", "dave": "david", "steve": "stephen", "kate": "katherine",
    "katie": "katherine", "jen": "jennifer", "jenny": "jennifer", "sue": "susan", "dan": "daniel", "ben": "benjamin",
    "sam": "samuel", "alex": "alexander", "nick": "nicholas", "tony": "anthony", "joe": "joseph", "ed": "edward"}
_TITLES = frozenset({"dr", "mr", "mrs", "ms", "miss", "prof", "sir", "jr", "sr", "ii", "iii", "iv", "phd", "md", "esq"})
_BRACKETS = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_ANGLE = re.compile(r"<([^<>]+)>")


@dataclass(frozen=True)
class Email:
    canonical: str
    local: str
    domain: str

    @property
    def is_role(self) -> bool:
        return self.local in ROLE_LOCALS

    @property
    def is_consumer(self) -> bool:
        return self.domain in CONSUMER_DOMAINS


def normalize_domain(raw: str) -> str | None:
    """Lowercase host without scheme, path, port or leading www. None when it is not a plausible domain."""
    text = raw.strip().casefold()
    text = re.sub(r"^[a-z][a-z0-9+.-]*://", "", text)
    text = text.split("/")[0].split("?")[0].split(":")[0].lstrip("@")
    text = text.removeprefix("www.").rstrip(".")
    if not text or " " in text or "." not in text:
        return None
    try:
        text = text.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    return DOMAIN_ALIASES.get(text, text) if re.fullmatch(r"[a-z0-9.-]+", text) else None


def normalize_email(raw: str) -> Email | None:
    """Canonical address: no display name, lowercase, plus-tag dropped, Gmail dots and aliases folded."""
    text = raw.strip()
    angle = _ANGLE.search(text)
    text = (angle.group(1) if angle else text).strip().casefold().removeprefix("mailto:")
    if text.count("@") != 1 or " " in text:
        return None
    local, _, host = text.partition("@")
    domain = normalize_domain(host)
    if not local or domain is None:
        return None
    local = local.split("+", 1)[0] or local
    if domain in DOT_INSENSITIVE_DOMAINS:
        local = local.replace(".", "")
    return Email(f"{local}@{domain}", local, domain)


def normalize_name(raw: str) -> str:
    """Casefolded, accent-stripped name; 'Last, First' flipped; titles, suffixes and brackets removed."""
    text = unicodedata.normalize("NFKD", raw)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = _BRACKETS.sub(" ", text)
    if "," in text:
        last, _, first = text.partition(",")
        text = f"{first} {last}"
    text = re.sub(r"['’]", "", text)
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return " ".join(t for t in text.split() if t not in _TITLES)


def name_core(raw: str) -> str | None:
    """First and last name only (initials and middle names dropped, nicknames folded). None if under 2 names."""
    tokens = [t for t in normalize_name(raw).split() if len(t) > 1]
    if len(tokens) < 2:
        return None
    return f"{NICKNAMES.get(tokens[0], tokens[0])} {tokens[-1]}"


def normalize_handle(raw: str) -> tuple[str, str] | None:
    """`channel:value` -> (channel, canonical value). Phones keep digits and a leading plus."""
    channel, sep, value = raw.partition(":")
    channel, value = channel.strip().casefold(), value.strip()
    if not sep or not channel or not value:
        return None
    if channel in {"phone", "sms", "whatsapp", "tel"}:
        digits = re.sub(r"\D", "", value)
        return ("phone", f"+{digits}" if digits else "") if len(digits) >= 7 else None
    value = re.sub(r"^https?://(www\.)?[^/]+/(in/|company/|@)?", "", value.casefold()).strip("/@ ")
    return (channel, value) if value else None
