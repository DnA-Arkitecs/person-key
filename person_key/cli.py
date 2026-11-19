"""Command line: `python -m person_key --demo | --normalize TEXT`."""
from __future__ import annotations

import argparse

from . import __version__
from .demo import run_demo
from .normalize import name_core, normalize_email, normalize_handle, normalize_name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="person_key", description=__doc__)
    parser.add_argument("--version", action="version", version=f"person-key {__version__}")
    parser.add_argument("--demo", action="store_true", help="run the synthetic identity and opt-out demo")
    parser.add_argument("--normalize", metavar="TEXT", help="show the canonical form of an email, handle or name")
    args = parser.parse_args(argv)
    if args.demo:
        print(run_demo())
        return 0
    if args.normalize is not None:
        text = args.normalize
        email = normalize_email(text) if "@" in text else None
        if email:
            print(f"email   : {email.canonical}" + ("  (shared inbox)" if email.is_role else ""))
        elif handle := normalize_handle(text) if ":" in text and "@" not in text else None:
            print(f"handle  : {handle[0]}:{handle[1]}")
        elif "@" in text:
            print("unparseable email address")
            return 2
        else:
            print(f"name    : {normalize_name(text)}")
            print(f"core    : {name_core(text) or '(needs a first and last name)'}")
        return 0
    parser.print_help()
    return 0
