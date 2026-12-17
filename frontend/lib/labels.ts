import type {
  DocumentStatus,
  MessageStatus,
  SensitivityLevel,
  UserRole,
} from "./types";

export const ROLE_LABELS: Record<UserRole, string> = {
  support_agent: "Agente de soporte",
  cs_manager: "Responsable de CS",
  knowledge_admin: "Administrador de conocimiento",
  auditor: "Auditor",
  admin: "Administrador",
};

export const ROLE_SHORT_LABELS: Record<UserRole, string> = {
  support_agent: "Soporte",
  cs_manager: "CS Manager",
  knowledge_admin: "Conocimiento",
  auditor: "Auditor",
  admin: "Admin",
};

export const DOCUMENT_STATUS_LABELS: Record<DocumentStatus, string> = {
  pending: "Pendiente",
  processing: "Procesando",
  indexed: "Indexado",
  failed: "Fallido",
  archived: "Archivado",
};

export const SENSITIVITY_LABELS: Record<SensitivityLevel, string> = {
  public: "Público",
  internal: "Interno",
  confidential: "Confidencial",
  restricted: "Restringido",
};

export const MESSAGE_STATUS_LABELS: Record<MessageStatus, string> = {
  answered: "Respondido",
  insufficient_evidence: "Sin evidencia",
  error: "Error",
};

export type BadgeTone =
  | "neutral"
  | "green"
  | "amber"
  | "red"
  | "blue"
  | "violet";

export const DOCUMENT_STATUS_TONES: Record<DocumentStatus, BadgeTone> = {
  pending: "amber",
  processing: "blue",
  indexed: "green",
  failed: "red",
  archived: "neutral",
};

export const SENSITIVITY_TONES: Record<SensitivityLevel, BadgeTone> = {
  public: "neutral",
  internal: "blue",
  confidential: "amber",
  restricted: "red",
};

export function outcomeTone(outcome: string): BadgeTone {
  const normalized = outcome.toLowerCase();
  if (normalized === "success") return "green";
  if (normalized === "denied" || normalized === "forbidden") return "amber";
  return "red";
}

export const ASSIGNABLE_ROLES: UserRole[] = [
  "support_agent",
  "cs_manager",
  "knowledge_admin",
  "auditor",
  "admin",
];

export function landingPathForRole(role: UserRole): string {
  // El auditor no tiene acceso a consultas: su página inicial es la auditoría.
  return role === "auditor" ? "/audit" : "/chat";
}

export const ACL_ROLES: UserRole[] = [
  "support_agent",
  "cs_manager",
  "knowledge_admin",
  "admin",
];
