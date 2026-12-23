"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Activity,
  BookMarked,
  Check,
  CheckCircle2,
  Download,
  ExternalLink,
  Globe,
  HardDrive,
  Loader2,
  LogIn,
  Monitor,
  Moon,
  Palette,
  RefreshCw,
  RotateCcw,
  Save,
  Shield,
  Sliders,
  Sparkles,
  Sun,
  Upload,
  User,
  XCircle,
} from "lucide-react";
import { useWorkspaceShell } from "@/components/layout/AppShell";
import { AeroBackupIcon, AeroSettingsIcon } from "@/components/ui/AeroIcons";
import {
  Badge,
  Button,
  Card,
  Input,
  SegmentedTabs,
  Select,
  ShimmerProgressBar,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/ToastProvider";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { type AccentColor, type ColorMode, useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import type {
  AgentConfigRead,
  AgentRole,
  AntigravityStatusRead,
  AvatarColorOption,
  CitationStyle,
  ModelInfo,
  ProviderName,
  ProviderTestResult,
  ResearchProviderName,
  ResearchProviderRead,
  SystemDiagnosticsResponse,
  UsageSummary,
  UserProfileUpdatePayload,
} from "@/types/api";

interface RoleDraft {
  providerName: ProviderName;
  modelName: string;
  temperature: number;
}

interface ResearchDraft {
  apiKey: string;
  contactEmail: string;
  isActive: boolean;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

type HubSection = "customization" | "ai-research" | "account" | "data-general";

const ACCENT_SWATCHES: Array<{ id: AccentColor; gradient: string }> = [
  { id: "aqua", gradient: "linear-gradient(180deg, #56b9ff 0%, #0b63c5 100%)" },
  { id: "emerald", gradient: "linear-gradient(180deg, #73e88c 0%, #12842c 100%)" },
  { id: "cyan", gradient: "linear-gradient(180deg, #67e3f7 0%, #067391 100%)" },
  { id: "violet", gradient: "linear-gradient(180deg, #b392ff 0%, #582db3 100%)" },
  { id: "amber", gradient: "linear-gradient(180deg, #ffd064 0%, #b86000 100%)" },
  { id: "coral", gradient: "linear-gradient(180deg, #ff8a99 0%, #b51f33 100%)" },
];

export default function AISettingsPage() {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-[var(--text-secondary)]">Loading settings...</div>}>
      <AISettingsPageInner />
    </Suspense>
  );
}

