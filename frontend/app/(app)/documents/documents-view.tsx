"use client";

import { useEffect, useMemo, useState } from "react";

import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  LoadingBlock,
  Pagination,
  Select,
  Spinner,
} from "@/components/ui";
import { apiFetch, ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatBytes, formatDate } from "@/lib/format";
import {
  ACL_ROLES,
  DOCUMENT_STATUS_LABELS,
  DOCUMENT_STATUS_TONES,
  ROLE_LABELS,
  SENSITIVITY_LABELS,
  SENSITIVITY_TONES,
} from "@/lib/labels";
import type {
  DocumentCreated,
  DocumentList,
  DocumentOut,
  DocumentStatus,
  SensitivityLevel,
  UserRole,
} from "@/lib/types";
import { useApiQuery } from "@/lib/use-api";

const STATUS_FILTERS: Array<DocumentStatus | ""> = [
  "",
  "pending",
  "processing",
  "indexed",
  "failed",
  "archived",
];

const SENSITIVITIES: SensitivityLevel[] = [
  "public",
  "internal",
  "confidential",
  "restricted",
];

const DEFAULT_ROLES: UserRole[] = [
  "support_agent",
  "cs_manager",
  "knowledge_admin",
  "admin",
];

const LIMIT = 20;
const POLL_INTERVAL_MS = 4000;

