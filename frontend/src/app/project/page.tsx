"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, Pencil } from "lucide-react";
import { useWorkspaceShell } from "@/components/layout/AppShell";
import { PresentationStudioTab } from "@/components/presentations/PresentationStudioTab";
import { ProjectDialog } from "@/components/projects/ProjectDialog";
import {
  AeroPresentationsIcon,
  AeroRequirementsIcon,
  AeroResearchIcon,
  AeroVerificationIcon,
  AeroWorkspaceIcon,
  AeroWritingIcon,
} from "@/components/ui/AeroIcons";
import { ModuleErrorBoundary } from "@/components/ui/ErrorBoundary";
import { Badge, Button, SegmentedTabs } from "@/components/ui/primitives";
import { VerificationTab } from "@/components/verification/VerificationTab";
import { ChatPanel } from "@/components/workspace/ChatPanel";
import { DocumentPanel } from "@/components/workspace/DocumentPanel";
import { RequirementsTab } from "@/components/workspace/RequirementsTab";
import { ResearchTab } from "@/components/workspace/ResearchTab";
import { WritingStudioTab } from "@/components/writing/WritingStudioTab";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type {
  AgentConfigRead,
  ChatMessage,
  ProjectDetail,
  ProjectDocument,
  ProjectSourceRead,
  UniversityProfileRead,
  VerificationIssue,
} from "@/types/api";

type WorkspaceSection =
  | "workspace"
  | "requirements"
  | "research"
  | "writing"
  | "verification"
  | "presentations";

function ProjectWorkspaceLoader() {
  const searchParams = useSearchParams();
  const projectId = (searchParams.get("id") || "").trim();
  const { t } = useI18n();

  if (!projectId) {
    return (
      <div className="p-8 max-w-xl space-y-3">
        <p className="text-sm text-[var(--status-danger)] font-medium">
          {t("workspace.notFound")}
        </p>
        <Link href="/">
          <Button variant="outline" size="sm">
            <ArrowLeft className="h-3.5 w-3.5" />
            {t("workspace.backToProjects")}
          </Button>
        </Link>
      </div>
    );
  }

  return <ProjectWorkspaceInner key={projectId} projectId={projectId} />;
}

export default function ProjectWorkspacePage() {
  return (
    <Suspense
      fallback={
        <div className="p-8 text-sm text-[var(--text-secondary)]">Loading workspace...</div>
      }
    >
      <ProjectWorkspaceLoader />
    </Suspense>
  );
}

