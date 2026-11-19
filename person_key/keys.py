"""Keyed SHA-256 identifier hashes. Raw identifiers never leave this module."""
from __future__ import annotations

import hashlib
import hmac
import re

from .normalize import normalize_domain, normalize_email, normalize_handle, name_core

_HEX = re.compile(r"[0-9a-f]{64}")


def is_key(text: str) -> bool:
    return bool(_HEX.fullmatch(text))


class Hasher:
    """HMAC-SHA256 with a secret pepper: deterministic for you, unguessable for anyone without the pepper.

    Plain SHA-256 of an email is reversible by dictionary attack; the pepper is what makes keys privacy-safe.
    Every identifier kind is domain-separated, so an email key can never collide with a name or handle key.
    """

    def __init__(self, pepper: str | bytes) -> None:
        raw = pepper.encode("utf-8") if isinstance(pepper, str) else pepper
        if len(raw) < 8:
            raise ValueError("pepper must be at least 8 bytes")
        self._pepper = raw

    def _digest(self, kind: str, value: str) -> str:
        return hmac.new(self._pepper, f"{kind}\x1f{value}".encode("utf-8"), hashlib.sha256).hexdigest()

    def email_key(self, raw: str) -> str | None:
        email = normalize_email(raw)
        return self._digest("email", email.canonical) if email else None

    def domain_key(self, raw: str) -> str | None:
        domain = normalize_domain(raw)
        return self._digest("domain", domain) if domain else None

    def name_key(self, name: str, domain: str) -> str | None:
        """Person key for a first+last name at an organisation domain (never a webmail domain)."""
        core, host = name_core(name), normalize_domain(domain)
        return self._digest("name", f"{core}|{host}") if core and host else None

    def handle_key(self, raw: str) -> str | None:
        parsed = normalize_handle(raw)
        return self._digest("handle", f"{parsed[0]}|{parsed[1]}") if parsed else None

    def any_key(self, raw: str) -> str | None:
        """Hash an email, a `channel:handle`, or pass through an already-hashed 64-hex key."""
        raw = raw.strip()
        if is_key(raw.casefold()):
            return raw.casefold()
        return self.email_key(raw) if "@" in raw else self.handle_key(raw)
