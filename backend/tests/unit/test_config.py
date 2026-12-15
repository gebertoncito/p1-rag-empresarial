from __future__ import annotations

import pytest

from app.core.config import Settings

PRODUCTION = {
    "environment": "production",
    "jwt_secret": "x" * 40,
    "ip_hash_salt": "y" * 20,
    "refresh_cookie_secure": True,
    "cors_origins": ["https://app.example.com"],
    "enable_docs": False,
}


def test_production_settings_validate() -> None:
    Settings(**PRODUCTION).validate_runtime()


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"jwt_secret": "dev-only-secret"}, "JWT_SECRET"),
        ({"ip_hash_salt": "dev-salt"}, "IP_HASH_SALT"),
        ({"refresh_cookie_secure": False}, "REFRESH_COOKIE_SECURE"),
        ({"cors_origins": ["*"]}, "CORS_ORIGINS"),
        ({"enable_docs": True}, "ENABLE_DOCS"),
    ],
)
def test_production_settings_reject_unsafe_values(
    override: dict[str, object], message: str
) -> None:
    settings = Settings(**{**PRODUCTION, **override})

    with pytest.raises(RuntimeError, match=message):
        settings.validate_runtime()


def test_non_production_validates_basic_limits() -> None:
    Settings().validate_runtime()

    with pytest.raises(RuntimeError, match="EMBEDDING_DIMENSION"):
        Settings(embedding_dimension=0).validate_runtime()

    with pytest.raises(RuntimeError, match="DEFAULT_TOP_K"):
        Settings(default_top_k=0).validate_runtime()
