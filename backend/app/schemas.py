from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import (
    DocumentStatus,
    MessageRole,
    MessageStatus,
    SensitivityLevel,
    UserRole,
)


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    role: UserRole


class MeResponse(UserPublic):
    permissions: list[str]


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserPublic


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    original_filename: str
    mime_type: str
    size_bytes: int
    department: str
    sensitivity: SensitivityLevel
    allowed_roles: list[UserRole]
    status: DocumentStatus
    error_code: str | None
    page_count: int | None
    chunk_count: int
    created_at: datetime
    updated_at: datetime
    indexed_at: datetime | None


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int
    limit: int
    offset: int


class DocumentCreated(BaseModel):
    id: uuid.UUID
    status: DocumentStatus
    created_at: datetime


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    department: str | None = Field(default=None, min_length=1, max_length=100)
    sensitivity: SensitivityLevel | None = None
    allowed_roles: list[UserRole] | None = Field(default=None, min_length=1)


class ChunkOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    page_start: int | None
    page_end: int | None
    section: str | None
    snippet: str


class JobOut(BaseModel):
    job_id: uuid.UUID
    document_id: uuid.UUID
    status: str


class CitationOut(BaseModel):
    document_id: uuid.UUID | None = None
    chunk_id: uuid.UUID | None = None
    title: str | None = None
    page: int | None = None
    section: str | None = None
    snippet: str | None = None
    redacted: bool = False


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    status: MessageStatus
    answer: str
    citations: list[CitationOut]
    request_id: str


class ConversationSummary(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationList(BaseModel):
    items: list[ConversationSummary]
    total: int
    limit: int
    offset: int


class MessageOut(BaseModel):
    id: uuid.UUID
    role: MessageRole
    content: str
    status: MessageStatus
    created_at: datetime
    citations: list[CitationOut] = Field(default_factory=list)


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    messages: list[MessageOut]


class DocumentCounts(BaseModel):
    total: int
    indexed: int
    failed: int
    pending: int


class ConversationCounts(BaseModel):
    total: int


class ChatCounts(BaseModel):
    answered: int
    insufficient_evidence: int
    errors: int


class LatencyStats(BaseModel):
    retrieval_p50_ms: int | None = None
    retrieval_p95_ms: int | None = None
    answer_p50_ms: int | None = None
    answer_p95_ms: int | None = None


class MetricsOut(BaseModel):
    documents: DocumentCounts
    conversations: ConversationCounts
    chat: ChatCounts
    latency: LatencyStats


class AdminUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    role: UserRole
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None


class AdminUserList(BaseModel):
    items: list[AdminUserOut]
    total: int
    limit: int
    offset: int


class AdminUserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=12, max_length=256)
    role: UserRole


class AdminUserPatch(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=12, max_length=256)


class AuditOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    actor_id: uuid.UUID | None
    actor_role: UserRole | None
    action: str
    resource_type: str | None
    resource_id: uuid.UUID | None
    outcome: str
    request_id: str | None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AuditList(BaseModel):
    items: list[AuditOut]
    total: int
    limit: int
    offset: int


class HealthOut(BaseModel):
    status: str
    checks: dict[str, str] | None = None