export default function DocumentsView() {
  const { user } = useAuth();
  const [offset, setOffset] = useState(0);
  const [statusFilter, setStatusFilter] = useState<DocumentStatus | "">("");
  const [departmentFilter, setDepartmentFilter] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [showUpload, setShowUpload] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [department, setDepartment] = useState("");
  const [sensitivity, setSensitivity] = useState<SensitivityLevel>("internal");
  const [roles, setRoles] = useState<UserRole[]>(DEFAULT_ROLES);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const query = new URLSearchParams({
    limit: String(LIMIT),
    offset: String(offset),
  });
  if (statusFilter) query.set("status", statusFilter);
  if (departmentFilter.trim()) query.set("department", departmentFilter.trim());

  const { data, error, loading, reload } = useApiQuery<DocumentList>(
    `/documents?${query.toString()}`,
  );

  const documents = useMemo(() => data?.items ?? [], [data]);
  const total = data?.total ?? 0;
  const selected = documents.find((item) => item.id === selectedId) ?? null;

  const hasInFlight = documents.some(
    (item) => item.status === "pending" || item.status === "processing",
  );

  useEffect(() => {
    if (!hasInFlight) return;
    const timer = window.setInterval(() => reload(), POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [hasInFlight, reload]);

  const canManage = user?.role === "knowledge_admin" || user?.role === "admin";

  const summary = useMemo(() => {
    const indexed = documents.filter((item) => item.status === "indexed").length;
    const failed = documents.filter((item) => item.status === "failed").length;
    return { indexed, failed };
  }, [documents]);

  function resetUploadForm() {
    setFile(null);
    setTitle("");
    setDepartment("");
    setSensitivity("internal");
    setRoles(DEFAULT_ROLES);
    setUploadError(null);
  }

  async function submitUpload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setUploadError("Selecciona un archivo PDF, DOCX, TXT o Markdown.");
      return;
    }
    if (!title.trim() || !department.trim()) {
      setUploadError("El título y el departamento son obligatorios.");
      return;
    }
    if (roles.length === 0) {
      setUploadError("Selecciona al menos un rol con acceso.");
      return;
    }

    const body = new FormData();
    body.append("file", file);
    body.append("title", title.trim());
    body.append("department", department.trim());
    body.append("sensitivity", sensitivity);
    body.append("allowed_roles", JSON.stringify(roles));

    setUploading(true);
    setUploadError(null);
    try {
      await apiFetch<DocumentCreated>("/documents", {
        method: "POST",
        body,
      });
      setShowUpload(false);
      resetUploadForm();
      setOffset(0);
      reload();
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === "DUPLICATE_DOCUMENT") {
        setUploadError(
          "Ya existe un documento con el mismo contenido. Revisa el listado.",
        );
      } else {
        setUploadError(errorMessage(caught));
      }
    } finally {
      setUploading(false);
    }
  }

  async function reindex(document: DocumentOut) {
    setBusyId(document.id);
    setActionError(null);
    try {
      await apiFetch(`/documents/${document.id}/reindex`, { method: "POST" });
      reload();
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setBusyId(null);
    }
  }

  async function archive(document: DocumentOut) {
    if (
      !window.confirm(
        `¿Archivar “${document.title}”? Dejará de aparecer en las respuestas.`,
      )
    ) {
      return;
    }
    setBusyId(document.id);
    setActionError(null);
    try {
      await apiFetch<void>(`/documents/${document.id}`, { method: "DELETE" });
      if (selectedId === document.id) setSelectedId(null);
      reload();
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setBusyId(null);
    }
  }

  function toggleRole(role: UserRole) {
    setRoles((current) =>
      current.includes(role)
        ? current.filter((item) => item !== role)
        : [...current, role],
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Documentos</h1>
          <p className="text-sm text-slate-500">
            {total} documentos · {summary.indexed} indexados en esta página ·{" "}
            {summary.failed} con error
          </p>
        </div>
        {canManage ? (
          <Button
            onClick={() => {
              setShowUpload((value) => !value);
              setUploadError(null);
            }}
          >
            {showUpload ? "Cerrar formulario" : "Subir documento"}
          </Button>
        ) : null}
      </div>

      {actionError ? (
        <ErrorBanner message={actionError} onRetry={() => reload()} />
      ) : null}

      {showUpload && canManage ? (
        <Card className="p-5">
          <form className="space-y-4" onSubmit={submitUpload}>
            <div className="grid gap-4 md:grid-cols-2">
              <Field
                label="Archivo"
                htmlFor="file"
                hint="Máximo 20 MB. PDF, DOCX, TXT o MD."
              >
                <input
                  id="file"
                  type="file"
                  accept=".pdf,.docx,.txt,.md,application/pdf,text/plain,text/markdown,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                  onChange={(event) => {
                    const chosen = event.target.files?.[0] ?? null;
                    setFile(chosen);
                    if (chosen && !title) {
                      setTitle(chosen.name.replace(/\.[^.]+$/, ""));
                    }
                  }}
                  className="block w-full text-sm text-slate-600 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-900 file:px-3 file:py-2 file:text-sm file:font-medium file:text-white hover:file:bg-slate-800"
                />
              </Field>
              <Field label="Título" htmlFor="title">
                <Input
                  id="title"
                  required
                  maxLength={300}
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder="Política de devoluciones"
                />
              </Field>
              <Field label="Departamento" htmlFor="department">
                <Input
                  id="department"
                  required
                  maxLength={100}
                  value={department}
                  onChange={(event) => setDepartment(event.target.value)}
                  placeholder="Atención al cliente"
                />
              </Field>
              <Field label="Sensibilidad" htmlFor="sensitivity">
                <Select
                  id="sensitivity"
                  value={sensitivity}
                  onChange={(event) =>
                    setSensitivity(event.target.value as SensitivityLevel)
                  }
                >
                  {SENSITIVITIES.map((value) => (
                    <option key={value} value={value}>
                      {SENSITIVITY_LABELS[value]}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>

            <fieldset className="space-y-2">
              <legend className="text-sm font-medium text-slate-700">
                Roles con acceso
              </legend>
              <div className="flex flex-wrap gap-3">
                {ACL_ROLES.map((role) => (
                  <label
                    key={role}
                    className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700"
                  >
                    <input
                      type="checkbox"
                      checked={roles.includes(role)}
                      onChange={() => toggleRole(role)}
                      className="h-4 w-4 rounded border-slate-300"
                    />
                    {ROLE_LABELS[role]}
                  </label>
                ))}
              </div>
            </fieldset>

            {uploadError ? <ErrorBanner message={uploadError} /> : null}

            <div className="flex justify-end gap-2">
              <Button
                variant="secondary"
                onClick={() => {
                  setShowUpload(false);
                  resetUploadForm();
                }}
              >
                Cancelar
              </Button>
              <Button type="submit" disabled={uploading}>
                {uploading ? <Spinner /> : null}
                {uploading ? "Subiendo…" : "Subir y encolar"}
              </Button>
            </div>
          </form>
        </Card>
      ) : null}

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-end gap-3 border-b border-slate-200 px-4 py-3">
          <Field label="Estado" htmlFor="status-filter" className="w-40">
            <Select
              id="status-filter"
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value as DocumentStatus | "");
                setOffset(0);
              }}
            >
              {STATUS_FILTERS.map((value) => (
                <option key={value || "all"} value={value}>
                  {value ? DOCUMENT_STATUS_LABELS[value] : "Todos"}
                </option>
              ))}
            </Select>
          </Field>
          <Field
            label="Departamento"
            htmlFor="department-filter"
            className="w-56"
          >
            <Input
              id="department-filter"
              value={departmentFilter}
              onChange={(event) => {
                setDepartmentFilter(event.target.value);
                setOffset(0);
              }}
              placeholder="Filtrar por departamento"
            />
          </Field>
          <Button variant="secondary" onClick={() => reload()}>
            Actualizar
          </Button>
        </div>

        {error ? (
          <div className="p-4">
            <ErrorBanner message={error} onRetry={() => reload()} />
          </div>
        ) : loading ? (
          <div className="p-4">
            <LoadingBlock label="Cargando documentos…" />
          </div>
        ) : documents.length === 0 ? (
          <div className="p-4">
            <EmptyState
              title="No hay documentos con estos filtros"
              description="Sube el primer documento o ajusta los filtros de búsqueda."
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-medium">Documento</th>
                  <th className="px-4 py-3 font-medium">Departamento</th>
                  <th className="px-4 py-3 font-medium">Sensibilidad</th>
                  <th className="px-4 py-3 font-medium">Estado</th>
                  <th className="px-4 py-3 font-medium">Fragmentos</th>
                  <th className="px-4 py-3 font-medium">Actualizado</th>
                  <th className="px-4 py-3 text-right font-medium">Acciones</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {documents.map((document) => (
                  <tr key={document.id} className="hover:bg-slate-50/60">
                    <td className="max-w-[280px] px-4 py-3">
                      <p className="truncate font-medium text-slate-900">
                        {document.title}
                      </p>
                      <p className="truncate text-xs text-slate-500">
                        {document.original_filename} ·{" "}
                        {formatBytes(document.size_bytes)}
                      </p>
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {document.department}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={SENSITIVITY_TONES[document.sensitivity]}>
                        {SENSITIVITY_LABELS[document.sensitivity]}
                      </Badge>
                    </td>
                    <td className="px-4 py-3">
                      <div className="space-y-1">
                        <Badge tone={DOCUMENT_STATUS_TONES[document.status]}>
                          {DOCUMENT_STATUS_LABELS[document.status]}
                        </Badge>
                        {document.error_code ? (
                          <p className="font-mono text-xs text-red-600">
                            {document.error_code}
                          </p>
                        ) : null}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {document.chunk_count}
                    </td>
                    <td className="px-4 py-3 text-slate-500">
                      {formatDate(document.updated_at)}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex justify-end gap-1">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setSelectedId(document.id)}
                        >
                          Ver
                        </Button>
                        {canManage && document.status === "failed" ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={busyId === document.id}
                            onClick={() => void reindex(document)}
                          >
                            Reintentar
                          </Button>
                        ) : null}
                        {canManage && document.status !== "archived" ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={busyId === document.id}
                            onClick={() => void archive(document)}
                            className="text-red-600 hover:bg-red-50 hover:text-red-700"
                          >
                            Archivar
                          </Button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <Pagination
          offset={offset}
          limit={LIMIT}
          total={total}
          onChange={setOffset}
        />
      </Card>

      {selected ? (
        <Card className="p-5">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                {selected.title}
              </h2>
              <p className="text-xs text-slate-500">
                {selected.original_filename}
              </p>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setSelectedId(null)}
            >
              Cerrar
            </Button>
          </div>

          <dl className="mt-4 grid gap-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-400">
                Estado
              </dt>
              <dd className="mt-1">
                <Badge tone={DOCUMENT_STATUS_TONES[selected.status]}>
                  {DOCUMENT_STATUS_LABELS[selected.status]}
                </Badge>
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-400">
                Tipo
              </dt>
              <dd className="mt-1 text-slate-700">{selected.mime_type}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-400">
                Páginas
              </dt>
              <dd className="mt-1 text-slate-700">
                {selected.page_count ?? "—"}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-400">
                Fragmentos
              </dt>
              <dd className="mt-1 text-slate-700">{selected.chunk_count}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-400">
                Departamento
              </dt>
              <dd className="mt-1 text-slate-700">{selected.department}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-400">
                Sensibilidad
              </dt>
              <dd className="mt-1">
                <Badge tone={SENSITIVITY_TONES[selected.sensitivity]}>
                  {SENSITIVITY_LABELS[selected.sensitivity]}
                </Badge>
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-400">
                Indexado
              </dt>
              <dd className="mt-1 text-slate-700">
                {formatDate(selected.indexed_at)}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-400">
                Creado
              </dt>
              <dd className="mt-1 text-slate-700">
                {formatDate(selected.created_at)}
              </dd>
            </div>
          </dl>

          <div className="mt-4">
            <p className="text-xs uppercase tracking-wide text-slate-400">
              Roles con acceso
            </p>
            <div className="mt-1 flex flex-wrap gap-2">
              {selected.allowed_roles.map((role) => (
                <Badge key={role} tone="blue">
                  {ROLE_LABELS[role]}
                </Badge>
              ))}
            </div>
          </div>

          {selected.error_code ? (
            <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              Error de ingesta:{" "}
              <code className="font-mono text-xs">{selected.error_code}</code>
            </div>
          ) : null}
        </Card>
      ) : null}
    </div>
  );
}
