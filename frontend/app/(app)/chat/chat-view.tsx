"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Spinner,
  Textarea,
} from "@/components/ui";
import { apiFetch, ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cx, formatDate } from "@/lib/format";
import type {
  ChatResponse,
  Citation,
  ConversationList,
  ConversationOut,
  MessageOut,
} from "@/lib/types";
import { useApiQuery } from "@/lib/use-api";

const SUGGESTIONS = [
  "¿Cuál es el plazo de devolución de un pedido?",
  "¿Cómo se gestiona un cliente enfadado por una incidencia?",
  "¿Qué pasos sigue el reembolso de un producto defectuoso?",
];

function CitationCard({ citation }: { citation: Citation }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <span className="font-medium text-slate-700">
          {citation.redacted
            ? "Fuente no disponible"
            : citation.title || "Documento sin título"}
        </span>
        <span className="text-slate-500">
          {citation.page ? `p. ${citation.page}` : null}
          {citation.section ? ` · ${citation.section}` : null}
        </span>
      </div>
      {citation.redacted ? (
        <p className="mt-1 italic text-slate-500">
          El documento ya no está disponible para tu rol.
        </p>
      ) : citation.snippet ? (
        <blockquote className="mt-1 border-l-2 border-slate-300 pl-2 text-slate-600">
          {citation.snippet}
        </blockquote>
      ) : null}
    </div>
  );
}

