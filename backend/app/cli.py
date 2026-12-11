"""CLI: `python -m app.cli ingest data/sample_policies` embeds and stores documents."""

import argparse
import asyncio
import getpass
from pathlib import Path

from app.auth.service import AuthService
from app.core.config import get_settings
from app.core.errors import ConflictError
from app.core.security import ROLES
from app.db.session import make_engine, make_sessionmaker
from app.llm.openai_compat import OpenAICompatProvider
from app.rag.service import ALLOWED_SUFFIXES, IngestService


async def ingest(path: Path) -> None:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    llm = OpenAICompatProvider(settings)
    files = [p for p in sorted(path.rglob("*")) if p.suffix.lower() in ALLOWED_SUFFIXES]
    async with make_sessionmaker(engine)() as session:
        for f in files:
            try:
                doc = await IngestService(session, llm, settings).ingest(f.name, f.read_bytes())
                print(f"ingested {f.name} -> {doc.id}")
            except ConflictError:
                print(f"skipped {f.name} (already ingested)")
    await engine.dispose()


async def create_user(email: str, password: str, role: str) -> None:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    try:
        async with make_sessionmaker(engine)() as session:
            user = await AuthService(session, settings).create_user(email, password, role=role)
            print(f"created {role} {user.email} ({user.id})")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest")
    p.add_argument("path", type=Path)
    u = sub.add_parser("create-user", help="create a user; the password is read from a prompt")
    u.add_argument("email")
    u.add_argument("--role", choices=ROLES, default="agent")
    args = parser.parse_args()
    if args.cmd == "ingest":
        asyncio.run(ingest(args.path))
    elif args.cmd == "create-user":
        password = getpass.getpass("Password: ")
        if password != getpass.getpass("Confirm password: "):
            raise SystemExit("passwords do not match")
        asyncio.run(create_user(args.email, password, args.role))


if __name__ == "__main__":
    main()
