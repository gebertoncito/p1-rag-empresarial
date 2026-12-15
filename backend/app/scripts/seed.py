from __future__ import annotations

import argparse
import asyncio
import os

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import hash_password, normalize_username
from app.models import User, UserRole

DEFAULT_USERS = [
    ("admin", UserRole.admin),
    ("ana.support", UserRole.support_agent),
    ("carla.manager", UserRole.cs_manager),
    ("karla.knowledge", UserRole.knowledge_admin),
    ("arturo.auditor", UserRole.auditor),
]


async def seed(password: str) -> None:
    async with SessionLocal() as session:
        created = 0
        for username, role in DEFAULT_USERS:
            normalized = normalize_username(username)
            existing = await session.scalar(
                select(User).where(User.username == normalized)
            )
            if existing is not None:
                continue
            session.add(
                User(
                    username=normalized,
                    password_hash=hash_password(password),
                    role=role,
                    is_active=True,
                )
            )
            created += 1
        await session.commit()
    print(f"Seed completado: {created} usuarios creados.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Crea usuarios de desarrollo.")
    parser.add_argument(
        "--password",
        default=os.getenv("SEED_PASSWORD", "dev-password-12345"),
        help="Contraseña común para los usuarios de desarrollo.",
    )
    args = parser.parse_args()
    asyncio.run(seed(args.password))


if __name__ == "__main__":
    main()
