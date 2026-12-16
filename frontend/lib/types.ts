export type UserRole =
  | "support_agent"
  | "cs_manager"
  | "knowledge_admin"
  | "auditor"
  | "admin";

export type DocumentStatus =
  | "pending"
  | "processing"
  | "indexed"
  | "failed"
  | "archived";

export type SensitivityLevel =
  | "public"
  | "internal"
  | "confidential"
  | "restricted";

export type MessageRole = "user" | "assistant";

export type MessageStatus = "answered" | "insufficient_evidence" | "error";

export interface UserPublic {
  id: string;
  username: string;
  role: UserRole;
}

export interface Me extends UserPublic {
  permissions: string[];
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: UserPublic;
}

export interface DocumentOut {
  id: string;
  title: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  department: string;
  sensitivity: SensitivityLevel;
  allowed_roles: UserRole[];
  status: DocumentStatus;
  error_code: string | null;
  page_count: number | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
  indexed_at: string | null;
}

export interface DocumentList {
  items: DocumentOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface DocumentCreated {
  id: string;
  status: DocumentStatus;
  created_at: string;
}

export interface Citation {
  document_id: string | null;
  chunk_id: string | null;
  title: string | null;
  page: number | null;
  section: string | null;
  snippet: string | null;
  redacted: boolean;
}

export interface ChatResponse {
  conversation_id: string;
  message_id: string;
  status: MessageStatus;
  answer: string;
  citations: Citation[];
  request_id: string;
}

export interface MessageOut {
  id: string;
  role: MessageRole;
  content: string;
  status: MessageStatus;
  created_at: string;
  citations: Citation[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationList {
  items: ConversationSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface ConversationOut {
  id: string;
  title: string;
  messages: MessageOut[];
}

export interface DocumentCounts {
  total: number;
  indexed: number;
  failed: number;
  pending: number;
}

export interface ChatCounts {
  answered: number;
  insufficient_evidence: number;
  errors: number;
}

export interface LatencyStats {
  retrieval_p50_ms: number | null;
  retrieval_p95_ms: number | null;
  answer_p50_ms: number | null;
  answer_p95_ms: number | null;
}

export interface MetricsOut {
  documents: DocumentCounts;
  conversations: { total: number };
  chat: ChatCounts;
  latency: LatencyStats;
}

export interface AdminUserOut {
  id: string;
  username: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AdminUserList {
  items: AdminUserOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface AuditOut {
  id: string;
  created_at: string;
  actor_id: string | null;
  actor_role: UserRole | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  outcome: string;
  request_id: string | null;
  metadata: Record<string, unknown>;
}

export interface AuditList {
  items: AuditOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface JobOut {
  job_id: string;
  document_id: string;
  status: string;
}
