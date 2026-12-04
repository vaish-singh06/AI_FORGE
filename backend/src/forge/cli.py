"""Admin command line: ``python -m forge.cli <command>``.

create-user EMAIL "Display Name" [--admin]   prompts for the password (never an argument)
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys

from forge.auth.passwords import WeakPasswordError, hash_password
from forge.core.config import get_settings
from forge.db.session import create_engine, create_session_factory
from forge.models import User


async def _create_user(email: str, name: str, admin: bool, password: str) -> None:
    engine = create_engine(get_settings())
    try:
        async with create_session_factory(engine)() as db, db.begin():
            db.add(
                User(
                    email=email.strip(),
                    display_name=name.strip(),
                    password_hash=hash_password(password),
                    is_admin=admin,
                )
            )
    finally:
        await engine.dispose()


def _read_password() -> str:
    if not sys.stdin.isatty():  # allows: printf '%s' "$PW" | python -m forge.cli create-user ...
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password (min 12 characters): ")
    if first != getpass.getpass("Repeat password: "):
        sys.exit("Passwords do not match.")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="forge.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user", help="create a user (prompts for the password)")
    create.add_argument("email")
    create.add_argument("display_name")
    create.add_argument("--admin", action="store_true")
    sub.add_parser("export-schemas", help="write contract JSON Schemas to docs/schemas/")
    args = parser.parse_args(argv)

    if args.command == "export-schemas":
        from forge.contracts.schemas import export_schemas

        for path in export_schemas():
            print(path.name)

    if args.command == "create-user":
        try:
            asyncio.run(_create_user(args.email, args.display_name, args.admin, _read_password()))
        except WeakPasswordError as exc:
            sys.exit(str(exc))
        print(f"Created user {args.email}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
