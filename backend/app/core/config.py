from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración del backend, validada al arranque."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "p1-rag-empresarial"
    environment: str = "development"
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://rag:rag_dev_password@localhost:5433/rag"
    jwt_secret: str = "dev-only-secret-change-me-32-bytes-minimum"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    # Ventana de gracia para peticiones simultáneas con el mismo token recién
    # rotado (varias pestañas, StrictMode). Fuera de ella, reutilizar un token
    # rotado revoca toda la familia.
    refresh_reuse_grace_seconds: float = 10.0
    refresh_cookie_name: str = "refresh_token"
    refresh_cookie_secure: bool = False
    ip_hash_salt: str = "dev-only-ip-salt-change-me"

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    enable_docs: bool = True

    documents_dir: Path = Path("./data/documents")
    max_upload_bytes: int = 20 * 1024 * 1024
    max_pdf_pages: int = 200
    max_question_chars: int = 2000
    max_answer_words: int = 500
    max_citations: int = 5
    default_top_k: int = 5
    max_top_k: int = 10

    embedding_backend: str = "sentence_transformers"
    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_dimension: int = 384
    embedding_batch_size: int = 32

    llm_backend: str = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    llm_timeout_seconds: float = 60.0

    # Calibrado con `python -m app.scripts.calibrate_evidence` sobre
    # `eval/evidence_gate.json` (e5-small): 0.82/0.005 da 28/29 aciertos.
    evidence_min_vector_similarity: float = 0.82
    evidence_min_fts_rank: float = 0.005

    login_rate_limit_ip: int = 5
    login_rate_limit_user: int = 20
    chat_rate_limit_user: int = 30

    audit_retention_days: int = 180
    job_retention_days: int = 30

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    def validate_runtime(self) -> None:
        if self.is_production:
            if len(self.jwt_secret) < 32 or self.jwt_secret.startswith("dev-"):
                raise RuntimeError("JWT_SECRET must be a strong secret in production")
            if self.ip_hash_salt.startswith("dev-"):
                raise RuntimeError("IP_HASH_SALT must be a strong secret in production")
            if self.refresh_cookie_secure is not True:
                raise RuntimeError("REFRESH_COOKIE_SECURE must be true in production")
            if "*" in self.cors_origins:
                raise RuntimeError("CORS_ORIGINS cannot contain '*' in production")
            if self.enable_docs:
                raise RuntimeError("ENABLE_DOCS must be false in production")
        if self.embedding_dimension <= 0:
            raise RuntimeError("EMBEDDING_DIMENSION must be positive")
        if self.default_top_k < 1 or self.default_top_k > self.max_top_k:
            raise RuntimeError("DEFAULT_TOP_K must be between 1 and MAX_TOP_K")


@lru_cache
def get_settings() -> Settings:
    return Settings()
