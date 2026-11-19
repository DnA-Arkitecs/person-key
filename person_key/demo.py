"""Synthetic `--demo`: messy contact records in, one fail-closed opt-out graph out. All data is invented."""
from __future__ import annotations

from datetime import datetime, timezone

from .graph import Identity, IdentityGraph
from .guard import SendDecision, SendGuard, StopList
from .keys import Hasher
from .normalize import normalize_email, normalize_name

DEMO_PEPPER = "demo-pepper-not-a-secret"
WHEN = datetime(2026, 3, 9, 12, 0, tzinfo=timezone.utc)

PRIYA_WORK = "priya.shah@acme-robotics.example.test"
PRIYA_ALT = "p.shah@acme-robotics.example.test"
PRIYA_HOME = "priya.s.h.a.h@gmail.com"
PRIYA_LINKEDIN = "linkedin:https://www.linkedin.com/in/priya-shah/"

RECORDS = (
    Identity(name="Priya Shah", emails=(PRIYA_WORK, "Priya.Shah+newsletter@acme-robotics.example.test"),
             handles=(PRIYA_LINKEDIN,)),
    Identity(name="Shah, Priya (Dr.)", emails=(PRIYA_ALT, PRIYA_HOME), aliases=("P. Shah-Rao",)),
    Identity(name="Bob Stone", emails=("bob@initech-labs.example.test",)),
    Identity(name="Robert Stone", emails=("rstone@initech-labs.example.test",), handles=("phone:+1 (555) 010-0142",)),
    Identity(name="Dana Okafor", emails=("dana@globex-freight.example.test", "info@globex-freight.example.test")),
    Identity(name="Lee Wong", emails=("lee@globex-freight.example.test", "info@globex-freight.example.test")),
    Identity(name="Alex Kim", emails=("alexkim@gmail.com",)),
    Identity(name="Alex Kim", emails=("a.kim@yahoo.com",)),
)

NORMALISATION_SAMPLES = (
    "Priya.Shah+newsletter@ACME-Robotics.example.test", "Priya Shah <PRIYA@Acme-Robotics.example.test>",
    "priya.s.h.a.h@googlemail.com", "mailto:Lee@Globex-Freight.example.test", "not-an-email", "info@globex-freight.example.test")


def _short(key: str | None) -> str:
    return (key or "none")[:12]


def _verdict(d: SendDecision) -> str:
    return "ALLOWED" if d.allowed else "BLOCKED  " + "; ".join(d.reasons)


def build_graph() -> IdentityGraph:
    graph = IdentityGraph(Hasher(DEMO_PEPPER))
    for record in RECORDS:
        graph.add(record)
    return graph


def run_demo() -> str:
    graph = build_graph()
    out = ["PERSON KEY - synthetic demo (HMAC-SHA256 keys; raw identifiers are never stored)", "",
           "1) NORMALISATION"]
    for raw in NORMALISATION_SAMPLES:
        email = normalize_email(raw)
        shown = "(rejected)" if email is None else email.canonical + ("  [shared inbox: never links people]" if email.is_role else "")
        out.append(f"   {raw:<52} -> {shown}")
    for raw in ("Shah, Priya (Dr.)", "Robert  O'Brien Jr.", "Bob Stone"):
        out.append(f"   {raw:<52} -> {normalize_name(raw)}")

    out += ["", f"2) GRAPH  ({len(RECORDS)} records in)"]
    stats = graph.stats()
    out.append(f"   {stats['people']} people, {stats['identifiers']} hashed identifiers (shared inboxes and "
               "webmail-only names never merge people)")
    for label, identity in (("Priya Shah", RECORDS[0]), ("Bob / Robert Stone", RECORDS[3]), ("Dana Okafor", RECORDS[4]),
                            ("Lee Wong", RECORDS[5]), ("Alex Kim (gmail)", RECORDS[6]), ("Alex Kim (yahoo)", RECORDS[7])):
        key = graph.person_key_of(identity)
        out.append(f"   {label:<20} person {_short(key)}...  linked identifiers: {len(graph.linked(key)) if key else 0}")

    graph.opt_out(PRIYA_HOME, "replied: stop emailing me", WHEN)
    unlists = StopList.from_lines("unsubscribes", ["# synthetic list", "old-contact@elsewhere.example.test"], graph.hasher)
    bounces = StopList.from_lines("bounces", ["gone@acme-robotics.example.test", "@dead-domain.example.test"], graph.hasher)
    complaints = StopList.from_lines("complaints", ["angry@globex-freight.example.test"], graph.hasher)
    required = ("unsubscribes", "bounces", "complaints")
    guard = SendGuard(graph, required, {"unsubscribes": unlists, "bounces": bounces, "complaints": complaints})

    out += ["", "3) ONE OPT-OUT BLOCKS EVERY LINKED IDENTIFIER   (Priya replied from her personal address)"]
    probes = [("work address", PRIYA_WORK), ("second work address", PRIYA_ALT),
              ("plus-tagged work address", "priya.shah+promo@acme-robotics.example.test"),
              ("LinkedIn handle", Identity(handles=(PRIYA_LINKEDIN,), emails=("dm@linkedin-relay.example.test",))),
              ("brand-new address, same name + company", Identity(name="Priya Shah", emails=("priya.shah2@acme-robotics.example.test",))),
              ("different person, same company", "someone.else@acme-robotics.example.test"),
              ("colleague at another firm", "dana@globex-freight.example.test")]
    for label, probe in probes:
        out.append(f"   {label:<42} {_verdict(guard.check(probe))}")
    graph.opt_out("info@globex-freight.example.test", "asked to stop", WHEN)
    out.append("   shared inbox opt-out blocks that inbox only:")
    for label, probe in (("info@ (shared)", "info@globex-freight.example.test"), ("dana@ (person)", "dana@globex-freight.example.test"),
                         ("lee@ (person)", "lee@globex-freight.example.test")):
        out.append(f"      {label:<40} {_verdict(guard.check(probe))}")

    out += ["", "4) FAIL-CLOSED STOP-LISTS   (recipient is clean: carol@clean.example.test)"]
    clean = "carol@clean.example.test"
    out.append(f"   all three lists loaded                     {_verdict(guard.check(clean))}")
    missing = SendGuard(graph, required, {"unsubscribes": unlists, "bounces": bounces, "complaints": None})
    out.append(f"   'complaints' list missing                  {_verdict(missing.check(clean))}")
    empty = StopList.from_lines("bounces", [], graph.hasher)
    emptied = SendGuard(graph, required, {"unsubscribes": unlists, "bounces": empty, "complaints": complaints})
    out.append(f"   'bounces' list empty                       {_verdict(emptied.check(clean))}")
    out.append(f"   no lists configured                        {_verdict(SendGuard(graph, (), {}).check(clean))}")
    blocked_domain = guard.check("anyone@dead-domain.example.test")
    out.append(f"   domain on the bounce list                  {_verdict(blocked_domain)}")
    return "\n".join(out)
