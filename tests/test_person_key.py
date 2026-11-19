import json
import random
from datetime import datetime, timezone

import pytest

from person_key import (Hasher, Identity, IdentityGraph, SendGuard, StopList, StopListError, is_key, name_core,
                        normalize_domain, normalize_email, normalize_handle, normalize_name)
from person_key.cli import main
from person_key.demo import PRIYA_ALT, PRIYA_HOME, PRIYA_LINKEDIN, PRIYA_WORK, build_graph, run_demo

WHEN = datetime(2026, 3, 9, tzinfo=timezone.utc)
H = Hasher("unit-test-pepper")
WORK = "priya.shah@acme.example.test"


def graph():
    return IdentityGraph(H)


def guard_for(g, **lists):
    names = ("unsub", "bounce")
    stock = {"unsub": StopList.from_lines("unsub", ["old@elsewhere.example.test"], H),
             "bounce": StopList.from_lines("bounce", ["gone@elsewhere.example.test"], H)}
    stock.update(lists)
    return SendGuard(g, names, stock)


# ------------------------------------------------------------------ normalisation
@pytest.mark.parametrize("raw,expected", [
    ("Priya.Shah@ACME.example.test", "priya.shah@acme.example.test"),
    ("priya+news@acme.example.test", "priya@acme.example.test"),
    ("Priya Shah <Priya@Acme.example.test>", "priya@acme.example.test"),
    ("mailto:priya@acme.example.test", "priya@acme.example.test"),
    ("p.r.i.y.a+x@gmail.com", "priya@gmail.com"),
    ("priya@googlemail.com", "priya@gmail.com"),
    ("  priya@acme.example.test ", "priya@acme.example.test"),
])
def test_email_canonical_forms(raw, expected):
    assert normalize_email(raw).canonical == expected


@pytest.mark.parametrize("raw", ["", "plain", "a@b", "a@@b.com", "two words@x.com", "@x.com", "a@"])
def test_bad_emails_are_rejected(raw):
    assert normalize_email(raw) is None


def test_dots_only_fold_on_gmail():
    assert normalize_email("a.b@acme.example.test").canonical == "a.b@acme.example.test"


def test_role_and_consumer_flags():
    assert normalize_email("Info@acme.example.test").is_role
    assert not normalize_email("priya@acme.example.test").is_role
    assert normalize_email("x@yahoo.com").is_consumer and not normalize_email("x@acme.example.test").is_consumer


def test_names_and_domains():
    assert normalize_name("SHAH, Priya (Dr.)") == "priya shah"
    assert normalize_name("José Núñez Jr.") == "jose nunez"
    assert name_core("Bob R. Stone") == name_core("Robert Stone") == "robert stone"
    assert name_core("Priya") is None and name_core("P. S.") is None
    assert normalize_domain("https://www.Acme.example.test/path?q=1") == "acme.example.test"
    assert normalize_domain("nodots") is None and normalize_domain("googlemail.com") == "gmail.com"


def test_handles_and_phones():
    assert normalize_handle("linkedin:https://www.linkedin.com/in/Priya-Shah/") == ("linkedin", "priya-shah")
    assert normalize_handle("LinkedIn: priya-shah") == ("linkedin", "priya-shah")
    assert normalize_handle("phone:+1 (555) 010-0142") == ("phone", "+15550100142")
    assert normalize_handle("phone:12") is None and normalize_handle("nohandle") is None


# ------------------------------------------------------------------ keys
def test_keys_are_deterministic_hex_and_pepper_dependent():
    a = H.email_key("Priya+x@acme.example.test")
    assert a == H.email_key("priya@ACME.example.test") and is_key(a)
    assert a != Hasher("another-pepper").email_key("priya@acme.example.test")
    with pytest.raises(ValueError):
        Hasher("short")


def test_key_kinds_never_collide():
    assert len({H.email_key("a@acme.example.test"), H.domain_key("acme.example.test"),
                H.handle_key("linkedin:acme"), H.name_key("Ann Lee", "acme.example.test")}) == 4


def test_name_key_needs_two_names_and_a_domain():
    assert H.name_key("Priya", "acme.example.test") is None
    assert H.name_key("Priya Shah", "nope") is None
    assert H.name_key("Priya Shah", "acme.example.test") == H.name_key("Shah, Priya R.", "ACME.example.test")


def test_serialised_graph_contains_no_raw_identifiers():
    g = build_graph()
    g.opt_out(PRIYA_HOME, "stop", WHEN)
    blob = json.dumps(g.to_dict()).casefold()
    for raw in ("priya", "shah", "acme-robotics", "gmail", "linkedin", "stone", "555"):
        assert raw not in blob
    assert all(is_key(k) for c in g.to_dict()["clusters"] for k in c["keys"])


