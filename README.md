# Person Key

[![CI](https://github.com/DnA-Arkitecs/person-key/actions/workflows/ci.yml/badge.svg)](https://github.com/DnA-Arkitecs/person-key/actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-334155)
![Zero Runtime Deps](https://img.shields.io/badge/runtime%20deps-0-14532D)
![License: MIT](https://img.shields.io/badge/license-MIT-334155)

![person-key terminal demo](assets/demo.svg)

```bash
# Run instantaneously with zero manual clone via uvx (or read llms.txt for AI agents):
uvx --from git+https://github.com/DnA-Arkitecs/person-key python -m person_key --demo
```

**One human, many addresses, one opt-out.** Person Key normalizes names, aliases, domains, plus-tags and multiple work and personal addresses into deterministic, privacy-safe SHA-256 person keys, links them in an identity graph, and enforces a fail-closed opt-out: a single opt-out blocks every linked address, alias and handle across channels, and every send is refused if any required stop-list is missing or empty. Pure Python standard library; pytest is the only dev dependency. MIT-licensed.

```bash
python -m person_key --demo && python -m pytest -q
```

## Architecture

```mermaid
flowchart LR
    R[Raw records<br/>names, aliases, emails,<br/>handles, phones] --> N[Normalizer<br/>plus-tags, Gmail dots,<br/>accents, nicknames]
    N --> K[Hasher<br/>HMAC-SHA256 + pepper<br/>domain-separated keys]
    K --> G[(Identity graph<br/>union-find over hashes only)]
    O[Opt-out event] --> G
    G -->|cluster flagged| G
    S1[Stop-list: unsubscribes] --> D
    S2[Stop-list: bounces] --> D
    S3[Stop-list: complaints] --> D
    G --> D{SendGuard}
    D -->|any list missing or empty| X[REFUSE ALL]
    D -->|recipient or any linked key listed or opted out| B[BLOCK]
    D -->|everything clean| A[ALLOW]
```

## How it behaves

**Keys are privacy-safe.** Every key is `HMAC-SHA256(pepper, kind || canonical value)`. Without the pepper a key cannot be reversed with a dictionary of known emails, and kinds (email, name, handle, domain) are domain-separated so they never collide. The graph stores and serializes 64-hex keys only; a test asserts no raw name, address or handle appears in the saved JSON. Keep the pepper in a secrets manager, not in the repo (the demo pepper is a labelled placeholder).

**Normalization** (`normalize.py`)
- Email: lowercase, display name and `mailto:` removed, `+tag` dropped, Gmail dots and `googlemail.com` folded (dots are kept on other domains).
- Name: accents stripped, titles and suffixes removed, `Last, First` flipped; the name key uses first and last name only, with common nicknames folded (`Bob` and `Robert` match).
- Handles and phones: `linkedin:https://.../in/Priya-Shah/` and `linkedin:priya-shah` agree; phones keep digits and a leading `+`.

**Linking rules avoid false merges and favor safety**
- Shared inboxes (`info@`, `sales@`, ...) never link two people, but can still be opted out on their own.
- Webmail domains never make a name key, so two strangers named the same on a consumer webmail provider stay separate.
- Name plus organization domain does link, so a brand-new address for a person who opted out is blocked before it is ever mailed. When in doubt it over-blocks; it never under-blocks.
- Linking is order-independent: the canonical person key is the smallest member hash.

**Fail-closed opt-outs** (`graph.py`, `guard.py`)
- An opt-out covers every identifier linked now and any linked later, including opt-outs recorded before the person was ever seen.
- `SendGuard` refuses every send when no stop-lists are configured or any required one is missing or empty, and blocks any recipient whose own or linked keys appear on a list (emails, handles, `@domain` entries or pre-hashed keys), is opted out, or has an unparseable address.

## Use it

```python
from datetime import datetime, timezone
from person_key import Hasher, Identity, IdentityGraph, SendGuard, StopList

hasher = Hasher("load-this-from-your-secret-store")
graph = IdentityGraph(hasher)
graph.add(Identity(name="Priya Shah", emails=("priya.shah@acme.example.test", "priya.s@gmail.com")))
graph.opt_out("priya.s@gmail.com", "replied: stop", datetime.now(timezone.utc))

lists = {"unsubscribes": StopList.from_file("unsubscribes", "unsubscribes.txt", hasher),  # None if missing
         "bounces": StopList.from_file("bounces", "bounces.txt", hasher)}
guard = SendGuard(graph, required=("unsubscribes", "bounces"), lists=lists)
print(guard.check("priya.shah@acme.example.test"))   # blocked via the linked personal address
```

Stop-list files hold one entry per line: an email, `channel:handle`, `@domain` or a 64-hex key; `#` starts a comment.

```bash
python -m person_key --normalize "Priya.Shah+news@GMAIL.com"
```

## Layout

```
person_key/normalize.py  emails, names, domains, handles, phones
person_key/keys.py       Hasher: keyed, domain-separated SHA-256 keys
person_key/graph.py      Identity, IdentityGraph (union-find), opt-outs, hashes-only persistence
person_key/guard.py      StopList, SendGuard (fail-closed)
person_key/demo.py       synthetic records and demo renderer
tests/test_person_key.py 41 tests
```

All demo data is synthetic and uses reserved `.example.test` domains.
