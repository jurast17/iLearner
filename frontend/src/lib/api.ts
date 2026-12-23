import type {
  AgentConfigRead,
  AgentConfigUpdateItem,
  AntigravityLoginResponse,
  AntigravityQuotaItem,
  AntigravityStatusRead,
  ChatMessage,
  CitationStyle,
  ContentDensity,
  DraftCitationCheckResponse,
  DraftSectionRead,
  FormattedBibliographyResponse,
  HealthResponse,
  ModelInfo,
  ParsedRequirementsDraft,
  PresentationDetail,
  PresentationSlideRead,
  PresentationSummary,
  PresentationTheme,
  PresentationType,
  Project,
  ProjectCreatePayload,
  ProjectDetail,
  ProjectDocument,
  ProjectDocumentDetail,
  ProjectSourceRead,
  ProjectUpdatePayload,
  ProviderName,
  ProviderRead,
  ProviderTestResult,
  ResearchProviderRead,
  ResearchProviderUpsertPayload,
  ResearchSearchRequest,
  ResearchSearchResponse,
  RestoreBackupResponse,
  SectionReviewResponse,
  SectionVersionRead,
  SlideContent,
  SlideLayoutType,
  SourceCandidate,
  SystemDiagnosticsResponse,
  UniversityProfileCreatePayload,
  UniversityProfileRead,
  UsageSummary,
  UserProfileRead,
  UserProfileUpdatePayload,
  VerificationReportRead,
  VerificationReportSummary,
  WritingDraftDetail,
  WritingDraftSummary,
  WritingMode,
} from "@/types/api";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let code = `http_${response.status}`;
    try {
      const errBody = await response.json();
      if (typeof errBody?.detail === "string") message = errBody.detail;
      if (typeof errBody?.code === "string") code = errBody.code;
    } catch {
      // ignore non-JSON errors
    }
    throw new ApiError(message, response.status, code);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const api = {
  health: () => requestJson<HealthResponse>("/api/v1/health"),

  listProjects: () => requestJson<Project[]>("/api/v1/projects"),
  createProject: (payload: ProjectCreatePayload) =>
    requestJson<Project>("/api/v1/projects", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getProject: (projectId: string) =>
    requestJson<ProjectDetail>(`/api/v1/projects/${projectId}`),
  updateProject: (projectId: string, payload: ProjectUpdatePayload) =>
    requestJson<Project>(`/api/v1/projects/${projectId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteProject: (projectId: string) =>
    requestJson<void>(`/api/v1/projects/${projectId}`, { method: "DELETE" }),

  listDocuments: (projectId: string) =>
    requestJson<ProjectDocument[]>(`/api/v1/projects/${projectId}/documents`),
  uploadDocument: (projectId: string, file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return requestJson<ProjectDocument>(`/api/v1/projects/${projectId}/documents`, {
      method: "POST",
      body: formData,
    });
  },
  getDocument: (projectId: string, docId: string) =>
    requestJson<ProjectDocumentDetail>(`/api/v1/projects/${projectId}/documents/${docId}`),
  deleteDocument: (projectId: string, docId: string) =>
    requestJson<void>(`/api/v1/projects/${projectId}/documents/${docId}`, {
      method: "DELETE",
    }),

  listProviders: () => requestJson<ProviderRead[]>("/api/v1/providers"),
  testProvider: (providerName: ProviderName = "antigravity") =>
    requestJson<ProviderTestResult>(`/api/v1/providers/${providerName}/test`, {
      method: "POST",
    }),
  getProviderModels: (providerName: ProviderName = "antigravity") =>
    requestJson<ModelInfo[]>(`/api/v1/providers/${providerName}/models`),

  getAntigravityStatus: () =>
    requestJson<AntigravityStatusRead>("/api/v1/antigravity/status"),
  launchAntigravityLogin: () =>
    requestJson<AntigravityLoginResponse>("/api/v1/antigravity/login", {
      method: "POST",
    }),
  testAntigravityConnection: () =>
    requestJson<ProviderTestResult>("/api/v1/antigravity/test", {
      method: "POST",
    }),
  getAntigravityModels: () =>
    requestJson<ModelInfo[]>("/api/v1/antigravity/models"),
  getAntigravityUsage: () =>
    requestJson<AntigravityQuotaItem[]>("/api/v1/antigravity/usage"),

  listResearchProviders: () =>
    requestJson<ResearchProviderRead[]>("/api/v1/research-providers"),
  upsertResearchProvider: (payload: ResearchProviderUpsertPayload) =>
    requestJson<ResearchProviderRead>("/api/v1/research-providers", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getAgentConfigs: () => requestJson<AgentConfigRead[]>("/api/v1/agent-configs"),
  updateAgentConfigs: (configs: AgentConfigUpdateItem[]) =>
    requestJson<AgentConfigRead[]>("/api/v1/agent-configs", {
      method: "PUT",
      body: JSON.stringify({ configs }),
    }),

  getUsage: () => requestJson<UsageSummary>("/api/v1/usage"),

  getChatHistory: (projectId: string) =>
    requestJson<ChatMessage[]>(`/api/v1/projects/${projectId}/chat`),

  parseRequirements: (projectId: string, projectDocumentId: string) =>
    requestJson<ParsedRequirementsDraft>(
      `/api/v1/projects/${projectId}/parse-requirements`,
      {
        method: "POST",
        body: JSON.stringify({ project_document_id: projectDocumentId }),
      }
    ),
  listProfiles: () => requestJson<UniversityProfileRead[]>("/api/v1/profiles"),
  createProfile: (payload: UniversityProfileCreatePayload) =>
    requestJson<UniversityProfileRead>("/api/v1/profiles", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateProfile: (profileId: string, payload: Partial<UniversityProfileCreatePayload>) =>
    requestJson<UniversityProfileRead>(`/api/v1/profiles/${profileId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteProfile: (profileId: string) =>
    requestJson<void>(`/api/v1/profiles/${profileId}`, { method: "DELETE" }),
  attachProjectProfile: (projectId: string, universityProfileId: string | null) =>
    requestJson<Project>(`/api/v1/projects/${projectId}/profile`, {
      method: "PATCH",
      body: JSON.stringify({ university_profile_id: universityProfileId }),
    }),

  searchResearch: (projectId: string, payload: ResearchSearchRequest) =>
    requestJson<ResearchSearchResponse>(`/api/v1/projects/${projectId}/research/search`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  verifyDoi: (projectId: string, doi: string) =>
    requestJson<SourceCandidate>(`/api/v1/projects/${projectId}/sources/verify-doi`, {
      method: "POST",
      body: JSON.stringify({ doi }),
    }),
  listSources: (projectId: string) =>
    requestJson<ProjectSourceRead[]>(`/api/v1/projects/${projectId}/sources`),
  createSource: (projectId: string, payload: SourceCandidate & { user_notes?: string | null }) =>
    requestJson<ProjectSourceRead>(`/api/v1/projects/${projectId}/sources`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateSource: (projectId: string, sourceId: string, payload: { user_notes?: string | null }) =>
    requestJson<ProjectSourceRead>(`/api/v1/projects/${projectId}/sources/${sourceId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteSource: (projectId: string, sourceId: string) =>
    requestJson<void>(`/api/v1/projects/${projectId}/sources/${sourceId}`, {
      method: "DELETE",
    }),
  formatCitations: (projectId: string, style: string) =>
    requestJson<FormattedBibliographyResponse>(
      `/api/v1/projects/${projectId}/citations/format?style=${encodeURIComponent(style)}`
    ),

  listDrafts: (projectId: string) =>
    requestJson<WritingDraftSummary[]>(`/api/v1/projects/${projectId}/drafts`),
  createDraft: (
    projectId: string,
    payload: {
      title: string;
      writing_mode: WritingMode;
      citation_style: CitationStyle;
      max_revision_cycles: number;
    }
  ) =>
    requestJson<WritingDraftDetail>(`/api/v1/projects/${projectId}/drafts`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getDraft: (draftId: string) =>
    requestJson<WritingDraftDetail>(`/api/v1/drafts/${draftId}`),
  deleteDraft: (draftId: string) =>
    requestJson<void>(`/api/v1/drafts/${draftId}`, { method: "DELETE" }),
  generateOutline: (draftId: string) =>
    requestJson<WritingDraftDetail>(`/api/v1/drafts/${draftId}/outline/generate`, {
      method: "POST",
    }),
  updateOutline: (
    draftId: string,
    payload: {
      title?: string;
      citation_style?: CitationStyle;
      sections: Array<{
        id?: string | null;
        heading: string;
        level: number;
        instructions?: string | null;
        target_words?: number | null;
        mapped_source_ids: string[];
      }>;
    }
  ) =>
    requestJson<WritingDraftDetail>(`/api/v1/drafts/${draftId}/outline`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  updateSection: (
    sectionId: string,
    payload: { content_markdown: string; change_summary?: string }
  ) =>
    requestJson<DraftSectionRead>(`/api/v1/sections/${sectionId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  reviewSection: (sectionId: string) =>
    requestJson<SectionReviewResponse>(`/api/v1/sections/${sectionId}/review`, {
      method: "POST",
    }),
  listSectionVersions: (sectionId: string) =>
    requestJson<SectionVersionRead[]>(`/api/v1/sections/${sectionId}/versions`),
  restoreSectionVersion: (sectionId: string, versionId: string) =>
    requestJson<DraftSectionRead>(
      `/api/v1/sections/${sectionId}/versions/${versionId}/restore`,
      { method: "POST" }
    ),
  checkDraftCitations: (draftId: string) =>
    requestJson<DraftCitationCheckResponse>(`/api/v1/drafts/${draftId}/citation-check`),
  exportDocx: async (
    draftId: string,
    payload?: { citation_style?: CitationStyle | null; include_all_sources?: boolean }
  ): Promise<{ blob: Blob; filename: string }> => {
    const response = await fetch(`${API_BASE_URL}/api/v1/drafts/${draftId}/export/docx`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
    if (!response.ok) {
      let message = `DOCX export failed (${response.status})`;
      let code = `http_${response.status}`;
      try {
        const errBody = await response.json();
        if (typeof errBody?.detail === "string") message = errBody.detail;
        if (typeof errBody?.code === "string") code = errBody.code;
      } catch {
        // ignore
      }
      throw new ApiError(message, response.status, code);
    }
    const disp = response.headers.get("Content-Disposition") || "";
    const match = disp.match(/filename="([^"]+)"/);
    const filename = match ? match[1] : "ilearner_draft.docx";
    const blob = await response.blob();
    return { blob, filename };
  },

  // Verification & Diagnostics (Milestone 4)
  verifyDraft: (
    draftId: string,
    payload: {
      check_similarity: boolean;
      check_citations: boolean;
      check_claims: boolean;
      check_style: boolean;
      include_online_snippets: boolean;
    }
  ) =>
    requestJson<VerificationReportRead>(`/api/v1/drafts/${draftId}/verify`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listVerificationReports: (draftId: string) =>
    requestJson<VerificationReportSummary[]>(`/api/v1/drafts/${draftId}/verification-reports`),
  getVerificationReport: (reportId: string) =>
    requestJson<VerificationReportRead>(`/api/v1/verification-reports/${reportId}`),
  deleteVerificationReport: (reportId: string) =>
    requestJson<void>(`/api/v1/verification-reports/${reportId}`, { method: "DELETE" }),

  // Presentation Studio & PPTX Export (Milestone 4)
  listPresentations: (projectId: string) =>
    requestJson<PresentationSummary[]>(`/api/v1/projects/${projectId}/presentations`),
  generatePresentation: (
    projectId: string,
    payload: {
      draft_id?: string | null;
      title?: string | null;
      presentation_type: PresentationType;
      language?: "uk" | "en" | null;
      theme: PresentationTheme;
      content_density: ContentDensity;
      target_slide_count: number;
      include_speaker_notes: boolean;
      include_citations: boolean;
      include_tables_and_charts: boolean;
      custom_instructions?: string | null;
    }
  ) =>
    requestJson<PresentationDetail>(`/api/v1/projects/${projectId}/presentations/generate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  generatePresentationFromPaper: (
    projectId: string,
    payload: {
      draft_id: string;
      title?: string | null;
      presentation_type: PresentationType;
      language?: "uk" | "en" | null;
      theme: PresentationTheme;
      content_density: ContentDensity;
      target_slide_count: number;
      include_speaker_notes: boolean;
      include_citations: boolean;
      include_tables_and_charts: boolean;
      custom_instructions?: string | null;
    }
  ) =>
    requestJson<PresentationDetail>(
      `/api/v1/projects/${projectId}/presentations/generate-from-paper`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  getPresentation: (presentationId: string) =>
    requestJson<PresentationDetail>(`/api/v1/presentations/${presentationId}`),
  updatePresentation: (
    presentationId: string,
    payload: {
      title?: string;
      theme?: PresentationTheme;
      language?: "uk" | "en";
      content_density?: ContentDensity;
    }
  ) =>
    requestJson<PresentationDetail>(`/api/v1/presentations/${presentationId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deletePresentation: (presentationId: string) =>
    requestJson<void>(`/api/v1/presentations/${presentationId}`, { method: "DELETE" }),
  reorderSlides: (presentationId: string, slideIds: string[]) =>
    requestJson<PresentationDetail>(`/api/v1/presentations/${presentationId}/slides/reorder`, {
      method: "PUT",
      body: JSON.stringify({ slide_ids: slideIds }),
    }),
  createSlide: (
    presentationId: string,
    payload: {
      title: string;
      layout_type: SlideLayoutType;
      content: SlideContent;
      speaker_notes?: string;
      mapped_source_ids?: string[];
    }
  ) =>
    requestJson<PresentationSlideRead>(`/api/v1/presentations/${presentationId}/slides`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateSlide: (
    slideId: string,
    payload: {
      title?: string;
      layout_type?: SlideLayoutType;
      content?: SlideContent;
      speaker_notes?: string;
      mapped_source_ids?: string[];
    }
  ) =>
    requestJson<PresentationSlideRead>(`/api/v1/slides/${slideId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  regenerateSlide: (slideId: string, instruction: string) =>
    requestJson<PresentationSlideRead>(`/api/v1/slides/${slideId}/regenerate`, {
      method: "POST",
      body: JSON.stringify({ instruction }),
    }),
  deleteSlide: (slideId: string) =>
    requestJson<void>(`/api/v1/slides/${slideId}`, { method: "DELETE" }),
  exportPptx: async (presentationId: string): Promise<{ blob: Blob; filename: string }> => {
    const response = await fetch(
      `${API_BASE_URL}/api/v1/presentations/${presentationId}/export/pptx`,
      { method: "POST" }
    );
    if (!response.ok) {
      let message = `PPTX export failed (${response.status})`;
      let code = `http_${response.status}`;
      try {
        const errBody = await response.json();
        if (typeof errBody?.detail === "string") message = errBody.detail;
        if (typeof errBody?.code === "string") code = errBody.code;
      } catch {
        // ignore
      }
      throw new ApiError(message, response.status, code);
    }
    const disp = response.headers.get("Content-Disposition") || "";
    const match = disp.match(/filename="([^"]+)"/);
    const filename = match ? match[1] : "ilearner_presentation.pptx";
    const blob = await response.blob();
    return { blob, filename };
  },

  // System Diagnostics, Full Backup & Project Portability (Milestone 5)
  getSystemDiagnostics: () =>
    requestJson<SystemDiagnosticsResponse>("/api/v1/system/diagnostics"),
  downloadFullBackup: async (
    includeEncryptedKeys = false
  ): Promise<{ blob: Blob; filename: string }> => {
    const response = await fetch(
      `${API_BASE_URL}/api/v1/system/backup?include_encrypted_keys=${includeEncryptedKeys ? "true" : "false"}`,
      { method: "POST" }
    );
    if (!response.ok) {
      throw new ApiError(`Backup export failed (${response.status})`, response.status, `http_${response.status}`);
    }
    const disp = response.headers.get("Content-Disposition") || "";
    const match = disp.match(/filename="([^"]+)"/);
    const filename = match ? match[1] : "ilearner_backup.zip";
    return { blob: await response.blob(), filename };
  },
  restoreFullBackup: async (file: File): Promise<RestoreBackupResponse> => {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`${API_BASE_URL}/api/v1/system/restore`, {
      method: "POST",
      body: form,
    });
    if (!response.ok) {
      let message = `Restore failed (${response.status})`;
      let code = `http_${response.status}`;
      try {
        const errBody = await response.json();
        if (typeof errBody?.detail === "string") message = errBody.detail;
        if (typeof errBody?.code === "string") code = errBody.code;
      } catch {
        // ignore
      }
      throw new ApiError(message, response.status, code);
    }
    return (await response.json()) as RestoreBackupResponse;
  },
  exportProjectBundle: async (projectId: string): Promise<{ blob: Blob; filename: string }> => {
    const response = await fetch(`${API_BASE_URL}/api/v1/projects/${projectId}/export-bundle`, {
      method: "POST",
    });
    if (!response.ok) {
      throw new ApiError(`Project bundle export failed (${response.status})`, response.status, `http_${response.status}`);
    }
    const disp = response.headers.get("Content-Disposition") || "";
    const match = disp.match(/filename="([^"]+)"/);
    const filename = match ? match[1] : "project.ilearner.zip";
    return { blob: await response.blob(), filename };
  },
  importProjectBundle: async (file: File): Promise<Project> => {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`${API_BASE_URL}/api/v1/projects/import-bundle`, {
      method: "POST",
      body: form,
    });
    if (!response.ok) {
      let message = `Project import failed (${response.status})`;
      let code = `http_${response.status}`;
      try {
        const errBody = await response.json();
        if (typeof errBody?.detail === "string") message = errBody.detail;
        if (typeof errBody?.code === "string") code = errBody.code;
      } catch {
        // ignore
      }
      throw new ApiError(message, response.status, code);
    }
    return (await response.json()) as Project;
  },

  // Local Student Profile (Milestone 5.5)
  getUserProfile: () => requestJson<UserProfileRead>("/api/v1/profile"),
  updateUserProfile: (payload: UserProfileUpdatePayload) =>
    requestJson<UserProfileRead>("/api/v1/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
};
