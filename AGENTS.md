# AGENTS.md — person-key

## Commands
- Run tests (`41` tests): `python -m pytest -q`
- Run demo: `python -m person_key --demo`

## Invariants
- Zero raw emails, names, or handles may ever be serialized to graph JSON (hashes only).
- `SendGuard` must fail closed whenever any required stop-list is missing or empty.
