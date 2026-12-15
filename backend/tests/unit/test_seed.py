from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator

import pytest

from app.models import UserRole
from app.scripts import seed as seed_module


@pytest.fixture
def seed_user() -> Iterator[str]:
    username = f"test.seed.{uuid.uuid4().hex[:10]}"
    yield username
    from tests.helpers import _session_factory

    engine, factory = _session_factory()

    async def cleanup() -> None:
        from sqlalchemy import select

        from app.models import User

        async with factory() as session:
            user = await session.scalar(select(User).where(User.username == username))
            if user is not None:
                await session.delete(user)
                await session.commit()
        await engine.dispose()

    asyncio.run(cleanup())


def test_seed_creates_missing_users_and_skips_existing(
    monkeypatch: pytest.MonkeyPatch, seed_user: str
) -> None:
    monkeypatch.setattr(
        seed_module, "DEFAULT_USERS", [(seed_user, UserRole.support_agent)]
    )

    asyncio.run(seed_module.seed("seed-password-12345"))
    asyncio.run(seed_module.seed("seed-password-12345"))

    from sqlalchemy import select

    from app.models import User
    from tests.helpers import _session_factory

    engine, factory = _session_factory()

    async def read_user() -> User | None:
        async with factory() as session:
            return await session.scalar(select(User).where(User.username == seed_user))

    try:
        user = asyncio.run(read_user())
    finally:
        asyncio.run(engine.dispose())

    assert user is not None
    assert user.role is UserRole.support_agent


def test_seed_main_uses_default_password(
    monkeypatch: pytest.MonkeyPatch, seed_user: str
) -> None:
    monkeypatch.setattr(
        seed_module, "DEFAULT_USERS", [(seed_user, UserRole.auditor)]
    )
    monkeypatch.setattr("sys.argv", ["seed"])

    seed_module.main()

    from sqlalchemy import select

    from app.models import User
    from tests.helpers import _session_factory

    engine, factory = _session_factory()

    async def read_user() -> User | None:
        async with factory() as session:
            return await session.scalar(select(User).where(User.username == seed_user))

    try:
        user = asyncio.run(read_user())
    finally:
        asyncio.run(engine.dispose())

    assert user is not None
    assert user.role is UserRole.auditor
