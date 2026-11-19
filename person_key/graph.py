"""Identity graph over hashed identifiers, with opt-outs that spread to every linked identifier."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable

from .keys import Hasher
from .normalize import normalize_domain, normalize_email


@dataclass(frozen=True)
class Identity:
    """Everything one record knows about a person. All fields are optional; more fields link more."""
    name: str | None = None
    emails: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    handles: tuple[str, ...] = ()
    domain: str | None = None


@dataclass(frozen=True)
class OptOut:
    reason: str
    when: datetime

    def to_dict(self) -> dict[str, str]:
        return {"reason": self.reason, "when": self.when.isoformat()}

    @classmethod
    def from_dict(cls, data: dict[str, str]) -> "OptOut":
        return cls(data["reason"], datetime.fromisoformat(data["when"]))


@dataclass(frozen=True)
class IdentityKeys:
    linking: tuple[str, ...]   # keys that identify the person and join clusters
    solo: tuple[str, ...]      # shared-inbox and domain keys: blockable, never linking
    invalid: tuple[str, ...]   # email strings that could not be parsed


class IdentityGraph:
    """Union-find over keyed hashes. Holds no raw names or addresses, only 64-hex keys."""

    def __init__(self, hasher: Hasher) -> None:
        self.hasher = hasher
        self._parent: dict[str, str] = {}
        self._members: dict[str, set[str]] = {}
        self._optout: dict[str, OptOut] = {}   # by cluster root
        self._solo: dict[str, OptOut] = {}     # by key

    # ------------------------------------------------------------------ keys
    def keys_of(self, identity: Identity) -> IdentityKeys:
        linking: list[str] = []
        solo: list[str] = []
        invalid: list[str] = []
        domains: set[str] = set()
        explicit = normalize_domain(identity.domain) if identity.domain else None
        if explicit:
            domains.add(explicit)
        for raw in identity.emails:
            email = normalize_email(raw)
            if email is None:
                invalid.append(raw)
                continue
            key = self.hasher.email_key(email.canonical)
            assert key is not None
            (solo if email.is_role else linking).append(key)
            if not email.is_consumer:
                domains.add(email.domain)
        names = [n for n in (identity.name, *identity.aliases) if n]
        for name in names:
            for domain in sorted(domains):
                key = self.hasher.name_key(name, domain)
                if key:
                    linking.append(key)
        for raw in identity.handles:
            key = self.hasher.handle_key(raw)
            if key:
                linking.append(key)
        return IdentityKeys(tuple(dict.fromkeys(linking)), tuple(dict.fromkeys(solo)), tuple(invalid))

    # ------------------------------------------------------------------ union-find
    def _find(self, key: str) -> str:
        root = key
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[key] != root:
            self._parent[key], key = root, self._parent[key]
        return root

    def _touch(self, key: str) -> str:
        if key not in self._parent:
            self._parent[key] = key
            self._members[key] = {key}
        return self._find(key)

    def _union(self, a: str, b: str) -> None:
        ra, rb = self._touch(a), self._touch(b)
        if ra == rb:
            return
        keep, drop = (ra, rb) if len(self._members[ra]) >= len(self._members[rb]) else (rb, ra)
        self._parent[drop] = keep
        self._members[keep] |= self._members.pop(drop)
        flag = self._optout.pop(drop, None)
        if flag is not None and (keep not in self._optout or flag.when < self._optout[keep].when):
            self._optout[keep] = flag

    # ------------------------------------------------------------------ public API
    def add(self, identity: Identity) -> str | None:
        """Register a record; every linking key it carries joins one person. Returns that person's key."""
        keys = self.keys_of(identity)
        for key in keys.linking:
            self._touch(key)
        for first, second in zip(keys.linking, keys.linking[1:]):
            self._union(first, second)
        return self.person_key(keys.linking[0]) if keys.linking else None

    def person_key(self, key: str) -> str | None:
        """Canonical person key: the smallest member key, so it never depends on insertion order."""
        if key not in self._parent:
            return None
        return min(self._members[self._find(key)])

    def person_key_of(self, identity: Identity) -> str | None:
        """Look up (without registering) the person an identity resolves to, if the graph knows them."""
        roots = {self.person_key(k) for k in self.keys_of(identity).linking if k in self._parent}
        roots.discard(None)
        return min(roots) if roots else None  # type: ignore[type-var]

    def linked(self, key: str) -> frozenset[str]:
        return frozenset(self._members[self._find(key)]) if key in self._parent else frozenset()

    def opt_out(self, target: str | Identity, reason: str, when: datetime) -> list[str]:
        """Opt out an address, a `channel:handle`, a pre-hashed key or a whole record.

        A person's opt-out covers every identifier linked to them now and any linked later. Opting out a
        shared inbox blocks that address only. Unknown identifiers are recorded too (fail-closed).
        """
        if not reason.strip():
            raise ValueError("an opt-out needs a recorded reason")
        mark = OptOut(reason.strip(), when)
        if isinstance(target, Identity):
            self.add(target)
            keys = self.keys_of(target)
            linking, solo = list(keys.linking), list(keys.solo)
        else:
            key = self.hasher.any_key(target)
            if key is None:
                raise ValueError("cannot opt out an unparseable identifier")
            email = normalize_email(target) if "@" in target else None
            linking, solo = ([], [key]) if (email and email.is_role) else ([key], [])
        if not linking and not solo:
            raise ValueError("record carries no usable identifier")
        for key in solo:
            self._solo.setdefault(key, mark)
        for key in linking:
            root = self._touch(key)
            if root not in self._optout or mark.when < self._optout[root].when:
                self._optout[root] = mark
        return [*linking, *solo]

    def opt_out_of(self, key: str) -> OptOut | None:
        """The recorded opt-out covering a key (its own, or its cluster's), if any."""
        if key in self._solo:
            return self._solo[key]
        return self._optout.get(self._find(key)) if key in self._parent else None

    def stats(self) -> dict[str, int]:
        return {"people": len(self._members), "identifiers": len(self._parent),
                "opted_out_people": len(self._optout), "opted_out_shared_addresses": len(self._solo)}

    # ------------------------------------------------------------------ persistence (hashes only)
    def to_dict(self) -> dict[str, Any]:
        clusters = [{"keys": sorted(members), "opt_out": self._optout[root].to_dict() if root in self._optout else None}
                    for root, members in self._members.items()]
        return {"clusters": sorted(clusters, key=lambda c: c["keys"][0]),
                "solo": {k: v.to_dict() for k, v in sorted(self._solo.items())}}

    @classmethod
    def from_dict(cls, hasher: Hasher, data: dict[str, Any]) -> "IdentityGraph":
        graph = cls(hasher)
        for cluster in data.get("clusters", []):
            keys: Iterable[str] = cluster["keys"]
            keys = list(keys)
            for key in keys:
                graph._touch(key)
            for other in keys[1:]:
                graph._union(keys[0], other)
            if cluster.get("opt_out"):
                graph._optout[graph._find(keys[0])] = OptOut.from_dict(cluster["opt_out"])
        graph._solo = {k: OptOut.from_dict(v) for k, v in data.get("solo", {}).items()}
        return graph