# ------------------------------------------------------------------ graph
def test_multiple_addresses_aliases_and_handles_become_one_person():
    g = graph()
    g.add(Identity(name="Priya Shah", emails=(WORK,), handles=("linkedin:priya-shah",)))
    g.add(Identity(name="Shah, Priya", emails=("p.shah@acme.example.test", "priya99@gmail.com")))
    keys = {g.person_key_of(Identity(emails=(e,))) for e in (WORK, "p.shah@acme.example.test", "priya99@gmail.com")}
    assert len(keys) == 1 and None not in keys
    assert g.person_key_of(Identity(handles=("linkedin:priya-shah",))) in keys
    assert g.stats()["people"] == 1


def test_person_key_is_independent_of_insertion_order():
    records = [Identity(name="Priya Shah", emails=(WORK,)), Identity(name="P Shah", emails=("ps@gmail.com", WORK)),
               Identity(name="Bob Stone", emails=("bob@b.example.test",)), Identity(emails=("ps@gmail.com",), handles=("phone:+15550100142",))]
    outcomes = set()
    for seed in range(12):
        shuffled = records[:]
        random.Random(seed).shuffle(shuffled)
        g = graph()
        for r in shuffled:
            g.add(r)
        outcomes.add(g.person_key_of(Identity(emails=(WORK,))))
    assert len(outcomes) == 1


def test_bridging_record_merges_two_existing_people():
    g = graph()
    g.add(Identity(emails=("a@one.example.test",)))
    g.add(Identity(emails=("b@two.example.test",)))
    assert g.person_key_of(Identity(emails=("a@one.example.test",))) != g.person_key_of(Identity(emails=("b@two.example.test",)))
    g.add(Identity(emails=("a@one.example.test", "b@two.example.test")))
    assert g.person_key_of(Identity(emails=("a@one.example.test",))) == g.person_key_of(Identity(emails=("b@two.example.test",)))


def test_shared_inbox_never_links_people():
    g = graph()
    g.add(Identity(name="Dana Okafor", emails=("dana@g.example.test", "info@g.example.test")))
    g.add(Identity(name="Lee Wong", emails=("lee@g.example.test", "info@g.example.test")))
    assert g.person_key_of(Identity(emails=("dana@g.example.test",))) != g.person_key_of(Identity(emails=("lee@g.example.test",)))


def test_webmail_names_do_not_merge_strangers():
    g = graph()
    g.add(Identity(name="Alex Kim", emails=("alexkim@gmail.com",)))
    g.add(Identity(name="Alex Kim", emails=("a.kim@yahoo.com",)))
    assert g.stats()["people"] == 2


def test_graph_round_trips_with_opt_outs():
    g = build_graph()
    g.opt_out(PRIYA_HOME, "stop", WHEN)
    again = IdentityGraph.from_dict(H.__class__("demo-pepper-not-a-secret"), json.loads(json.dumps(g.to_dict())))
    assert again.to_dict() == g.to_dict()
    assert again.opt_out_of(again.hasher.email_key(PRIYA_WORK)).reason == "stop"


# ------------------------------------------------------------------ opt-out graph
def test_one_opt_out_blocks_every_linked_identifier():
    g = build_graph()
    g.opt_out(PRIYA_HOME, "replied stop", WHEN)
    guard = SendGuard(g, ("unsub", "bounce"), {"unsub": StopList.from_lines("unsub", ["x@x.example.test"], g.hasher),
                                               "bounce": StopList.from_lines("bounce", ["y@y.example.test"], g.hasher)})
    for target in (PRIYA_WORK, PRIYA_ALT, "priya.shah+promo@acme-robotics.example.test",
                   Identity(handles=(PRIYA_LINKEDIN,), emails=("relay@r.example.test",)),
                   Identity(name="Priya Shah", emails=("brand.new@acme-robotics.example.test",))):
        decision = guard.check(target)
        assert not decision.allowed and "opted out" in decision.reasons[0]
    assert guard.check("someone.else@acme-robotics.example.test").allowed


def test_opt_out_covers_identifiers_linked_later():
    g = graph()
    g.opt_out("ps@gmail.com", "stop", WHEN)  # never seen before: still recorded
    g.add(Identity(name="Priya Shah", emails=(WORK, "ps@gmail.com")))
    assert g.opt_out_of(H.email_key(WORK)).reason == "stop"
    assert not guard_for(g).check(WORK).allowed