function AISettingsPageInner() {
  const searchParams = useSearchParams();
  const initialSectionParam = searchParams.get("section");
  const initialSection: HubSection =
    initialSectionParam === "ai-research" ||
    initialSectionParam === "account" ||
    initialSectionParam === "data-general" ||
    initialSectionParam === "customization"
      ? initialSectionParam
      : "customization";

  const { locale, setLocale, t } = useI18n();
  const { theme, mode, resolvedMode, accent, reducedMotion, setTheme, setMode, setAccent, setReducedMotion } =
    useTheme();
  const { pushToast } = useToast();
  const { projects, refreshProjects, refreshUserProfile } = useWorkspaceShell();
  const [activeSection, setActiveSection] = useState<HubSection>(initialSection);
  const [aiSubTab, setAiSubTab] = useState<"ai" | "research">("ai");
  const [diagnostics, setDiagnostics] = useState<SystemDiagnosticsResponse | null>(null);
  const [profileForm, setProfileForm] = useState<UserProfileUpdatePayload>({
    display_name: "",
    institution: "",
    faculty_group: "",
    default_academic_language: "uk",
    default_citation_style: "dstu-8302-2015",
    avatar_initials: "",
    avatar_color: "aqua",
  });
  const [savingProfile, setSavingProfile] = useState(false);
  const [includeKeysInBackup, setIncludeKeysInBackup] = useState(false);
  const [downloadingBackup, setDownloadingBackup] = useState(false);
  const [restoringBackup, setRestoringBackup] = useState(false);
  const [bundleProjectId, setBundleProjectId] = useState("");
  const [exportingProjectBundle, setExportingProjectBundle] = useState(false);
  const [importingProjectBundle, setImportingProjectBundle] = useState(false);
  const restoreInputRef = useRef<HTMLInputElement | null>(null);
  const importProjectInputRef = useRef<HTMLInputElement | null>(null);
  const [agStatus, setAgStatus] = useState<AntigravityStatusRead | null>(null);
  const [agModels, setAgModels] = useState<ModelInfo[]>([]);
  const [refreshingAg, setRefreshingAg] = useState(false);
  const [launchingLogin, setLaunchingLogin] = useState(false);
  const [agentConfigs, setAgentConfigs] = useState<AgentConfigRead[]>([]);
  const [roleDrafts, setRoleDrafts] = useState<Record<string, RoleDraft>>({});
  const [usage, setUsage] = useState<UsageSummary | null>(null);

  const [researchProviders, setResearchProviders] = useState<ResearchProviderRead[]>([]);
  const [researchDrafts, setResearchDrafts] = useState<Record<string, ResearchDraft>>({});
  const [savingResearch, setSavingResearch] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [testingAg, setTestingAg] = useState(false);
  const [agTestResult, setAgTestResult] = useState<ProviderTestResult | null>(null);
  const [savingRoles, setSavingRoles] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [statusData, modelList, configs, usageSummary, researchList, diagSummary, userProf] =
        await Promise.all([
          api.getAntigravityStatus().catch(() => null),
          api.getAntigravityModels().catch(() => [] as ModelInfo[]),
          api.getAgentConfigs(),
          api.getUsage(),
          api.listResearchProviders(),
          api.getSystemDiagnostics(),
          api.getUserProfile(),
        ]);
      setAgStatus(statusData);
      setAgModels(modelList);
      setAgentConfigs(configs);
      setUsage(usageSummary);
      setResearchProviders(researchList);
      setDiagnostics(diagSummary);
      setProfileForm({
        display_name: userProf.display_name || "",
        institution: userProf.institution || "",
        faculty_group: userProf.faculty_group || "",
        default_academic_language: userProf.default_academic_language,
        default_citation_style: userProf.default_citation_style,
        avatar_initials: userProf.avatar_initials || "",
        avatar_color: userProf.avatar_color,
      });

      const resDrafts: Record<string, ResearchDraft> = {};
      for (const rp of researchList) {
        resDrafts[rp.provider_name] = {
          apiKey: "",
          contactEmail: rp.contact_email || "",
          isActive: rp.is_active,
        };
      }
      setResearchDrafts(resDrafts);

      const rDrafts: Record<string, RoleDraft> = {};
      for (const cfg of configs) {
        const chosenModel =
          cfg.model_name ||
          cfg.effective_model_name ||
          modelList[0]?.id ||
          "gemini-4-hydrogen-low";
        rDrafts[cfg.agent_role] = {
          providerName: "antigravity",
          modelName: chosenModel,
          temperature: cfg.temperature ?? 0.7,
        };
      }
      setRoleDrafts(rDrafts);
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("settings.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    let active = true;
    async function init() {
      if (active) {
        await loadAll();
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, [loadAll]);

  const handleRefreshAntigravity = async () => {
    setRefreshingAg(true);
    setErrorMessage(null);
    try {
      const [statusData, modelList] = await Promise.all([
        api.getAntigravityStatus(),
        api.getAntigravityModels().catch(() => agModels),
      ]);
      setAgStatus(statusData);
      setAgModels(modelList);
      setStatusMessage(statusData.message);
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("settings.loadFailed"));
    } finally {
      setRefreshingAg(false);
    }
  };

  const handleLaunchAntigravityLogin = async () => {
    setLaunchingLogin(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const res = await api.launchAntigravityLogin();
      if (res.started) {
        setStatusMessage(res.message);
      } else {
        setErrorMessage(res.message);
      }
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("settings.agLoginFailed"));
    } finally {
      setLaunchingLogin(false);
    }
  };

  const handleTestAntigravity = async () => {
    setTestingAg(true);
    setErrorMessage(null);
    try {
      const result = await api.testAntigravityConnection();
      setAgTestResult(result);
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("settings.connectionTestFailed"));
    } finally {
      setTestingAg(false);
    }
  };

  const handleSaveRoles = async () => {
    setSavingRoles(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const payload = (Object.keys(roleDrafts) as AgentRole[]).map((role) => ({
        agent_role: role,
        provider_name: roleDrafts[role].providerName,
        model_name: roleDrafts[role].modelName,
        temperature: roleDrafts[role].temperature,
        max_tokens: null,
      }));
      await api.updateAgentConfigs(payload);
      setStatusMessage(t("settings.assignmentsUpdated"));
      await loadAll();
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("settings.assignmentsFailed"));
    } finally {
      setSavingRoles(false);
    }
  };

  const handleSaveResearchProvider = async (providerName: ResearchProviderName) => {
    const draft = researchDrafts[providerName];
    if (!draft) return;
    setSavingResearch(providerName);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      await api.upsertResearchProvider({
        provider_name: providerName,
        api_key: draft.apiKey.trim() || null,
        contact_email: draft.contactEmail.trim() || null,
        is_active: draft.isActive,
      });
      setStatusMessage(t("settings.researchSaved", { provider: providerName }));
      await loadAll();
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("settings.researchSaveFailed"));
    } finally {
      setSavingResearch(null);
    }
  };

  const handleDownloadFullBackup = async () => {
    setDownloadingBackup(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const { blob, filename } = await api.downloadFullBackup(includeKeysInBackup);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      const msg = t("settings.backupDownloaded", { filename });
      setStatusMessage(msg);
      pushToast(msg, "success");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : t("settings.backupFailed");
      setErrorMessage(msg);
      pushToast(msg, "error");
    } finally {
      setDownloadingBackup(false);
    }
  };

  const handleRestoreBackupFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (!window.confirm(t("settings.restoreBackupConfirm", { filename: file.name }))) {
      return;
    }
    setRestoringBackup(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const res = await api.restoreFullBackup(file);
      await Promise.all([loadAll(), refreshProjects()]);
      const msg = t("settings.backupRestored", {
        files: res.restored_files_count,
        snapshot: res.safety_snapshot_filename,
      });
      setStatusMessage(msg);
      pushToast(msg, "success");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : t("settings.backupFailed");
      setErrorMessage(msg);
      pushToast(msg, "error");
    } finally {
      setRestoringBackup(false);
    }
  };

  const effectiveBundleProjectId = bundleProjectId || projects[0]?.id || "";

  const handleExportProjectBundle = async () => {
    if (!effectiveBundleProjectId) return;
    setExportingProjectBundle(true);
    setErrorMessage(null);
    try {
      const { blob, filename } = await api.exportProjectBundle(effectiveBundleProjectId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      const msg = t("projectsHome.bundleExported", { filename });
      setStatusMessage(msg);
      pushToast(msg, "success");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : t("projectsHome.bundleFailed");
      setErrorMessage(msg);
      pushToast(msg, "error");
    } finally {
      setExportingProjectBundle(false);
    }
  };

  const handleImportProjectBundleFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setImportingProjectBundle(true);
    setErrorMessage(null);
    try {
      const imported = await api.importProjectBundle(file);
      await Promise.all([loadAll(), refreshProjects()]);
      const msg = t("projectsHome.bundleImported", { title: imported.title });
      setStatusMessage(msg);
      pushToast(msg, "success");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : t("projectsHome.bundleFailed");
      setErrorMessage(msg);
      pushToast(msg, "error");
    } finally {
      setImportingProjectBundle(false);
    }
  };

  const handleSaveUserProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const saved = await api.updateUserProfile(profileForm);
      setProfileForm({
        display_name: saved.display_name,
        institution: saved.institution,
        faculty_group: saved.faculty_group,
        default_academic_language: saved.default_academic_language,
        default_citation_style: saved.default_citation_style,
        avatar_initials: saved.avatar_initials,
        avatar_color: saved.avatar_color,
      });
      await refreshUserProfile();
      const msg = t("settings.profile.profileSaved");
      setStatusMessage(msg);
      pushToast(msg, "success");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : t("settings.profile.profileSaveFailed");
      setErrorMessage(msg);
      pushToast(msg, "error");
    } finally {
      setSavingProfile(false);
    }
  };

  if (loading) {
    return <div className="p-8 text-sm text-[var(--text-secondary)]">{t("settings.loading")}</div>;
  }

  const hubNavItems: Array<{ id: HubSection; label: string; icon: React.ReactNode }> = [
    {
      id: "customization",
      label: t("settings.sections.customization"),
      icon: <Palette className="h-4 w-4 shrink-0" />,
    },
    {
      id: "ai-research",
      label: t("settings.sections.aiResearch"),
      icon: <Sparkles className="h-4 w-4 shrink-0" />,
    },
    {
      id: "account",
      label: t("settings.sections.accountProfile"),
      icon: <User className="h-4 w-4 shrink-0" />,
    },
    {
      id: "data-general",
      label: t("settings.sections.dataGeneral"),
      icon: <AeroBackupIcon className="h-4 w-4 shrink-0" />,
    },
  ];

  return (
    <div className="p-6 max-w-6xl w-full mx-auto space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="h-10 w-10 rounded-[var(--radius-control)] aero-glass-panel border flex items-center justify-center shrink-0">
            <AeroSettingsIcon className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-[var(--text-primary)]">
              {t("settings.title")}
            </h1>
            <p className="mt-0.5 text-sm text-[var(--text-secondary)]">
              {t("settings.subtitle")}
            </p>
          </div>
        </div>
      </div>

      {statusMessage ? (
        <div className="rounded-[var(--radius-control)] border border-[var(--status-success-border)] bg-[var(--status-success-bg)] px-4 py-2.5 text-sm text-[var(--status-success)]">
          {statusMessage}
        </div>
      ) : null}

      {errorMessage ? (
        <div className="rounded-[var(--radius-control)] border border-[var(--status-danger-border)] bg-[var(--status-danger-bg)] px-4 py-2.5 text-sm text-[var(--status-danger)]">
          {errorMessage}
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left Settings Hub Sub-Navigation */}
        <aside className="lg:col-span-3 aero-glass-panel border rounded-[var(--radius-panel)] p-2 space-y-1">
          {hubNavItems.map((item) => {
            const active = activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveSection(item.id)}
                className={cn(
                  "w-full flex items-center gap-2.5 px-3 py-2.5 text-xs font-medium rounded-[var(--radius-control)] cursor-pointer transition-colors text-left",
                  active
                    ? "aqua-segmented-active"
                    : "text-[var(--text-secondary)] hover:bg-[var(--surface-glass-hover)] hover:text-[var(--text-primary)]"
                )}
              >
                {item.icon}
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </aside>

        {/* Right Content Stage */}
        <div className="lg:col-span-9 space-y-5">
          {activeSection === "customization" ? (
            <div className="space-y-5">
              {/* Theme Style Selector (Frutiger Aero | Clean) */}
              <Card className="p-5 space-y-3">
                <div>
                  <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                    {t("settings.customization.themeStyleTitle")}
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    {t("settings.customization.themeStyleDesc")}
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {(
                    [
                      {
                        id: "frutiger-aero",
                        title: t("settings.customization.aeroTitle"),
                        desc: t("settings.customization.aeroDesc"),
                        swatch:
                          "linear-gradient(135deg, #d7f0ff 0%, #56b9ff 45%, #37c954 100%)",
                      },
                      {
                        id: "clean",
                        title: t("settings.customization.cleanTitle"),
                        desc: t("settings.customization.cleanDesc"),
                        swatch:
                          "linear-gradient(135deg, #f8fafc 0%, #e2e8f0 60%, #2563eb 100%)",
                      },
                    ] as const
                  ).map((opt) => {
                    const selected = theme === opt.id;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setTheme(opt.id)}
                        className={cn(
                          "p-3.5 rounded-[var(--radius-panel)] border text-left transition-all cursor-pointer space-y-2",
                          selected
                            ? "border-[var(--accent-primary)] ring-2 ring-[var(--accent-glow)] bg-[var(--surface-panel)]"
                            : "border-[var(--border-subtle)] bg-[var(--surface-window)] hover:border-[var(--border-strong)]"
                        )}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-sm font-semibold text-[var(--text-primary)]">
                            {opt.title}
                          </span>
                          <span
                            className="h-5 w-10 rounded-full border border-[var(--border-subtle)]"
                            style={{ background: opt.swatch }}
                          />
                        </div>
                        <p className="text-xs text-[var(--text-secondary)]">{opt.desc}</p>
                      </button>
                    );
                  })}
                </div>
              </Card>

              {/* Color Mode Selector (Light | Dark | System) */}
              <Card className="p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                      {t("settings.customization.colorModeTitle")}
                    </h2>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                      {t("settings.customization.colorModeDesc")}
                    </p>
                  </div>

                  <SegmentedTabs<ColorMode>
                    activeId={mode}
                    onChange={setMode}
                    items={[
                      {
                        id: "light",
                        label: t("settings.customization.modes.light"),
                        icon: <Sun className="h-3.5 w-3.5" />,
                      },
                      {
                        id: "dark",
                        label: t("settings.customization.modes.dark"),
                        icon: <Moon className="h-3.5 w-3.5" />,
                      },
                      {
                        id: "system",
                        label: t("settings.customization.modes.system"),
                        icon: <Monitor className="h-3.5 w-3.5" />,
                      },
                    ]}
                  />
                </div>
                <p className="text-[11px] text-[var(--text-muted)]">
                  Active DOM state:{" "}
                  <code className="font-mono">
                    data-theme=&quot;{theme}&quot; data-mode=&quot;{resolvedMode}&quot;
                    data-accent=&quot;{accent}&quot;
                  </code>
                </p>
              </Card>

              {/* Accent Color Swatches (6 curated options) */}
              <Card className="p-5 space-y-3">
                <div>
                  <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                    {t("settings.customization.accentTitle")}
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    {t("settings.customization.accentDesc")}
                  </p>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                  {ACCENT_SWATCHES.map((sw) => {
                    const active = accent === sw.id;
                    return (
                      <button
                        key={sw.id}
                        type="button"
                        onClick={() => setAccent(sw.id)}
                        className={cn(
                          "p-2.5 rounded-[var(--radius-control)] border flex items-center gap-2.5 cursor-pointer transition-all text-left",
                          active
                            ? "border-[var(--accent-primary)] ring-2 ring-[var(--accent-glow)] bg-[var(--surface-panel)]"
                            : "border-[var(--border-subtle)] bg-[var(--surface-window)] hover:border-[var(--border-strong)]"
                        )}
                      >
                        <span
                          className="h-6 w-6 rounded-full flex items-center justify-center text-white shrink-0 border border-white/50 shadow-[var(--shadow-subtle)]"
                          style={{ background: sw.gradient }}
                        >
                          {active ? <Check className="h-3.5 w-3.5" /> : null}
                        </span>
                        <span className="text-xs font-medium text-[var(--text-primary)]">
                          {t(`settings.customization.accents.${sw.id}`)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </Card>

              {/* Motion Toggle + Live Preview */}
              <Card className="p-5 space-y-4">
                <div className="space-y-2">
                  <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                    {t("settings.customization.motionTitle")}
                  </h2>
                  <label className="inline-flex items-center gap-2 text-xs text-[var(--text-secondary)] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={reducedMotion}
                      onChange={(e) => setReducedMotion(e.target.checked)}
                      className="h-4 w-4 accent-[var(--accent-primary)]"
                    />
                    <span>{t("settings.customization.reducedMotionLabel")}</span>
                  </label>
                </div>

                <div className="pt-3 border-t border-[var(--border-subtle)] space-y-2.5">
                  <p className="text-xs font-medium text-[var(--text-secondary)]">
                    {t("settings.customization.previewTitle")}
                  </p>
                  <div className="flex flex-wrap items-center gap-3">
                    <Button size="sm">{t("settings.customization.previewBtn")}</Button>
                    <Badge variant="accent">{t("settings.customization.previewBadge")}</Badge>
                    <Badge variant="success">{t("common.active")}</Badge>
                  </div>
                  <div className="space-y-1 max-w-md">
                    <div className="flex justify-between text-[11px] text-[var(--text-muted)]">
                      <span>{t("settings.customization.previewProgress")}</span>
                      <span>72%</span>
                    </div>
                    <ShimmerProgressBar value={72} />
                  </div>
                </div>
              </Card>
            </div>
          ) : activeSection === "ai-research" ? (
            <div className="space-y-5">
              <div className="flex justify-between items-center flex-wrap gap-2">
                <SegmentedTabs<"ai" | "research">
                  activeId={aiSubTab}
                  onChange={setAiSubTab}
                  items={[
                    {
                      id: "ai",
                      label: t("settings.aiProvidersTab"),
                      icon: <Sparkles className="h-3.5 w-3.5" />,
                    },
                    {
                      id: "research",
                      label: t("settings.researchApisTab"),
                      icon: <BookMarked className="h-3.5 w-3.5" />,
                    },
                  ]}
                />
              </div>

              {aiSubTab === "ai" ? (
                <>
          {/* Antigravity Cloud Wrapper Card (Zero API Keys) */}
          <Card className="p-5 bg-[var(--surface-panel)] border-[var(--border-strong)] space-y-5">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
              <div className="lg:col-span-7 space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Sparkles className="h-4 w-4 text-[var(--accent-primary)]" />
                  <h2 className="text-base font-semibold text-[var(--text-primary)]">
                    {t("settings.quickConnectTitle")}
                  </h2>
                  <Badge
                    variant={
                      agStatus?.signed_in
                        ? "success"
                        : agStatus?.installed
                        ? "warning"
                        : "danger"
                    }
                  >
                    {agStatus?.signed_in
                      ? t("settings.agStatusConnected")
                      : agStatus?.installed
                      ? t("settings.agStatusSignInRequired")
                      : t("settings.agStatusNotInstalled")}
                  </Badge>
                </div>

                <p className="text-xs text-[var(--text-secondary)]">
                  {t("settings.quickConnectDesc")}
                </p>

                {agStatus ? (
                  <div className="text-[11px] text-[var(--text-muted)] space-y-0.5 font-mono">
                    {agStatus.version ? (
                      <p>
                        {t("settings.agVersionLabel")} {agStatus.version}
                      </p>
                    ) : null}
                    {agStatus.executable_path ? (
                      <p className="truncate" title={agStatus.executable_path}>
                        {t("settings.agPathLabel")} {agStatus.executable_path}
                      </p>
                    ) : null}
                  </div>
                ) : null}

                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <Button
                    onClick={() => void handleLaunchAntigravityLogin()}
                    disabled={launchingLogin || !agStatus?.installed}
                    size="sm"
                  >
                    {launchingLogin ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <LogIn className="h-3.5 w-3.5" />
                    )}
                    {launchingLogin ? t("settings.connecting") : t("settings.agSignInBtn")}
                  </Button>

                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void handleRefreshAntigravity()}
                    disabled={refreshingAg}
                  >
                    {refreshingAg ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <RefreshCw className="h-3.5 w-3.5" />
                    )}
                    {t("settings.agRefreshStatus")}
                  </Button>

                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void handleTestAntigravity()}
                    disabled={testingAg || !agStatus?.installed}
                  >
                    {testingAg ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Shield className="h-3.5 w-3.5" />
                    )}
                    {t("settings.agTestPingBtn")}
                  </Button>
                </div>

                {agTestResult ? (
                  <div
                    className={cn(
                      "rounded-[var(--radius-control)] border px-3 py-2 text-xs flex items-start gap-2",
                      agTestResult.ok
                        ? "bg-[var(--status-success-bg)] border-[var(--status-success-border)] text-[var(--status-success)]"
                        : "bg-[var(--status-danger-bg)] border-[var(--status-danger-border)] text-[var(--status-danger)]"
                    )}
                  >
                    {agTestResult.ok ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
                    ) : (
                      <XCircle className="h-4 w-4 shrink-0 mt-0.5" />
                    )}
                    <span>{agTestResult.message}</span>
                  </div>
                ) : null}
              </div>

              {/* Zero-Key Architecture Summary */}
              <div className="lg:col-span-5 rounded-[var(--radius-panel)] border border-[var(--border-subtle)] bg-[var(--surface-window)] p-4 space-y-3">
                <span className="text-xs font-semibold text-[var(--text-primary)] block">
                  {t("settings.geminiCardTitle")}
                </span>
                <ol className="space-y-1.5 text-xs text-[var(--text-secondary)]">
                  <li className="flex items-center gap-2">
                    <span className="h-5 w-5 rounded-full bg-[var(--accent-glow)] text-[var(--accent-primary)] font-semibold flex items-center justify-center text-[11px] shrink-0">
                      1
                    </span>
                    {t("settings.geminiStep1")}
                  </li>
                  <li className="flex items-center gap-2">
                    <span className="h-5 w-5 rounded-full bg-[var(--accent-glow)] text-[var(--accent-primary)] font-semibold flex items-center justify-center text-[11px] shrink-0">
                      2
                    </span>
                    {t("settings.geminiStep2")}
                  </li>
                  <li className="flex items-center gap-2">
                    <span className="h-5 w-5 rounded-full bg-[var(--accent-glow)] text-[var(--accent-primary)] font-semibold flex items-center justify-center text-[11px] shrink-0">
                      3
                    </span>
                    {t("settings.geminiStep3")}
                  </li>
                </ol>
              </div>
            </div>

            {/* Live Antigravity Quota */}
            <div className="pt-4 border-t border-[var(--border-subtle)] space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--text-secondary)]">
                  {t("settings.agQuotaTitle")}
                </h3>
                <span className="text-[11px] text-[var(--text-muted)]">
                  {t("settings.agZeroKeysNote")}
                </span>
              </div>
              {agStatus?.quota && agStatus.quota.length > 0 ? (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {agStatus.quota.map((q, idx) => (
                    <div
                      key={`${q.group}-${q.window}-${idx}`}
                      className="rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-window)] p-3 space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="font-medium text-[var(--text-primary)] truncate">
                          {q.group}
                        </span>
                        <span className="font-mono text-[11px] font-semibold text-[var(--accent-primary)] shrink-0">
                          {q.remaining_percent ?? 0}%
                        </span>
                      </div>
                      <p className="text-[11px] text-[var(--text-muted)] truncate">
                        {q.window}
                        {q.reset_info ? ` · ${q.reset_info}` : ""}
                      </p>
                      <ShimmerProgressBar value={q.remaining_percent ?? 0} />
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-[var(--text-muted)]">
                  {t("settings.agQuotaEmpty")}
                </p>
              )}
            </div>
          </Card>

          {/* Usage Card */}
          {usage ? (
            <Card className="p-5 bg-[var(--surface-panel)]">
              <div className="flex items-center justify-between flex-wrap gap-3">
                <div className="flex items-center gap-2">
                  <Activity className="h-4 w-4 text-[var(--accent-primary)]" />
                  <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                    {t("settings.usageTitle")}
                  </h2>
                </div>
                <div className="flex flex-wrap items-center gap-4 text-xs text-[var(--text-secondary)]">
                  <span>
                    {t("settings.responses")}{" "}
                    <strong className="text-[var(--text-primary)]">{usage.total_messages}</strong>
                  </span>
                  <span>
                    {t("settings.promptTokens")}{" "}
                    <strong className="text-[var(--text-primary)]">
                      {usage.total_prompt_tokens.toLocaleString()}
                    </strong>
                  </span>
                  <span>
                    {t("settings.completionTokens")}{" "}
                    <strong className="text-[var(--text-primary)]">
                      {usage.total_completion_tokens.toLocaleString()}
                    </strong>
                  </span>
                </div>
              </div>
            </Card>
          ) : null}

          {/* Agent Role Assignments (Antigravity Cloud Models) */}
          <Card className="p-5 space-y-4">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div className="flex items-center gap-2">
                <Sliders className="h-4 w-4 text-[var(--accent-primary)]" />
                <div>
                  <h2 className="text-base font-semibold text-[var(--text-primary)]">
                    {t("settings.agentRolesTitle")}
                  </h2>
                  <p className="text-xs text-[var(--text-muted)]">
                    {t("settings.agentRolesSubtitle")}
                  </p>
                </div>
              </div>
              <Button onClick={handleSaveRoles} disabled={savingRoles} size="sm">
                <Save className="h-3.5 w-3.5" />
                {savingRoles ? t("common.saving") : t("settings.saveAssignments")}
              </Button>
            </div>

            <div className="space-y-2.5">
              {agentConfigs.map((cfg) => {
                const draft = roleDrafts[cfg.agent_role] || {
                  providerName: "antigravity" as ProviderName,
                  modelName: agModels[0]?.id || "gemini-4-hydrogen-low",
                  temperature: 0.7,
                };
                const roleLabel = t(`common.agentRoles.${cfg.agent_role}.label`);
                const roleDesc = t(`common.agentRoles.${cfg.agent_role}.description`);

                return (
                  <div
                    key={cfg.agent_role}
                    className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-center p-3 rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-panel)]"
                  >
                    <div className="lg:col-span-5">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-medium text-[var(--text-primary)]">
                          {roleLabel}
                        </span>
                        {cfg.is_inherited ? (
                          <Badge variant="neutral">{t("settings.inherited")}</Badge>
                        ) : null}
                      </div>
                      <p className="text-[11px] text-[var(--text-muted)]">{roleDesc}</p>
                    </div>

                    <div className="lg:col-span-5">
                      <Select
                        aria-label={t("settings.agModelColLabel")}
                        className="w-full h-8 text-xs font-mono"
                        value={draft.modelName}
                        onChange={(e) =>
                          setRoleDrafts((prev) => ({
                            ...prev,
                            [cfg.agent_role]: {
                              ...draft,
                              providerName: "antigravity",
                              modelName: e.target.value,
                            },
                          }))
                        }
                      >
                        {agModels.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.name}
                          </option>
                        ))}
                        {!agModels.some((m) => m.id === draft.modelName) ? (
                          <option value={draft.modelName}>{draft.modelName}</option>
                        ) : null}
                      </Select>
                    </div>

                    <div className="lg:col-span-2 flex items-center gap-2">
                      <span className="text-[11px] text-[var(--text-muted)] shrink-0">
                        {t("settings.tempLabel")}
                      </span>
                      <Input
                        type="number"
                        min={0}
                        max={2}
                        step={0.1}
                        className="h-8 min-w-16 px-2 text-xs"
                        value={draft.temperature}
                        onChange={(e) =>
                          setRoleDrafts((prev) => ({
                            ...prev,
                            [cfg.agent_role]: {
                              ...draft,
                              temperature: Number(e.target.value) || 0,
                            },
                          }))
                        }
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </Card>
                </>
              ) : (
                /* Research APIs Sub-Tab */
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {researchProviders
            .filter((rp) => rp.provider_name === "openalex" || rp.provider_name === "crossref")
            .map((rp) => {
              const draft = researchDrafts[rp.provider_name] || {
                apiKey: "",
                contactEmail: "",
                isActive: true,
              };
              return (
                <Card key={rp.provider_name} className="p-5 space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                          {rp.display_name}
                        </h3>
                        {rp.provider_name === "openalex" ? (
                          <Badge variant={rp.is_configured ? "accent" : "warning"}>
                            {t("settings.openAlexBadge")}
                          </Badge>
                        ) : (
                          <Badge variant="neutral">{t("settings.crossrefBadge")}</Badge>
                        )}
                      </div>
                      <p className="text-xs text-[var(--text-muted)] mt-0.5">
                        {rp.provider_name === "openalex"
                          ? t("settings.openAlexDesc")
                          : t("settings.crossrefDesc")}
                      </p>
                    </div>
                    <Badge
                      variant={
                        rp.is_configured
                          ? "success"
                          : rp.requires_api_key
                          ? "warning"
                          : "neutral"
                      }
                    >
                      {rp.is_configured
                        ? rp.masked_api_key
                          ? t("settings.savedMasked", { masked: rp.masked_api_key })
                          : t("common.configured")
                        : rp.requires_api_key
                        ? t("settings.keyRequired")
                        : t("common.optional")}
                    </Badge>
                  </div>

                  {rp.provider_name === "openalex" ? (
                    <>
                      <div>
                        <div className="flex items-center justify-between mb-1">
                          <label className="text-xs font-medium text-[var(--text-secondary)]">
                            {t("settings.openAlexKeyLabel")}{" "}
                            {rp.masked_api_key
                              ? t("settings.replaceShort", { masked: rp.masked_api_key })
                              : t("settings.freeKeyRequiredHint")}
                          </label>
                          <a
                            href="https://openalex.org/settings/api"
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-xs font-medium text-[var(--accent-primary)] hover:underline"
                          >
                            {t("settings.getFreeOpenAlexKey")}
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        </div>
                        <Input
                          type="password"
                          autoComplete="off"
                          value={draft.apiKey}
                          onChange={(e) =>
                            setResearchDrafts((prev) => ({
                              ...prev,
                              [rp.provider_name]: { ...draft, apiKey: e.target.value },
                            }))
                          }
                          placeholder={t("settings.openAlexPlaceholder")}
                        />
                      </div>
                    </>
                  ) : (
                    <div>
                      <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                        {t("settings.crossrefEmailLabel")}
                      </label>
                      <Input
                        type="email"
                        value={draft.contactEmail}
                        onChange={(e) =>
                          setResearchDrafts((prev) => ({
                            ...prev,
                            [rp.provider_name]: { ...draft, contactEmail: e.target.value },
                          }))
                        }
                        placeholder="researcher@university.edu.ua"
                      />
                    </div>
                  )}

                  <div className="flex items-center justify-between pt-1">
                    <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)] cursor-pointer">
                      <input
                        type="checkbox"
                        checked={draft.isActive}
                        onChange={(e) =>
                          setResearchDrafts((prev) => ({
                            ...prev,
                            [rp.provider_name]: { ...draft, isActive: e.target.checked },
                          }))
                        }
                        className="h-3.5 w-3.5 accent-[var(--accent-primary)]"
                      />
                      {t("common.active")}
                    </label>
                    <Button
                      size="sm"
                      disabled={savingResearch === rp.provider_name}
                      onClick={() => handleSaveResearchProvider(rp.provider_name)}
                    >
                      <Save className="h-3.5 w-3.5" />
                      {savingResearch === rp.provider_name ? t("common.saving") : t("common.save")}
                    </Button>
                  </div>
                </Card>
              );
            })}
                </div>
              )}
            </div>
          ) : activeSection === "account" ? (
            /* Account & Local Student Profile Section */
            <Card className="p-5 space-y-5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-[var(--text-primary)] flex items-center gap-2">
                    <User className="h-4 w-4 text-[var(--accent-primary)]" />
                    {t("settings.profile.title")}
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-1">
                    {t("settings.profile.subtitle")}
                  </p>
                </div>
                <Badge variant="success">{t("settings.profile.localOnlyBadge")}</Badge>
              </div>

              <form onSubmit={handleSaveUserProfile} className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                      {t("settings.profile.displayNameLabel")}
                    </label>
                    <Input
                      value={profileForm.display_name}
                      onChange={(e) =>
                        setProfileForm((p) => ({ ...p, display_name: e.target.value }))
                      }
                      placeholder={t("settings.profile.displayNamePlaceholder")}
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                      {t("settings.profile.institutionLabel")}
                    </label>
                    <Input
                      value={profileForm.institution}
                      onChange={(e) =>
                        setProfileForm((p) => ({ ...p, institution: e.target.value }))
                      }
                      placeholder={t("settings.profile.institutionPlaceholder")}
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                      {t("settings.profile.facultyGroupLabel")}
                    </label>
                    <Input
                      value={profileForm.faculty_group}
                      onChange={(e) =>
                        setProfileForm((p) => ({ ...p, faculty_group: e.target.value }))
                      }
                      placeholder={t("settings.profile.facultyGroupPlaceholder")}
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                      {t("settings.profile.avatarInitialsLabel")}
                    </label>
                    <Input
                      maxLength={4}
                      value={profileForm.avatar_initials}
                      onChange={(e) =>
                        setProfileForm((p) => ({ ...p, avatar_initials: e.target.value }))
                      }
                      placeholder={t("settings.profile.avatarInitialsPlaceholder")}
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                      {t("settings.profile.defaultLangLabel")}
                    </label>
                    <Select
                      className="w-full text-xs"
                      value={profileForm.default_academic_language}
                      onChange={(e) =>
                        setProfileForm((p) => ({
                          ...p,
                          default_academic_language: e.target.value as "uk" | "en",
                        }))
                      }
                    >
                      <option value="uk">{t("settings.general.languageUk")}</option>
                      <option value="en">{t("settings.general.languageEn")}</option>
                    </Select>
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                      {t("settings.profile.defaultStyleLabel")}
                    </label>
                    <Select
                      className="w-full text-xs"
                      value={profileForm.default_citation_style}
                      onChange={(e) =>
                        setProfileForm((p) => ({
                          ...p,
                          default_citation_style: e.target.value as CitationStyle,
                        }))
                      }
                    >
                      <option value="dstu-8302-2015">{t("common.citationStyles.dstu")}</option>
                      <option value="apa-7">{t("common.citationStyles.apa")}</option>
                      <option value="mla">{t("common.citationStyles.mla")}</option>
                      <option value="chicago">{t("common.citationStyles.chicago")}</option>
                      <option value="harvard">{t("common.citationStyles.harvard")}</option>
                    </Select>
                  </div>
                </div>

                <div className="space-y-2">
                  <span className="block text-xs font-medium text-[var(--text-secondary)]">
                    {t("settings.profile.avatarColorLabel")}
                  </span>
                  <div className="flex flex-wrap gap-2">
                    {ACCENT_SWATCHES.map((sw) => {
                      const active = profileForm.avatar_color === sw.id;
                      return (
                        <button
                          key={sw.id}
                          type="button"
                          onClick={() =>
                            setProfileForm((p) => ({
                              ...p,
                              avatar_color: sw.id as AvatarColorOption,
                            }))
                          }
                          aria-label={t(`settings.customization.accents.${sw.id}`)}
                          className={cn(
                            "h-8 w-8 rounded-full flex items-center justify-center text-white border transition-transform cursor-pointer",
                            active
                              ? "ring-2 ring-[var(--accent-primary)] scale-105 border-white"
                              : "border-white/50 opacity-85 hover:opacity-100"
                          )}
                          style={{ background: sw.gradient }}
                        >
                          {active ? <Check className="h-3.5 w-3.5" /> : null}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="flex justify-end pt-2 border-t border-[var(--border-subtle)]">
                  <Button type="submit" disabled={savingProfile}>
                    {savingProfile ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Save className="h-4 w-4" />
                    )}
                    {savingProfile ? t("common.saving") : t("settings.profile.saveProfileBtn")}
                  </Button>
                </div>
              </form>
            </Card>
          ) : (
            /* Data, Backups & General Section */
            <div className="space-y-5">
              {/* Synced UI Language Control */}
              <Card className="p-5 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold text-[var(--text-primary)] flex items-center gap-2">
                    <Globe className="h-4 w-4 text-[var(--accent-primary)]" />
                    {t("settings.general.uiLanguageTitle")}
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    {t("settings.general.uiLanguageDesc")}
                  </p>
                </div>

                <SegmentedTabs<"uk" | "en">
                  activeId={locale}
                  onChange={setLocale}
                  items={[
                    { id: "uk", label: t("settings.general.languageUk") },
                    { id: "en", label: t("settings.general.languageEn") },
                  ]}
                />
              </Card>
          {/* System & Storage Diagnostics */}
          <Card className="p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-[var(--text-primary)] flex items-center gap-2">
                <HardDrive className="h-4 w-4 text-[var(--accent-primary)]" />
                {t("settings.diagnosticsTitle")}
              </h2>
              {diagnostics ? (
                <Badge variant="accent">
                  {t("settings.versionLabel")} v{diagnostics.app_version}
                </Badge>
              ) : null}
            </div>

            {diagnostics ? (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-3">
                  <p className="text-[11px] text-[var(--text-muted)]">{t("settings.dbSizeLabel")}</p>
                  <p className="text-sm font-semibold text-[var(--text-primary)] mt-0.5">
                    {formatBytes(diagnostics.database_size_bytes)}
                  </p>
                </div>
                <div className="rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-3">
                  <p className="text-[11px] text-[var(--text-muted)]">{t("settings.uploadsSizeLabel")}</p>
                  <p className="text-sm font-semibold text-[var(--text-primary)] mt-0.5">
                    {formatBytes(diagnostics.uploads_size_bytes)}
                  </p>
                </div>
                <div className="rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-3">
                  <p className="text-[11px] text-[var(--text-muted)]">{t("settings.totalStorageLabel")}</p>
                  <p className="text-sm font-semibold text-[var(--text-primary)] mt-0.5">
                    {formatBytes(diagnostics.total_storage_bytes)}
                  </p>
                </div>
                <div className="rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-3">
                  <p className="text-[11px] text-[var(--text-muted)]">{t("settings.recordsLabel")}</p>
                  <p className="text-xs font-semibold text-[var(--text-primary)] mt-0.5">
                    {diagnostics.counts.projects}P · {diagnostics.counts.documents}D ·{" "}
                    {diagnostics.counts.sources}S · {diagnostics.counts.writing_drafts}W ·{" "}
                    {diagnostics.counts.presentations}Ptx
                  </p>
                </div>
              </div>
            ) : null}
          </Card>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Full Backup Download & Restore */}
            <Card className="p-5 space-y-4">
              <div>
                <h3 className="text-sm font-semibold text-[var(--text-primary)] flex items-center gap-2">
                  <AeroBackupIcon className="h-4 w-4" />
                  {t("settings.fullBackupTitle")}
                </h3>
                <p className="text-xs text-[var(--text-secondary)] mt-1">
                  {t("settings.fullBackupDesc")}
                </p>
              </div>

              <label className="flex items-start gap-2 text-xs text-[var(--text-secondary)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeKeysInBackup}
                  onChange={(e) => setIncludeKeysInBackup(e.target.checked)}
                  className="mt-0.5 accent-[var(--accent-primary)]"
                />
                <span>{t("settings.includeKeysCheckbox")}</span>
              </label>

              <div className="flex flex-wrap items-center gap-2">
                <Button disabled={downloadingBackup} onClick={() => void handleDownloadFullBackup()}>
                  {downloadingBackup ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Download className="h-4 w-4" />
                  )}
                  {downloadingBackup ? t("settings.downloadingBackup") : t("settings.downloadBackupBtn")}
                </Button>
              </div>

              <div className="pt-3 border-t border-[var(--border-subtle)] space-y-2">
                <h4 className="text-xs font-semibold text-[var(--text-primary)]">
                  {t("settings.restoreBackupTitle")}
                </h4>
                <p className="text-[11px] text-[var(--text-muted)]">
                  {t("settings.restoreBackupDesc")}
                </p>
                <input
                  ref={restoreInputRef}
                  type="file"
                  accept=".zip"
                  className="hidden"
                  onChange={(e) => void handleRestoreBackupFile(e)}
                />
                <Button
                  variant="outline"
                  size="sm"
                  disabled={restoringBackup}
                  onClick={() => restoreInputRef.current?.click()}
                >
                  {restoringBackup ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <RotateCcw className="h-3.5 w-3.5" />
                  )}
                  {restoringBackup ? t("settings.restoringBackup") : t("settings.restoreBackupBtn")}
                </Button>
              </div>
            </Card>

            {/* Portable Single-Project Export & Import */}
            <Card className="p-5 space-y-4">
              <div>
                <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                  {t("settings.projectPortabilityTitle")}
                </h3>
                <p className="text-xs text-[var(--text-secondary)] mt-1">
                  {t("settings.projectPortabilityDesc")}
                </p>
              </div>

              <div className="space-y-2">
                <label className="block text-xs font-medium text-[var(--text-secondary)]">
                  {t("settings.selectProjectToExport")}
                </label>
                <div className="flex flex-wrap items-center gap-2">
                  <Select
                    className="flex-1 text-xs min-w-48"
                    value={effectiveBundleProjectId}
                    onChange={(e) => setBundleProjectId(e.target.value)}
                  >
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.title}
                      </option>
                    ))}
                  </Select>
                  <Button
                    size="sm"
                    disabled={!effectiveBundleProjectId || exportingProjectBundle}
                    onClick={() => void handleExportProjectBundle()}
                  >
                    <Download className="h-3.5 w-3.5" />
                    {t("settings.exportProjectBundleBtn")}
                  </Button>
                </div>
              </div>

              <div className="pt-3 border-t border-[var(--border-subtle)] space-y-2">
                <input
                  ref={importProjectInputRef}
                  type="file"
                  accept=".zip"
                  className="hidden"
                  onChange={(e) => void handleImportProjectBundleFile(e)}
                />
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={importingProjectBundle}
                  onClick={() => importProjectInputRef.current?.click()}
                >
                  <Upload className="h-3.5 w-3.5" />
                  {importingProjectBundle
                    ? t("projectsHome.importingBundle")
                    : t("settings.importProjectBundleBtn")}
                </Button>
              </div>
            </Card>
          </div>
        </div>
      )}
        </div>
      </div>
    </div>
  );
}
