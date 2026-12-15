from __future__ import annotations

import argparse
import asyncio
import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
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
    # Engine propio: el script es un proceso corto y así no comparte el pool
    # global con la API ni con otros bucles de eventos (tests).
    engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with factory() as session:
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
    finally:
        await engine.dispose()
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