def test_opt_out_by_record_hits_all_of_its_keys():
    g = graph()
    g.opt_out(Identity(name="Priya Shah", emails=(WORK,), handles=("linkedin:ps",)), "stop", WHEN)
    guard = guard_for(g)
    assert not guard.check(Identity(handles=("linkedin:ps",), emails=("z@z.example.test",))).allowed
    assert not guard.check("priya.shah+deal@acme.example.test").allowed


def test_shared_inbox_opt_out_blocks_only_itself():
    g = graph()
    g.add(Identity(name="Dana Okafor", emails=("dana@g.example.test", "info@g.example.test")))
    g.opt_out("info@g.example.test", "asked to stop", WHEN)
    guard = guard_for(g)
    assert not guard.check("info@g.example.test").allowed
    assert guard.check("dana@g.example.test").allowed


def test_opt_out_needs_a_reason_and_a_parseable_target():
    g = graph()
    with pytest.raises(ValueError):
        g.opt_out(WORK, "  ", WHEN)
    with pytest.raises(ValueError):
        g.opt_out("not-an-email", "stop", WHEN)


def test_pre_hashed_keys_can_be_opted_out():
    g = graph()
    g.opt_out(H.email_key(WORK), "stop", WHEN)
    assert not guard_for(g).check(WORK).allowed


# ------------------------------------------------------------------ fail-closed guard
def test_missing_empty_or_unconfigured_stop_lists_refuse_everything():
    g = graph()
    ok = guard_for(g)
    assert ok.check("fine@clean.example.test").allowed
    assert not guard_for(g, bounce=None).check("fine@clean.example.test").allowed
    empty = guard_for(g, bounce=StopList.from_lines("bounce", ["# only a comment", ""], H))
    decision = empty.check("fine@clean.example.test")
    assert not decision.allowed and "'bounce' is empty" in decision.reasons[0]
    assert not SendGuard(g, (), {}).check("fine@clean.example.test").allowed
    assert not SendGuard(g, ("unsub",), {}).check("fine@clean.example.test").allowed
    with pytest.raises(StopListError, match="missing"):
        guard_for(g, unsub=None).require_ready()


def test_stop_list_hit_on_one_address_blocks_the_linked_address():
    g = graph()
    g.add(Identity(name="Priya Shah", emails=(WORK, "ps@gmail.com")))
    listed = StopList.from_lines("unsub", ["PS@gmail.com"], H)
    guard = guard_for(g, unsub=listed)
    direct, linked = guard.check("ps@gmail.com"), guard.check(WORK)
    assert "directly" in direct.reasons[0] and "linked identifier" in linked.reasons[0]


def test_domain_entries_and_unparseable_recipients():
    g = graph()
    guard = guard_for(g, bounce=StopList.from_lines("bounce", ["@dead.example.test"], H))
    assert not guard.check("anyone@dead.example.test").allowed
    assert not guard.check("garbage").allowed
    assert not guard.check(Identity(name="No Email")).allowed


def test_stop_list_loading_from_lines_and_files(tmp_path):
    hashed = H.email_key("hashed@x.example.test")
    lines = ["# header", "a@x.example.test  # trailing comment", "@bad.example.test", "linkedin:someone", hashed, "???", ""]
    stop = StopList.from_lines("s", lines, H)
    assert len(stop.entries) == 4 and stop.skipped == 1 and hashed in stop.entries
    path = tmp_path / "list.txt"
    assert StopList.from_file("s", path, H) is None
    path.write_text("a@x.example.test\n", encoding="utf-8")
    assert len(StopList.from_file("s", path, H).entries) == 1


def test_check_many_and_person_key_in_decision():
    g = graph()
    g.add(Identity(name="Priya Shah", emails=(WORK,)))
    decisions = guard_for(g).check_many([WORK, "stranger@clean.example.test"])
    assert [d.allowed for d in decisions] == [True, True]
    assert decisions[0].person_key == g.person_key_of(Identity(emails=(WORK,))) and decisions[1].person_key is None


# ------------------------------------------------------------------ demo and cli
def test_demo_output_tells_the_story():
    text = run_demo()
    assert text == run_demo()  # deterministic
    assert "brand-new address, same name + company" in text
    assert text.count("opted out via a linked identifier") == 5
    assert "'complaints' list missing" in text and "'bounces' list empty" in text


def test_cli(capsys):
    assert main(["--demo"]) == 0
    assert "FAIL-CLOSED STOP-LISTS" in capsys.readouterr().out
    assert main(["--normalize", "Priya.Shah+x@GMAIL.com"]) == 0
    assert "priyashah@gmail.com" in capsys.readouterr().out
    assert main(["--normalize", "Shah, Priya"]) == 0
    assert "priya shah" in capsys.readouterr().out
    assert main(["--normalize", "oops@"]) == 2