function ProjectWorkspaceInner({ projectId }: { projectId: string }) {
  const { refreshProjects } = useWorkspaceShell();
  const { t } = useI18n();

  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [documents, setDocuments] = useState<ProjectDocument[]>([]);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [agentConfigs, setAgentConfigs] = useState<AgentConfigRead[]>([]);
  const [profiles, setProfiles] = useState<UniversityProfileRead[]>([]);
  const [sources, setSources] = useState<ProjectSourceRead[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [activeSection, setActiveSection] = useState<WorkspaceSection>("workspace");
  const [mobileTab, setMobileTab] = useState<"chat" | "docs">("chat");
  const [writingTarget, setWritingTarget] = useState<{
    key: number;
    draftId: string;
    sectionId: string | null;
    highlightText: string | null;
    autoRevisePrompt: string | null;
  } | null>(null);
  const [presentationTarget, setPresentationTarget] = useState<{
    key: number;
    draftId: string;
    openModal: boolean;
  } | null>(null);

  const loadWorkspace = useCallback(async () => {
    try {
      const [projDetail, docList, chatList, configs, profileList, sourceList] =
        await Promise.all([
          api.getProject(projectId),
          api.listDocuments(projectId),
          api.getChatHistory(projectId),
          api.getAgentConfigs(),
          api.listProfiles(),
          api.listSources(projectId),
        ]);
      setProject(projDetail);
      setDocuments(docList);
      setSelectedDocumentIds((prev) => {
        const docIdSet = new Set(docList.map((d) => d.id));
        const kept = prev.filter((id) => docIdSet.has(id));
        const newIds = docList.map((d) => d.id).filter((id) => !prev.includes(id));
        return prev.length === 0 ? docList.map((d) => d.id) : [...kept, ...newIds];
      });
      setMessages(chatList);
      setAgentConfigs(configs);
      setProfiles(profileList);
      setSources(sourceList);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load project workspace.");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    let active = true;
    async function init() {
      if (active) {
        await loadWorkspace();
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, [loadWorkspace]);

  const refreshDocumentsOnly = async () => {
    const docList = await api.listDocuments(projectId);
    setDocuments(docList);
    setSelectedDocumentIds((prev) => {
      const existing = new Set(prev);
      const validIds = docList.map((d) => d.id);
      return validIds.filter((id) => existing.has(id) || !documents.some((old) => old.id === id));
    });
    await refreshProjects();
  };

  const refreshMessagesOnly = async () => {
    const chatList = await api.getChatHistory(projectId);
    setMessages(chatList);
    await refreshProjects();
  };

  const refreshProfilesAndProject = async () => {
    const [projDetail, profileList] = await Promise.all([
      api.getProject(projectId),
      api.listProfiles(),
    ]);
    setProject(projDetail);
    setProfiles(profileList);
    await refreshProjects();
  };

  const refreshSourcesOnly = async () => {
    const sourceList = await api.listSources(projectId);
    setSources(sourceList);
    await refreshProjects();
  };

  const toggleDocumentSelection = (docId: string) => {
    setSelectedDocumentIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  if (loading) {
    return <div className="p-8 text-sm text-[var(--text-secondary)]">{t("workspace.loading")}</div>;
  }

  if (error || !project) {
    return (
      <div className="p-8 max-w-xl space-y-3">
        <p className="text-sm text-[var(--status-danger)] font-medium">
          {error || t("workspace.notFound")}
        </p>
        <Link href="/">
          <Button variant="outline" size="sm">
            <ArrowLeft className="h-3.5 w-3.5" />
            {t("workspace.backToProjects")}
          </Button>
        </Link>
      </div>
    );
  }

  const activeProfile =
    profiles.find((p) => p.id === project.university_profile_id) || null;
  const hasAiProvider = agentConfigs.some((c) => Boolean(c.effective_model_name));

  return (
    <div className="flex flex-col h-[calc(100vh-3.25rem)] min-h-0">
      {/* Frosted Aero Workspace Header */}
      <div className="px-4 py-2 border-b aero-chrome flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <Link href="/">
            <Button variant="ghost" size="icon" aria-label={t("workspace.backToProjectsAria")}>
              <ArrowLeft className="h-4 w-4" />
            </Button>
          </Link>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-base font-semibold text-[var(--text-primary)] truncate">
                {project.title}
              </h1>
              <Badge variant="accent">
                {t(`common.modes.${project.academic_mode}`)}
              </Badge>
              <Badge variant="neutral" className="uppercase">
                {project.language}
              </Badge>
              {activeProfile ? (
                <Badge variant="success" title={t("workspace.attachedProfileTooltip")}>
                  {activeProfile.name}
                </Badge>
              ) : null}
            </div>
            {project.description ? (
              <p className="text-xs text-[var(--text-muted)] truncate">{project.description}</p>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Primary Section Tabs */}
          <SegmentedTabs<WorkspaceSection>
            activeId={activeSection}
            onChange={setActiveSection}
            items={[
              {
                id: "workspace",
                label: t("workspace.tabs.workspace"),
                icon: <AeroWorkspaceIcon className="h-3.5 w-3.5" />,
              },
              {
                id: "requirements",
                label: t("workspace.tabs.requirements"),
                icon: <AeroRequirementsIcon className="h-3.5 w-3.5" />,
              },
              {
                id: "research",
                label: t("workspace.tabs.research", { count: sources.length }),
                icon: <AeroResearchIcon className="h-3.5 w-3.5" />,
              },
              {
                id: "writing",
                label: t("workspace.tabs.writing"),
                icon: <AeroWritingIcon className="h-3.5 w-3.5" />,
              },
              {
                id: "verification",
                label: t("workspace.tabs.verification"),
                icon: <AeroVerificationIcon className="h-3.5 w-3.5" />,
              },
              {
                id: "presentations",
                label: t("workspace.tabs.presentations"),
                icon: <AeroPresentationsIcon className="h-3.5 w-3.5" />,
              },
            ]}
          />

          {activeSection === "workspace" ? (
            <div className="flex lg:hidden rounded-[var(--radius-control)] border border-[var(--border-subtle)] overflow-hidden">
              <button
                type="button"
                onClick={() => setMobileTab("docs")}
                className={cn(
                  "px-2.5 py-1 text-xs font-medium",
                  mobileTab === "docs"
                    ? "bg-[var(--accent-primary)] text-white"
                    : "bg-[var(--surface-panel)] text-[var(--text-secondary)]"
                )}
              >
                {t("workspace.mobileDocs", { count: documents.length })}
              </button>
              <button
                type="button"
                onClick={() => setMobileTab("chat")}
                className={cn(
                  "px-2.5 py-1 text-xs font-medium",
                  mobileTab === "chat"
                    ? "bg-[var(--accent-primary)] text-white"
                    : "bg-[var(--surface-panel)] text-[var(--text-secondary)]"
                )}
              >
                {t("workspace.mobileChat")}
              </button>
            </div>
          ) : null}

          <Button variant="outline" size="sm" onClick={() => setEditOpen(true)}>
            <Pencil className="h-3.5 w-3.5" />
            {t("workspace.edit")}
          </Button>
        </div>
      </div>

      {/* Main Content Area wrapped in ModuleErrorBoundary */}
      <div className="flex-1 min-h-0">
        <ModuleErrorBoundary resetKey={`${projectId}:${activeSection}`}>
          {activeSection === "workspace" ? (
            <div className="h-full min-h-0 grid grid-cols-1 lg:grid-cols-12">
              <div
                className={cn(
                  "lg:col-span-4 lg:block border-r aero-glass-panel min-h-0",
                  mobileTab === "docs" ? "block h-full" : "hidden"
                )}
              >
                <DocumentPanel
                  projectId={projectId}
                  documents={documents}
                  selectedDocumentIds={selectedDocumentIds}
                  onToggleDocument={toggleDocumentSelection}
                  onDocumentsChanged={refreshDocumentsOnly}
                />
              </div>

              <div
                className={cn(
                  "lg:col-span-8 lg:block bg-[var(--surface-window)] min-h-0",
                  mobileTab === "chat" ? "block h-full" : "hidden"
                )}
              >
                <ChatPanel
                  projectId={projectId}
                  messages={messages}
                  documents={documents}
                  selectedDocumentIds={selectedDocumentIds}
                  agentConfigs={agentConfigs}
                  onMessagesUpdated={refreshMessagesOnly}
                />
              </div>
            </div>
          ) : activeSection === "requirements" ? (
            <RequirementsTab
              projectId={projectId}
              documents={documents}
              profiles={profiles}
              activeProfileId={project.university_profile_id}
              hasAiProvider={hasAiProvider}
              onDocumentsChanged={refreshDocumentsOnly}
              onProfilesChanged={refreshProfilesAndProject}
            />
          ) : activeSection === "research" ? (
            <ResearchTab
              projectId={projectId}
              activeProfile={activeProfile}
              sources={sources}
              onSourcesChanged={refreshSourcesOnly}
            />
          ) : activeSection === "writing" ? (
            <WritingStudioTab
              key={writingTarget ? `wt-${writingTarget.key}` : "wt-default"}
              projectId={projectId}
              projectTitle={project.title}
              activeProfile={activeProfile}
              sources={sources}
              initialDraftId={writingTarget?.draftId}
              initialSectionId={writingTarget?.sectionId}
              highlightText={writingTarget?.highlightText}
              initialReviseGuidance={writingTarget?.autoRevisePrompt}
              onClearDiagnostic={() => setWritingTarget(null)}
              onGeneratePresentation={(draftId) => {
                setPresentationTarget({
                  key: Date.now(),
                  draftId,
                  openModal: true,
                });
                setActiveSection("presentations");
              }}
            />
          ) : activeSection === "verification" ? (
            <VerificationTab
              projectId={projectId}
              onOpenInEditor={(draftId, sectionId, highlightText) => {
                setWritingTarget({
                  key: Date.now(),
                  draftId,
                  sectionId,
                  highlightText,
                  autoRevisePrompt: null,
                });
                setActiveSection("writing");
              }}
              onSendToPerformer={(draftId, sectionId, issues: VerificationIssue[]) => {
                const instructions = issues
                  .map(
                    (i, idx) =>
                      `${idx + 1}. [${i.layer}] ${i.description}${
                        i.quoted_span ? ` (Span: "${i.quoted_span}")` : ""
                      } -> Fix: ${i.suggested_action}`
                  )
                  .join("\n");
                setWritingTarget({
                  key: Date.now(),
                  draftId,
                  sectionId,
                  highlightText: issues[0]?.quoted_span || null,
                  autoRevisePrompt: instructions,
                });
                setActiveSection("writing");
              }}
            />
          ) : (
            <PresentationStudioTab
              key={presentationTarget ? `pt-${presentationTarget.key}` : "pt-default"}
              projectId={projectId}
              projectTitle={project.title}
              projectLanguage={project.language}
              sources={sources}
              hasAiProvider={hasAiProvider}
              initialDraftId={presentationTarget?.draftId}
              initialOpenAiModal={presentationTarget?.openModal}
              onClearTarget={() => setPresentationTarget(null)}
            />
          )}
        </ModuleErrorBoundary>
      </div>

      <ProjectDialog
        open={editOpen}
        onClose={() => setEditOpen(false)}
        project={project}
        onSaved={async () => {
          await loadWorkspace();
          await refreshProjects();
        }}
      />
    </div>
  );
}