function MessageBubble({ message }: { message: MessageOut }) {
  const isUser = message.role === "user";
  return (
    <div className={cx("flex", isUser ? "justify-end" : "justify-start")}>
      <div
        className={cx(
          "max-w-[85%] space-y-3 rounded-2xl px-4 py-3 text-sm leading-relaxed",
          isUser
            ? "bg-slate-900 text-slate-50"
            : "border border-slate-200 bg-white text-slate-800",
        )}
      >
        {message.status === "insufficient_evidence" ? (
          <p className="rounded-lg bg-amber-50 px-3 py-2 text-amber-800">
            No encontré evidencia suficiente en los documentos disponibles para
            responder con seguridad.
          </p>
        ) : message.status === "error" ? (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-red-700">
            {message.content || "No se pudo completar la respuesta."}
          </p>
        ) : (
          <p className="whitespace-pre-wrap">{message.content}</p>
        )}

        {message.citations.length > 0 ? (
          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">
              Fuentes
            </p>
            {message.citations.map((citation, index) => (
              <CitationCard
                key={`${message.id}-${citation.chunk_id ?? index}`}
                citation={citation}
              />
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function ThinkingBubble() {
  return (
    <div className="flex justify-start">
      <div className="flex items-center gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-500">
        <Spinner className="text-slate-400" />
        Buscando en la documentación…
      </div>
    </div>
  );
}

export default function ChatView() {
  const { user } = useAuth();
  const conversationsQuery = useApiQuery<ConversationList>(
    "/conversations?limit=50",
  );
  const conversations = useMemo(
    () => conversationsQuery.data?.items ?? [],
    [conversationsQuery.data],
  );

  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageOut[]>([]);
  const [draft, setDraft] = useState("");
  const [loadingThread, setLoadingThread] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<{ message: string; code?: string } | null>(
    null,
  );
  const scrollRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messages, sending]);

  async function openConversation(id: string) {
    setActiveId(id);
    setLoadingThread(true);
    setError(null);
    try {
      const data = await apiFetch<ConversationOut>(`/conversations/${id}`);
      setMessages(data.messages);
    } catch (caught) {
      setError({ message: errorMessage(caught) });
    } finally {
      setLoadingThread(false);
    }
  }

  function startNewConversation() {
    setActiveId(null);
    setMessages([]);
    setDraft("");
    setError(null);
    composerRef.current?.focus();
  }

  async function deleteConversation(id: string) {
    if (!window.confirm("¿Eliminar esta conversación? No se puede deshacer.")) {
      return;
    }
    try {
      await apiFetch<void>(`/conversations/${id}`, { method: "DELETE" });
      conversationsQuery.reload();
      if (activeId === id) startNewConversation();
    } catch (caught) {
      setError({ message: errorMessage(caught) });
    }
  }

  async function send() {
    const question = draft.trim();
    if (!question || sending) return;

    const previous = messages;
    const optimistic: MessageOut = {
      id: `local-${Date.now()}`,
      role: "user",
      content: question,
      status: "answered",
      created_at: new Date().toISOString(),
      citations: [],
    };

    setSending(true);
    setError(null);
    setDraft("");
    setMessages([...previous, optimistic]);

    try {
      const response = await apiFetch<ChatResponse>("/chat", {
        method: "POST",
        body: JSON.stringify({
          question,
          conversation_id: activeId,
        }),
      });
      setActiveId(response.conversation_id);
      const data = await apiFetch<ConversationOut>(
        `/conversations/${response.conversation_id}`,
      );
      setMessages(data.messages);
      conversationsQuery.reload();
    } catch (caught) {
      setMessages(previous);
      setDraft(question);
      if (caught instanceof ApiError) {
        setError({ message: caught.message, code: caught.code });
      } else {
        setError({ message: errorMessage(caught) });
      }
    } finally {
      setSending(false);
    }
  }

  function onKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void send();
    }
  }

  const activeTitle =
    conversations.find((item) => item.id === activeId)?.title ?? "Nueva consulta";

  const bannerError =
    error ??
    (conversationsQuery.error ? { message: conversationsQuery.error } : null);

  return (
    <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
      <aside className="flex flex-col gap-3">
        <Button onClick={startNewConversation} className="w-full">
          Nueva consulta
        </Button>
        <Card className="flex min-h-0 flex-1 flex-col overflow-hidden">
          <p className="border-b border-slate-100 px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-400">
            Conversaciones
          </p>
          <div className="max-h-64 flex-1 space-y-1 overflow-y-auto p-2 lg:max-h-[calc(100vh-14rem)]">
            {conversationsQuery.loading ? (
              <div className="flex items-center gap-2 px-2 py-3 text-xs text-slate-500">
                <Spinner className="text-slate-400" /> Cargando…
              </div>
            ) : conversations.length === 0 ? (
              <p className="px-2 py-3 text-xs text-slate-500">
                Aún no tienes conversaciones.
              </p>
            ) : (
              conversations.map((conversation) => (
                <div
                  key={conversation.id}
                  className={cx(
                    "group flex items-start gap-1 rounded-lg px-2 py-2 text-left transition-colors",
                    conversation.id === activeId
                      ? "bg-slate-100"
                      : "hover:bg-slate-50",
                  )}
                >
                  <button
                    type="button"
                    onClick={() => void openConversation(conversation.id)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <span className="block truncate text-sm font-medium text-slate-800">
                      {conversation.title}
                    </span>
                    <span className="block text-xs text-slate-500">
                      {formatDate(conversation.updated_at)}
                    </span>
                  </button>
                  <button
                    type="button"
                    aria-label="Eliminar conversación"
                    onClick={() => void deleteConversation(conversation.id)}
                    className="rounded p-1 text-slate-400 opacity-0 transition-opacity hover:bg-red-50 hover:text-red-600 focus:opacity-100 group-hover:opacity-100"
                  >
                    ×
                  </button>
                </div>
              ))
            )}
          </div>
        </Card>
      </aside>

      <Card className="flex h-[calc(100vh-8.5rem)] min-h-[540px] flex-col overflow-hidden">
        <div className="flex items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold text-slate-900">
              {activeTitle}
            </h1>
            <p className="text-xs text-slate-500">
              Respuestas basadas en la documentación que puedes consultar.
            </p>
          </div>
          <span className="hidden shrink-0 text-xs text-slate-400 sm:block">
            {user?.username}
          </span>
        </div>

        <div ref={scrollRef} className="flex-1 space-y-4 overflow-y-auto px-4 py-5">
          {loadingThread ? (
            <div className="flex h-full items-center justify-center gap-3 text-sm text-slate-500">
              <Spinner className="text-slate-400" />
              Cargando conversación…
            </div>
          ) : messages.length === 0 && !sending ? (
            <div className="mx-auto max-w-xl py-8">
              <EmptyState
                title="Pregunta sobre la documentación interna"
                description="El asistente responde solo si encuentra evidencia suficiente y siempre muestra las fuentes."
                action={
                  <div className="mt-2 flex flex-col gap-2">
                    {SUGGESTIONS.map((suggestion) => (
                      <button
                        key={suggestion}
                        type="button"
                        onClick={() => {
                          setDraft(suggestion);
                          composerRef.current?.focus();
                        }}
                        className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-sm text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50"
                      >
                        {suggestion}
                      </button>
                    ))}
                  </div>
                }
              />
              <p className="mt-4 text-center text-xs text-slate-400">
                La primera consulta tras arrancar el backend puede tardar hasta
                dos minutos: se cargan los modelos en memoria.
              </p>
            </div>
          ) : (
            <>
              {messages.map((message) => (
                <MessageBubble key={message.id} message={message} />
              ))}
              {sending ? <ThinkingBubble /> : null}
            </>
          )}
        </div>

        <div className="border-t border-slate-200 bg-white px-4 py-3">
          {bannerError ? (
            <div className="mb-3">
              <ErrorBanner message={bannerError.message} code={bannerError.code} />
            </div>
          ) : null}
          <div className="flex items-end gap-2">
            <Textarea
              ref={composerRef}
              rows={2}
              maxLength={2000}
              placeholder="Escribe tu pregunta… (Enter para enviar, Shift+Enter para salto de línea)"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={onKeyDown}
              disabled={sending}
              className="resize-none"
            />
            <Button
              onClick={() => void send()}
              disabled={sending || draft.trim().length === 0}
              className="h-[52px] shrink-0"
            >
              {sending ? <Spinner /> : null}
              Enviar
            </Button>
          </div>
          <p className="mt-1 text-right text-xs text-slate-400">
            {draft.length}/2000 caracteres
          </p>
        </div>
      </Card>
    </div>
  );
}
