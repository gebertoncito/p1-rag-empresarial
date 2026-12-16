"use client";

import { useState } from "react";

import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  LoadingBlock,
  Select,
  Spinner,
} from "@/components/ui";
import { apiFetch, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate } from "@/lib/format";
import { ASSIGNABLE_ROLES, ROLE_LABELS } from "@/lib/labels";
import type {
  AdminUserList,
  AdminUserOut,
  MetricsOut,
  UserRole,
} from "@/lib/types";
import { useApiQuery } from "@/lib/use-api";

function MetricCard({
  label,
  value,
  hint,
  tone = "neutral",
}: {
  label: string;
  value: number | string;
  hint?: string;
  tone?: "neutral" | "green" | "amber" | "red";
}) {
  const toneClass = {
    neutral: "text-slate-900",
    green: "text-emerald-600",
    amber: "text-amber-600",
    red: "text-red-600",
  }[tone];

  return (
    <Card className="p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
        {label}
      </p>
      <p className={`mt-1 text-2xl font-semibold ${toneClass}`}>{value}</p>
      {hint ? <p className="mt-1 text-xs text-slate-500">{hint}</p> : null}
    </Card>
  );
}

function latency(value: number | null): string {
  return value === null ? "—" : `${value} ms`;
}

export default function AdminView() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";

  const metricsQuery = useApiQuery<MetricsOut>("/admin/metrics");
  const usersQuery = useApiQuery<AdminUserList>(
    isAdmin ? "/admin/users?limit=100" : null,
  );

  const metrics = metricsQuery.data;
  const users = usersQuery.data?.items ?? [];

  const [busyUserId, setBusyUserId] = useState<string | null>(null);
  const [usersError, setUsersError] = useState<string | null>(null);

  const [newUsername, setNewUsername] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<UserRole>("support_agent");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  async function patchUser(
    target: AdminUserOut,
    body: { role?: UserRole; is_active?: boolean },
  ) {
    setBusyUserId(target.id);
    setUsersError(null);
    try {
      await apiFetch<AdminUserOut>(`/admin/users/${target.id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      usersQuery.reload();
    } catch (caught) {
      setUsersError(errorMessage(caught));
    } finally {
      setBusyUserId(null);
    }
  }

  async function createUser(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCreating(true);
    setCreateError(null);
    try {
      await apiFetch<AdminUserOut>("/admin/users", {
        method: "POST",
        body: JSON.stringify({
          username: newUsername.trim(),
          password: newPassword,
          role: newRole,
        }),
      });
      setNewUsername("");
      setNewPassword("");
      setNewRole("support_agent");
      usersQuery.reload();
    } catch (caught) {
      setCreateError(errorMessage(caught));
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Administración</h1>
        <p className="text-sm text-slate-500">
          Estado del servicio y gestión de acceso.
        </p>
      </div>

      {metricsQuery.error ? (
        <ErrorBanner
          message={metricsQuery.error}
          onRetry={() => metricsQuery.reload()}
        />
      ) : null}

      {metricsQuery.loading ? (
        <LoadingBlock label="Cargando métricas…" />
      ) : metrics ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard
              label="Documentos"
              value={metrics.documents.total}
              hint={`${metrics.documents.indexed} indexados · ${metrics.documents.pending} pendientes`}
            />
            <MetricCard
              label="Fallos de ingesta"
              value={metrics.documents.failed}
              tone={metrics.documents.failed > 0 ? "red" : "neutral"}
              hint="Documentos que no se pudieron indexar"
            />
            <MetricCard
              label="Conversaciones"
              value={metrics.conversations.total}
              hint="Creadas por todos los usuarios"
            />
            <MetricCard
              label="Respuestas"
              value={metrics.chat.answered}
              tone="green"
              hint={`${metrics.chat.insufficient_evidence} sin evidencia · ${metrics.chat.errors} errores`}
            />
          </div>

          <Card className="p-5">
            <h2 className="text-sm font-semibold text-slate-900">
              Latencia (últimas respuestas)
            </h2>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <p className="text-xs uppercase tracking-wide text-slate-400">
                  Retrieval p50 / p95
                </p>
                <p className="mt-1 text-lg font-semibold text-slate-800">
                  {latency(metrics.latency.retrieval_p50_ms)} /{" "}
                  {latency(metrics.latency.retrieval_p95_ms)}
                </p>
              </div>
              <div>
                <p className="text-xs uppercase tracking-wide text-slate-400">
                  Respuesta p50 / p95
                </p>
                <p className="mt-1 text-lg font-semibold text-slate-800">
                  {latency(metrics.latency.answer_p50_ms)} /{" "}
                  {latency(metrics.latency.answer_p95_ms)}
                </p>
              </div>
            </div>
          </Card>
        </>
      ) : null}

      {isAdmin ? (
        <Card className="overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Usuarios</h2>
              <p className="text-xs text-slate-500">
                Cambiar el rol revoca las sesiones activas del usuario.
              </p>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => usersQuery.reload()}
            >
              Actualizar
            </Button>
          </div>

          {usersQuery.error || usersError ? (
            <div className="p-4">
              <ErrorBanner
                message={usersError ?? usersQuery.error ?? ""}
                onRetry={() => usersQuery.reload()}
              />
            </div>
          ) : null}

          {usersQuery.loading ? (
            <div className="p-4">
              <LoadingBlock label="Cargando usuarios…" />
            </div>
          ) : users.length === 0 ? (
            <div className="p-4">
              <EmptyState title="No hay usuarios" />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-3 font-medium">Usuario</th>
                    <th className="px-4 py-3 font-medium">Rol</th>
                    <th className="px-4 py-3 font-medium">Estado</th>
                    <th className="px-4 py-3 font-medium">Último acceso</th>
                    <th className="px-4 py-3 text-right font-medium">
                      Acciones
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {users.map((item) => {
                    const isSelf = item.id === user?.id;
                    const busy = busyUserId === item.id;
                    return (
                      <tr key={item.id} className="hover:bg-slate-50/60">
                        <td className="px-4 py-3">
                          <p className="font-medium text-slate-900">
                            {item.username}
                          </p>
                          <p className="text-xs text-slate-500">
                            Alta: {formatDate(item.created_at)}
                          </p>
                        </td>
                        <td className="px-4 py-3">
                          <Select
                            aria-label={`Rol de ${item.username}`}
                            value={item.role}
                            disabled={isSelf || busy}
                            onChange={(event) =>
                              void patchUser(item, {
                                role: event.target.value as UserRole,
                              })
                            }
                            className="max-w-48"
                          >
                            {ASSIGNABLE_ROLES.map((role) => (
                              <option key={role} value={role}>
                                {ROLE_LABELS[role]}
                              </option>
                            ))}
                          </Select>
                        </td>
                        <td className="px-4 py-3">
                          <Badge tone={item.is_active ? "green" : "neutral"}>
                            {item.is_active ? "Activo" : "Inactivo"}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-slate-500">
                          {formatDate(item.last_login_at)}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <Button
                            variant={item.is_active ? "ghost" : "secondary"}
                            size="sm"
                            disabled={isSelf || busy}
                            onClick={() =>
                              void patchUser(item, {
                                is_active: !item.is_active,
                              })
                            }
                          >
                            {busy ? <Spinner /> : null}
                            {item.is_active ? "Desactivar" : "Activar"}
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <form
            className="grid gap-3 border-t border-slate-200 bg-slate-50/60 p-4 md:grid-cols-[1fr_1fr_14rem_auto] md:items-end"
            onSubmit={createUser}
          >
            <Field label="Nuevo usuario" htmlFor="new-username">
              <Input
                id="new-username"
                required
                minLength={3}
                maxLength={64}
                value={newUsername}
                onChange={(event) => setNewUsername(event.target.value)}
                placeholder="nuevo.usuario"
              />
            </Field>
            <Field
              label="Contraseña inicial"
              htmlFor="new-password"
              hint="Mínimo 12 caracteres."
            >
              <Input
                id="new-password"
                type="password"
                required
                minLength={12}
                maxLength={256}
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
              />
            </Field>
            <Field label="Rol" htmlFor="new-role">
              <Select
                id="new-role"
                value={newRole}
                onChange={(event) => setNewRole(event.target.value as UserRole)}
              >
                {ASSIGNABLE_ROLES.map((role) => (
                  <option key={role} value={role}>
                    {ROLE_LABELS[role]}
                  </option>
                ))}
              </Select>
            </Field>
            <Button type="submit" disabled={creating}>
              {creating ? <Spinner /> : null}
              Crear
            </Button>
          </form>

          {createError ? (
            <div className="px-4 pb-4">
              <ErrorBanner message={createError} />
            </div>
          ) : null}
        </Card>
      ) : null}
    </div>
  );
}
