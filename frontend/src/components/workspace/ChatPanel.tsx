"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Bot,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  User,
} from "lucide-react";
import { Badge, Button, Select, Textarea } from "@/components/ui/primitives";
import { ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { streamProjectChat } from "@/lib/sse";
import { cn, formatRelativeDate } from "@/lib/utils";
import type {
  AgentConfigRead,
  AgentRole,
  ChatMessage,
  ProjectDocument,
} from "@/types/api";

interface ChatPanelProps {
  projectId: string;
  messages: ChatMessage[];
  documents: ProjectDocument[];
  selectedDocumentIds: string[];
  agentConfigs: AgentConfigRead[];
  onMessagesUpdated: () => Promise<void>;
}

export function ChatPanel({
  projectId,
  messages,
  documents,
  selectedDocumentIds,
  agentConfigs,
  onMessagesUpdated,
}: ChatPanelProps) {
  const { locale, t } = useI18n();
  const [agentRole, setAgentRole] = useState<AgentRole>("general");
  const [includeDocuments, setIncludeDocuments] = useState(true);
  const [prompt, setPrompt] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [streamingUserMsg, setStreamingUserMsg] = useState<string | null>(null);
  const [streamingAssistantText, setStreamingAssistantText] = useState("");
  const [activeModelLabel, setActiveModelLabel] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<{ code: string; detail: string } | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingAssistantText, streamingUserMsg]);

  const activeConfig = agentConfigs.find((c) => c.agent_role === agentRole);
  const effectiveProvider = activeConfig?.effective_provider_name || null;
  const effectiveModel = activeConfig?.effective_model_name || null;
  const isExternalProvider = effectiveProvider !== null;

  const activeDocs = documents.filter((d) => selectedDocumentIds.includes(d.id));
  const willSendDocs = includeDocuments && activeDocs.length > 0;

  const handleSend = async () => {
    const trimmed = prompt.trim();
    if (!trimmed || streaming) return;

    setErrorBanner(null);
    setPrompt("");
    setStreaming(true);
    setStreamingUserMsg(trimmed);
    setStreamingAssistantText("");
    setActiveModelLabel(effectiveModel);

    const controller = new AbortController();
    abortRef.current = controller;

    let streamErrored = false;

    try {
      await streamProjectChat({
        projectId,
        content: trimmed,
        agentRole,
        includeDocuments: willSendDocs,
        documentIds: willSendDocs ? selectedDocumentIds : undefined,
        signal: controller.signal,
        onMeta: (meta) => {
          setActiveModelLabel(meta.model_used);
        },
        onDelta: (chunk) => {
          setStreamingAssistantText((prev) => prev + chunk);
        },
        onError: (err) => {
          streamErrored = true;
          setErrorBanner(err);
        },
        onDone: async () => {
          await onMessagesUpdated();
        },
      });

      if (!streamErrored) {
        await onMessagesUpdated();
      }
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        if (err instanceof ApiError) {
          setErrorBanner({ code: err.code, detail: err.message });
        } else {
          setErrorBanner({
            code: "stream_error",
            detail: (err as Error).message || t("chat.streamError"),
          });
        }
      }
    } finally {
      abortRef.current = null;
      setStreaming(false);
      setStreamingUserMsg(null);
      setStreamingAssistantText("");
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
  };

  return (
    <section className="flex flex-col h-full bg-[var(--surface-window)]">
      {/* Chat Toolbar */}
      <div className="px-4 py-2.5 border-b border-[var(--border-subtle)] bg-[var(--surface-panel)] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-[var(--accent-primary)]" />
          <span className="text-sm font-semibold text-[var(--text-primary)]">
            {t("chat.title")}
          </span>
          {effectiveModel ? (
            <Badge variant="accent" className="font-mono text-[11px]">
              {effectiveModel}
            </Badge>
          ) : (
            <Badge variant="warning">{t("chat.noProvider")}</Badge>
          )}
        </div>

        <div className="flex items-center gap-2">
          <label className="text-xs text-[var(--text-muted)]" htmlFor="agent-role-select">
            {t("chat.roleLabel")}
          </label>
          <Select
            id="agent-role-select"
            value={agentRole}
            onChange={(e) => setAgentRole(e.target.value as AgentRole)}
            className="h-8 text-xs"
            disabled={streaming}
          >
            {(["general", "research", "writing", "evaluation", "creative"] as const).map(
              (roleKey) => (
                <option key={roleKey} value={roleKey}>
                  {t(`common.agentRoles.${roleKey}.label`)}
                </option>
              )
            )}
          </Select>
        </div>
      </div>

      {/* Privacy Transparency Banner */}
      <div
        className={cn(
          "px-4 py-2 border-b text-xs flex flex-wrap items-center justify-between gap-2",
          willSendDocs && isExternalProvider
            ? "bg-[var(--status-warning-bg)] border-amber-200 text-amber-900"
            : "bg-[var(--surface-toolbar)] border-[var(--border-subtle)] text-[var(--text-secondary)]"
        )}
      >
        <div className="flex items-center gap-2">
          {willSendDocs && isExternalProvider ? (
            <ShieldAlert className="h-4 w-4 text-[var(--status-warning)] shrink-0" />
          ) : (
            <ShieldCheck className="h-4 w-4 text-[var(--status-success)] shrink-0" />
          )}
          <span>
            {willSendDocs
              ? isExternalProvider
                ? t("chat.externalNotice", {
                    count: activeDocs.length,
                    provider: effectiveProvider || "",
                  })
                : `${t("chat.localActive", { count: activeDocs.length })}${
                    effectiveProvider === "antigravity" ? "" : ""
                  }.`
              : t("chat.excludedNotice")}
          </span>
        </div>

        <label className="inline-flex items-center gap-1.5 cursor-pointer select-none font-medium">
          <input
            type="checkbox"
            checked={includeDocuments}
            onChange={(e) => setIncludeDocuments(e.target.checked)}
            className="h-3.5 w-3.5 accent-[var(--accent-primary)]"
          />
          {t("chat.includeSelectedDocs", { count: activeDocs.length })}
        </label>
      </div>

      {/* Message Stream */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.length === 0 && !streamingUserMsg ? (
          <div className="h-full min-h-48 flex flex-col items-center justify-center text-center max-w-md mx-auto">
            <Bot className="h-8 w-8 text-[var(--accent-primary)] mb-2" />
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              {t("chat.emptyTitle")}
            </h3>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              {t("chat.emptyBody")}
            </p>
            {!effectiveModel ? (
              <Link href="/settings" className="mt-3">
                <Button size="sm">{t("chat.configureKey")}</Button>
              </Link>
            ) : null}
          </div>
        ) : null}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={cn(
              "flex gap-3 max-w-3xl",
              msg.role === "user" ? "ml-auto flex-row-reverse" : "mr-auto"
            )}
          >
            <div
              className={cn(
                "h-7 w-7 rounded-full shrink-0 flex items-center justify-center border",
                msg.role === "user"
                  ? "bg-[var(--accent-primary)] text-white border-[var(--accent-primary)]"
                  : "bg-[var(--surface-panel)] text-[var(--text-primary)] border-[var(--border-subtle)]"
              )}
            >
              {msg.role === "user" ? <User className="h-3.5 w-3.5" /> : <Bot className="h-3.5 w-3.5" />}
            </div>

            <div
              className={cn(
                "rounded-[var(--radius-panel)] px-3.5 py-2.5 text-sm border shadow-[var(--shadow-subtle)]",
                msg.role === "user"
                  ? "bg-[var(--accent-primary)] text-white border-[var(--accent-primary)]"
                  : "bg-[var(--surface-panel)] text-[var(--text-primary)] border-[var(--border-subtle)]"
              )}
            >
              <div className="whitespace-pre-wrap break-words leading-relaxed">{msg.content}</div>
              {msg.role === "assistant" ? (
                <div className="mt-2 pt-1.5 border-t border-[var(--border-subtle)] flex flex-wrap items-center gap-2 text-[10px] text-[var(--text-muted)]">
                  {msg.model_used ? <span className="font-mono">{msg.model_used}</span> : null}
                  <span>
                    &middot;{" "}
                    {t("chat.tokensLabel", {
                      count: msg.prompt_tokens + msg.completion_tokens,
                    })}
                  </span>
                  {msg.estimated_cost_usd > 0 ? (
                    <span>&middot; ${msg.estimated_cost_usd.toFixed(6)}</span>
                  ) : null}
                  <span>&middot; {formatRelativeDate(msg.created_at, locale)}</span>
                </div>
              ) : null}
            </div>
          </div>
        ))}

        {streamingUserMsg ? (
          <div className="flex gap-3 max-w-3xl ml-auto flex-row-reverse">
            <div className="h-7 w-7 rounded-full shrink-0 flex items-center justify-center bg-[var(--accent-primary)] text-white">
              <User className="h-3.5 w-3.5" />
            </div>
            <div className="rounded-[var(--radius-panel)] px-3.5 py-2.5 text-sm bg-[var(--accent-primary)] text-white shadow-[var(--shadow-subtle)] whitespace-pre-wrap">
              {streamingUserMsg}
            </div>
          </div>
        ) : null}

        {streaming ? (
          <div className="flex gap-3 max-w-3xl mr-auto">
            <div className="h-7 w-7 rounded-full shrink-0 flex items-center justify-center bg-[var(--surface-panel)] border border-[var(--border-subtle)]">
              <Bot className="h-3.5 w-3.5 text-[var(--accent-primary)]" />
            </div>
            <div className="rounded-[var(--radius-panel)] px-3.5 py-2.5 text-sm bg-[var(--surface-panel)] border border-[var(--border-subtle)] shadow-[var(--shadow-subtle)] min-w-44">
              <div className="whitespace-pre-wrap break-words leading-relaxed">
                {streamingAssistantText || t("chat.thinking")}
              </div>
              {activeModelLabel ? (
                <div className="mt-2 text-[10px] font-mono text-[var(--text-muted)]">
                  {t("chat.streamingFrom", { model: activeModelLabel })}
                </div>
              ) : null}
            </div>
          </div>
        ) : null}

        {errorBanner ? (
          <div className="rounded-[var(--radius-panel)] border border-red-200 bg-[var(--status-danger-bg)] p-3 flex items-start justify-between gap-3 max-w-2xl">
            <div className="flex items-start gap-2 text-xs text-[var(--status-danger)]">
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">
                  {t("chat.errorTitle", { code: errorBanner.code })}
                </p>
                <p className="mt-0.5">{errorBanner.detail}</p>
              </div>
            </div>
            {errorBanner.code === "provider_not_configured" || errorBanner.code === "auth_error" ? (
              <Link href="/settings">
                <Button size="sm" variant="outline">
                  {t("chat.aiSettings")}
                </Button>
              </Link>
            ) : null}
          </div>
        ) : null}

        <div ref={bottomRef} />
      </div>

      {/* Composer */}
      <div className="p-3 border-t border-[var(--border-subtle)] bg-[var(--surface-panel)]">
        <div className="flex items-end gap-2">
          <Textarea
            rows={2}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder={
              effectiveModel
                ? t("chat.placeholderReady")
                : t("chat.placeholderNoProvider")
            }
            disabled={streaming}
            className="resize-none bg-[var(--surface-window)]"
          />
          {streaming ? (
            <Button variant="danger" onClick={handleStop} className="h-10 shrink-0">
              <Square className="h-3.5 w-3.5" />
              {t("chat.stop")}
            </Button>
          ) : (
            <Button
              onClick={handleSend}
              disabled={!prompt.trim()}
              className="h-10 shrink-0"
            >
              <Send className="h-3.5 w-3.5" />
              {t("chat.send")}
            </Button>
          )}
        </div>
      </div>
    </section>
  );
}
