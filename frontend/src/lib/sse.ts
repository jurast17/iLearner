import { API_BASE_URL, ApiError } from "@/lib/api";
import type {
  AgentRole,
  ChatStreamDone,
  ChatStreamMeta,
  CitationViolation,
  DraftSectionRead,
  SectionReviewResponse,
} from "@/types/api";

async function consumeSseStream(
  url: string,
  body: unknown,
  handlers: Record<string, (payload: Record<string, unknown>) => void>,
  signal?: AbortSignal
): Promise<void> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });

  if (!response.ok) {
    let detail = `Failed to start stream (${response.status})`;
    let code = `http_${response.status}`;
    try {
      const payload = await response.json();
      if (typeof payload?.detail === "string") detail = payload.detail;
      if (typeof payload?.code === "string") code = payload.code;
    } catch {
      // ignore parse failure
    }
    throw new ApiError(detail, response.status, code);
  }

  if (!response.body) {
    throw new ApiError("Streaming response body was empty.", 500, "empty_stream");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const dispatchBlock = (rawBlock: string) => {
    const trimmed = rawBlock.trim();
    if (!trimmed) return;
    let eventName = "message";
    const dataLines: string[] = [];

    for (const line of trimmed.split(/\r?\n/)) {
      if (line.startsWith("event:")) {
        eventName = line.slice("event:".length).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice("data:".length).trim());
      }
    }

    if (!dataLines.length) return;
    const payload = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
    handlers[eventName]?.(payload);
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let separatorIndex = buffer.search(/\r?\n\r?\n/);
    while (separatorIndex !== -1) {
      const block = buffer.slice(0, separatorIndex);
      const sepMatch = buffer.slice(separatorIndex).match(/^\r?\n\r?\n/);
      buffer = buffer.slice(separatorIndex + (sepMatch ? sepMatch[0].length : 2));
      dispatchBlock(block);
      separatorIndex = buffer.search(/\r?\n\r?\n/);
    }
  }

  if (buffer.trim()) {
    dispatchBlock(buffer);
  }
}

export interface StreamChatOptions {
  projectId: string;
  content: string;
  agentRole: AgentRole;
  includeDocuments: boolean;
  documentIds?: string[];
  signal?: AbortSignal;
  onMeta?: (meta: ChatStreamMeta) => void;
  onDelta: (chunk: string) => void;
  onDone?: (done: ChatStreamDone) => void;
  onError?: (err: { code: string; detail: string }) => void;
}

export async function streamProjectChat(options: StreamChatOptions): Promise<void> {
  await consumeSseStream(
    `${API_BASE_URL}/api/v1/projects/${options.projectId}/chat/stream`,
    {
      content: options.content,
      agent_role: options.agentRole,
      include_documents: options.includeDocuments,
      document_ids: options.documentIds?.length ? options.documentIds : null,
    },
    {
      meta: (p) => options.onMeta?.(p as unknown as ChatStreamMeta),
      delta: (p) => typeof p.content === "string" && options.onDelta(p.content),
      done: (p) => options.onDone?.(p as unknown as ChatStreamDone),
      error: (p) =>
        options.onError?.({
          code: String(p.code || "provider_error"),
          detail: String(p.detail || "Streaming error occurred."),
        }),
    },
    options.signal
  );
}

export interface StreamSectionOptions {
  sectionId: string;
  signal?: AbortSignal;
  onStage?: (stage: { stage: string; cycle: number; model_used?: string }) => void;
  onDelta: (chunk: string, cycle?: number) => void;
  onCitationCheck?: (res: { is_valid: boolean; violations: CitationViolation[] }) => void;
  onReview?: (review: SectionReviewResponse) => void;
  onDone?: (payload: { section: DraftSectionRead; cycles_completed?: number }) => void;
  onError?: (err: { code: string; detail: string }) => void;
}

function buildSectionHandlers(options: StreamSectionOptions) {
  return {
    stage: (p: Record<string, unknown>) =>
      options.onStage?.(p as { stage: string; cycle: number; model_used?: string }),
    delta: (p: Record<string, unknown>) => {
      if (typeof p.content === "string") {
        options.onDelta(p.content, typeof p.cycle === "number" ? p.cycle : undefined);
      }
    },
    citation_check: (p: Record<string, unknown>) =>
      options.onCitationCheck?.(p as { is_valid: boolean; violations: CitationViolation[] }),
    review: (p: Record<string, unknown>) =>
      options.onReview?.(p as unknown as SectionReviewResponse),
    done: (p: Record<string, unknown>) =>
      options.onDone?.(p as { section: DraftSectionRead; cycles_completed?: number }),
    error: (p: Record<string, unknown>) =>
      options.onError?.({
        code: String(p.code || "provider_error"),
        detail: String(p.detail || "Writing stream failed."),
      }),
  };
}

export async function streamSectionDraft(options: StreamSectionOptions): Promise<void> {
  await consumeSseStream(
    `${API_BASE_URL}/api/v1/sections/${options.sectionId}/draft/stream`,
    {},
    buildSectionHandlers(options),
    options.signal
  );
}

export async function streamSectionRevise(
  options: StreamSectionOptions & {
    issueIds: string[];
    suggestionIds: string[];
    userGuidance?: string;
  }
): Promise<void> {
  await consumeSseStream(
    `${API_BASE_URL}/api/v1/sections/${options.sectionId}/revise/stream`,
    {
      issue_ids: options.issueIds,
      suggestion_ids: options.suggestionIds,
      user_guidance: options.userGuidance || null,
    },
    buildSectionHandlers(options),
    options.signal
  );
}

export async function streamSectionPipeline(
  options: StreamSectionOptions & { maxCycles?: number }
): Promise<void> {
  await consumeSseStream(
    `${API_BASE_URL}/api/v1/sections/${options.sectionId}/run-pipeline/stream`,
    { max_cycles: options.maxCycles ?? null },
    buildSectionHandlers(options),
    options.signal
  );
}
