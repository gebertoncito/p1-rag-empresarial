"use client";

import { useState } from "react";

import {
  Badge,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  LoadingBlock,
  Pagination,
  Select,
} from "@/components/ui";
import { formatDate, shortId } from "@/lib/format";
import { outcomeTone, ROLE_SHORT_LABELS } from "@/lib/labels";
import type { AuditList } from "@/lib/types";
import { useApiQuery } from "@/lib/use-api";

const LIMIT = 20;

export default function AuditView() {
  const [offset, setOffset] = useState(0);
  const [action, setAction] = useState("");
  const [outcome, setOutcome] = useState("");
  const [actorId, setActorId] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");

  const query = new URLSearchParams({
    limit: String(LIMIT),
    offset: String(offset),
  });
  if (action.trim()) query.set("action", action.trim());
  if (outcome) query.set("outcome", outcome);
  if (actorId.trim()) query.set("actor_id", actorId.trim());
  if (from) query.set("from", `${from}T00:00:00`);
  if (to) query.set("to", `${to}T23:59:59`);

  const { data, error, loading, reload } = useApiQuery<AuditList>(
    `/audit?${query.toString()}`,
  );

  const items = data?.items ?? [];
  const total = data?.total ?? 0;

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Auditoría</h1>
        <p className="text-sm text-slate-500">
          Registro de accesos y acciones sensibles. Solo lectura.
        </p>
      </div>

      {error ? <ErrorBanner message={error} onRetry={() => reload()} /> : null}

      <Card className="overflow-hidden">
        <div className="grid gap-3 border-b border-slate-200 p-4 md:grid-cols-2 lg:grid-cols-5">
          <Field label="Acción" htmlFor="audit-action">
            <Input
              id="audit-action"
              value={action}
              onChange={(event) => {
                setAction(event.target.value);
                setOffset(0);
              }}
              placeholder="document.uploaded"
            />
          </Field>
          <Field label="Resultado" htmlFor="audit-outcome">
            <Select
              id="audit-outcome"
              value={outcome}
              onChange={(event) => {
                setOutcome(event.target.value);
                setOffset(0);
              }}
            >
              <option value="">Todos</option>
              <option value="success">Éxito</option>
              <option value="failure">Fallo</option>
              <option value="denied">Denegado</option>
            </Select>
          </Field>
          <Field label="Actor (UUID)" htmlFor="audit-actor">
            <Input
              id="audit-actor"
              value={actorId}
              onChange={(event) => {
                setActorId(event.target.value);
                setOffset(0);
              }}
              placeholder="Opcional"
            />
          </Field>
          <Field label="Desde" htmlFor="audit-from">
            <Input
              id="audit-from"
              type="date"
              value={from}
              onChange={(event) => {
                setFrom(event.target.value);
                setOffset(0);
              }}
            />
          </Field>
          <Field label="Hasta" htmlFor="audit-to">
            <Input
              id="audit-to"
              type="date"
              value={to}
              onChange={(event) => {
                setTo(event.target.value);
                setOffset(0);
              }}
            />
          </Field>
        </div>

        {loading ? (
          <div className="p-4">
            <LoadingBlock label="Cargando auditoría…" />
          </div>
        ) : items.length === 0 ? (
          <div className="p-4">
            <EmptyState
              title="Sin eventos"
              description="Ajusta los filtros o amplía el rango de fechas."
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-medium">Fecha</th>
                  <th className="px-4 py-3 font-medium">Acción</th>
                  <th className="px-4 py-3 font-medium">Actor</th>
                  <th className="px-4 py-3 font-medium">Recurso</th>
                  <th className="px-4 py-3 font-medium">Resultado</th>
                  <th className="px-4 py-3 font-medium">Petición</th>
                  <th className="px-4 py-3 font-medium">Detalle</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((event) => (
                  <tr key={event.id} className="align-top hover:bg-slate-50/60">
                    <td className="whitespace-nowrap px-4 py-3 text-slate-500">
                      {formatDate(event.created_at)}
                    </td>
                    <td className="px-4 py-3">
                      <code className="font-mono text-xs text-slate-800">
                        {event.action}
                      </code>
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {event.actor_role
                        ? ROLE_SHORT_LABELS[event.actor_role]
                        : "sistema"}
                      <span className="block font-mono text-xs text-slate-400">
                        {shortId(event.actor_id)}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {event.resource_type ?? "—"}
                      <span className="block font-mono text-xs text-slate-400">
                        {shortId(event.resource_id)}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={outcomeTone(event.outcome)}>
                        {event.outcome}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-500">
                      {shortId(event.request_id)}
                    </td>
                    <td className="max-w-[280px] px-4 py-3">
                      {Object.keys(event.metadata).length === 0 ? (
                        <span className="text-xs text-slate-400">—</span>
                      ) : (
                        <details>
                          <summary className="cursor-pointer text-xs text-slate-500">
                            Ver metadatos
                          </summary>
                          <pre className="mt-1 max-h-40 overflow-auto rounded bg-slate-900 p-2 text-[11px] leading-relaxed text-slate-100">
                            {JSON.stringify(event.metadata, null, 2)}
                          </pre>
                        </details>
                      )}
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
    </div>
  );
}
