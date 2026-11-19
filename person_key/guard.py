"""Fail-closed send guard: no send unless every required stop-list is loaded, non-empty and clear."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from .graph import Identity, IdentityGraph
from .keys import Hasher, is_key
from .normalize import normalize_email


class StopListError(Exception):
    """Raised by `require_ready` when the guard cannot vouch for a send."""


@dataclass(frozen=True)
class StopList:
    """A named set of suppressed identifiers, stored as keyed hashes."""
    name: str
    entries: frozenset[str]
    skipped: int = 0  # lines that could not be parsed

    @classmethod
    def from_lines(cls, name: str, lines: Iterable[str], hasher: Hasher) -> "StopList":
        """One entry per line: an email, `channel:handle`, `@domain`, or a 64-hex key. `#` starts a comment."""
        entries: set[str] = set()
        skipped = 0
        for line in lines:
            text = line.split("#", 1)[0].strip()
            if not text:
                continue
            key = hasher.domain_key(text) if text.startswith("@") else hasher.any_key(text)
            if key is None:
                skipped += 1
            else:
                entries.add(key)
        return cls(name, frozenset(entries), skipped)

    @classmethod
    def from_file(cls, name: str, path: str | Path, hasher: Hasher) -> "StopList | None":
        """None when the file does not exist (a missing list is different from an empty one, both refuse)."""
        target = Path(path)
        if not target.is_file():
            return None
        return cls.from_lines(name, target.read_text(encoding="utf-8").splitlines(), hasher)


@dataclass(frozen=True)
class SendDecision:
    allowed: bool
    reasons: tuple[str, ...] = ()
    person_key: str | None = None


@dataclass
class SendGuard:
    graph: IdentityGraph
    required: Sequence[str]
    lists: Mapping[str, StopList | None] = field(default_factory=dict)

    @property
    def hasher(self) -> Hasher:
        return self.graph.hasher

    def readiness(self) -> list[str]:
        """Every reason the guard cannot currently vouch for any send."""
        if not self.required:
            return ["no stop-lists are configured"]
        problems = []
        for name in self.required:
            stop = self.lists.get(name)
            if stop is None:
                problems.append(f"stop-list '{name}' is missing")
            elif not stop.entries:
                problems.append(f"stop-list '{name}' is empty")
        return problems

    def require_ready(self) -> None:
        problems = self.readiness()
        if problems:
            raise StopListError("; ".join(problems))

    def check(self, recipient: Identity | str) -> SendDecision:
        """Decide one send. Any doubt is a refusal."""
        problems = self.readiness()
        if problems:
            return SendDecision(False, tuple(f"guard not ready: {p}" for p in problems))
        identity = Identity(emails=(recipient,)) if isinstance(recipient, str) else recipient
        keys = self.graph.keys_of(identity)
        reasons: list[str] = []
        if keys.invalid:
            reasons.append("unparseable email address")
        if not identity.emails or len(keys.invalid) == len(identity.emails):
            reasons.append("no valid email address to send to")

        direct = set(keys.linking) | set(keys.solo)
        for raw in identity.emails:
            email = normalize_email(raw)
            domain_key = self.hasher.domain_key(email.domain) if email else None
            if domain_key:
                direct.add(domain_key)
        expanded = set(direct)
        for key in direct:
            expanded |= self.graph.linked(key)

        for name in self.required:
            hits = self.lists[name].entries & expanded  # type: ignore[union-attr]
            if hits:
                via = "directly" if hits & direct else "via a linked identifier"
                reasons.append(f"on stop-list '{name}' {via}")
        for key in sorted(expanded):
            mark = self.graph.opt_out_of(key)
            if mark is not None:
                via = "directly" if key in direct else "via a linked identifier"
                reasons.append(f"opted out {via} ({mark.reason})")
                break
        person = self.graph.person_key_of(identity)
        return SendDecision(not reasons, tuple(dict.fromkeys(reasons)), person)

    def check_many(self, recipients: Iterable[Identity | str]) -> list[SendDecision]:
        return [self.check(r) for r in recipients]
