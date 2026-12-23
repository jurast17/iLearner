"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  Filter,
  Loader2,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { Badge, Button, Card, Input, Select } from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type {
  FormattedBibliographyResponse,
  ProjectSourceRead,
  ResearchSearchResponse,
  SourceCandidate,
  UniversityProfileRead,
} from "@/types/api";

interface ResearchTabProps {
  projectId: string;
  activeProfile: UniversityProfileRead | null;
  sources: ProjectSourceRead[];
  onSourcesChanged: () => Promise<void>;
}

const CITATION_STYLES = [
  { id: "dstu-8302-2015", label: "DSTU 8302:2015 (ДСТУ)" },
  { id: "apa-7", label: "APA 7th Edition" },
  { id: "mla", label: "MLA 9th Edition" },
  { id: "chicago", label: "Chicago (Author-Date)" },
  { id: "harvard", label: "Harvard" },
];

export function ResearchTab({
  projectId,
  activeProfile,
  sources,
  onSourcesChanged,
}: ResearchTabProps) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [expandQueries, setExpandQueries] = useState(false);
  const [minYear, setMinYear] = useState("");
  const [languageFilter, setLanguageFilter] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchResult, setSearchResult] = useState<ResearchSearchResponse | null>(null);
  const [expandedAbstracts, setExpandedAbstracts] = useState<Record<number, boolean>>({});

  const [doiInput, setDoiInput] = useState("");
  const [verifyingDoi, setVerifyingDoi] = useState(false);
  const [doiPreview, setDoiPreview] = useState<SourceCandidate | null>(null);

  const [citationStyle, setCitationStyle] = useState<string>(
    activeProfile?.rules.citation_style && activeProfile.rules.citation_style !== "custom"
      ? activeProfile.rules.citation_style
      : "dstu-8302-2015"
  );
  const [bibliography, setBibliography] = useState<FormattedBibliographyResponse | null>(null);
  const [loadingBib, setLoadingBib] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [addingIdx, setAddingIdx] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadBibliography = useCallback(
    async (style: string) => {
      setLoadingBib(true);
      try {
        const res = await api.formatCitations(projectId, style);
        setBibliography(res);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : t("research.errors.formatFailed"));
      } finally {
        setLoadingBib(false);
      }
    },
    [projectId, t]
  );

  useEffect(() => {
    let active = true;
    async function init() {
      if (active) {
        await loadBibliography(citationStyle);
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, [citationStyle, sources.length, loadBibliography]);

  const handleSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError(null);
    try {
      const res = await api.searchResearch(projectId, {
        query: query.trim(),
        expand_queries: expandQueries,
        max_results: 15,
        min_year: minYear ? Number(minYear) : null,
        languages: languageFilter.trim()
          ? languageFilter
              .split(",")
              .map((s) => s.trim().toLowerCase())
              .filter(Boolean)
          : null,
        apply_profile_rules: true,
      });
      setSearchResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("research.errors.searchFailed"));
    } finally {
      setSearching(false);
    }
  };

  const handleVerifyDoi = async () => {
    if (!doiInput.trim()) return;
    setVerifyingDoi(true);
    setError(null);
    try {
      const candidate = await api.verifyDoi(projectId, doiInput.trim());
      setDoiPreview(candidate);
    } catch (err) {
      setDoiPreview(null);
      setError(err instanceof ApiError ? err.message : t("research.errors.doiFailed"));
    } finally {
      setVerifyingDoi(false);
    }
  };

  const handleAddSource = async (candidate: SourceCandidate, key: string) => {
    setAddingIdx(key);
    setError(null);
    try {
      await api.createSource(projectId, candidate);
      await onSourcesChanged();
      await loadBibliography(citationStyle);
      if (key === "doi-preview") {
        setDoiPreview(null);
        setDoiInput("");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("research.errors.addFailed"));
    } finally {
      setAddingIdx(null);
    }
  };

  const handleDeleteSource = async (sourceId: string) => {
    setError(null);
    try {
      await api.deleteSource(projectId, sourceId);
      await onSourcesChanged();
      await loadBibliography(citationStyle);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("research.errors.deleteFailed"));
    }
  };

  const copyText = async (text: string, key: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(null), 1600);
    } catch {
      // clipboard unavailable
    }
  };

  const savedDois = new Set(sources.map((s) => (s.doi || "").toLowerCase()).filter(Boolean));
  const savedTitles = new Set(sources.map((s) => s.title.trim().toLowerCase()));

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 h-full min-h-0">
      {/* Left 7 Cols: Search, Filters & Candidates */}
      <div className="lg:col-span-7 border-r border-[var(--border-subtle)] p-4 space-y-4 overflow-y-auto">
        {/* Active Profile Restriction Pills */}
        <div className="rounded-[var(--radius-panel)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-3 flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--text-primary)]">
            <Filter className="h-3.5 w-3.5 text-[var(--accent-primary)]" />
            {t("research.profileRules")}
          </span>
          {activeProfile ? (
            <>
              <Badge variant="accent">{activeProfile.name}</Badge>
              {activeProfile.rules.language_restrictions.allowed_languages.length > 0 ? (
                <Badge variant="success">
                  {t("research.allowed", {
                    langs: activeProfile.rules.language_restrictions.allowed_languages
                      .join(", ")
                      .toUpperCase(),
                  })}
                </Badge>
              ) : null}
              {activeProfile.rules.language_restrictions.excluded_languages.length > 0 ? (
                <Badge variant="danger">
                  {t("research.blockedLang", {
                    langs: activeProfile.rules.language_restrictions.excluded_languages
                      .join(", ")
                      .toUpperCase(),
                  })}
                </Badge>
              ) : null}
              {activeProfile.rules.domain_restrictions.excluded_domains.length > 0 ? (
                <Badge variant="danger">
                  {t("research.blockedDomains", {
                    domains: activeProfile.rules.domain_restrictions.excluded_domains.join(", "),
                  })}
                </Badge>
              ) : null}
              {activeProfile.rules.source_requirements.max_age_years ? (
                <Badge variant="neutral">
                  {t("research.maxAge", {
                    years: activeProfile.rules.source_requirements.max_age_years,
                  })}
                </Badge>
              ) : null}
            </>
          ) : (
            <span className="text-xs text-[var(--text-muted)]">
              {t("research.noProfile")}
            </span>
          )}
        </div>

        {/* Search Form */}
        <form onSubmit={handleSearch} className="space-y-2.5">
          <div className="flex gap-2">
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("research.searchPlaceholder")}
            />
            <Button type="submit" disabled={searching || !query.trim()} className="shrink-0">
              {searching ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Search className="h-4 w-4" />
              )}
              {t("research.search")}
            </Button>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs">
            <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] cursor-pointer">
              <input
                type="checkbox"
                checked={expandQueries}
                onChange={(e) => setExpandQueries(e.target.checked)}
                className="h-3.5 w-3.5 accent-[var(--accent-primary)]"
              />
              {t("research.expandQueries")}
            </label>

            <div className="flex items-center gap-1.5">
              <span className="text-[var(--text-muted)]">{t("research.minYear")}</span>
              <Input
                type="number"
                className="h-7 w-20 px-2 text-xs"
                value={minYear}
                onChange={(e) => setMinYear(e.target.value)}
                placeholder="2018"
              />
            </div>

            <div className="flex items-center gap-1.5">
              <span className="text-[var(--text-muted)]">{t("research.lang")}</span>
              <Input
                className="h-7 w-24 px-2 text-xs"
                value={languageFilter}
                onChange={(e) => setLanguageFilter(e.target.value)}
                placeholder="uk, en"
              />
            </div>
          </div>
        </form>

        {/* Verify by DOI quick-add */}
        <Card className="p-3 bg-[var(--surface-panel)] space-y-2.5">
          <div className="flex flex-wrap sm:flex-nowrap items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-[var(--accent-primary)] shrink-0" />
            <Input
              className="h-8 text-xs"
              value={doiInput}
              onChange={(e) => setDoiInput(e.target.value)}
              placeholder={t("research.doiPlaceholder")}
            />
            <Button
              variant="outline"
              size="sm"
              className="whitespace-nowrap shrink-0"
              disabled={verifyingDoi || !doiInput.trim()}
              onClick={() => void handleVerifyDoi()}
            >
              {verifyingDoi ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : t("research.verifyDoi")}
            </Button>
          </div>

          {doiPreview ? (
            <div className="rounded-[var(--radius-control)] border border-green-200 bg-[var(--status-success-bg)] p-3 space-y-2">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-xs font-semibold text-[var(--text-primary)]">{doiPreview.title}</p>
                  <p className="text-[11px] text-[var(--text-secondary)]">
                    {doiPreview.authors.map((a) => a.family || a.literal).join(", ")}{" "}
                    {doiPreview.publication_year ? `(${doiPreview.publication_year})` : ""}{" "}
                    {doiPreview.venue ? `• ${doiPreview.venue}` : ""}
                  </p>
                </div>
                <Button
                  size="sm"
                  disabled={addingIdx === "doi-preview"}
                  onClick={() => void handleAddSource(doiPreview, "doi-preview")}
                >
                  <Plus className="h-3.5 w-3.5" />
                  {t("research.addToProject")}
                </Button>
              </div>
            </div>
          ) : null}
        </Card>

        {error ? (
          <div className="rounded-[var(--radius-control)] border border-red-200 bg-[var(--status-danger-bg)] px-3 py-2 text-xs text-[var(--status-danger)]">
            {error}
          </div>
        ) : null}

        {/* Search Results */}
        {searchResult ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-medium text-[var(--text-secondary)]">
                {t("research.showingResults", { count: searchResult.results.length })}
              </span>
              {searchResult.filtered_out_count > 0 ? (
                <Badge variant="warning">
                  {t("research.filteredOut", { count: searchResult.filtered_out_count })}
                </Badge>
              ) : null}
            </div>

            {searchResult.provider_notices.map((notice, i) => (
              <p
                key={i}
                className="text-[11px] text-[var(--text-muted)] bg-[var(--surface-panel)] border border-[var(--border-subtle)] rounded px-2.5 py-1.5"
              >
                {notice}
              </p>
            ))}

            {searchResult.results.map((cand, idx) => {
              const isSaved =
                (cand.doi && savedDois.has(cand.doi.toLowerCase())) ||
                savedTitles.has(cand.title.trim().toLowerCase());
              const isExpanded = Boolean(expandedAbstracts[idx]);
              return (
                <Card key={`${cand.doi || cand.openalex_id || idx}`} className="p-3.5 space-y-2">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h3 className="text-sm font-semibold text-[var(--text-primary)] leading-snug">
                        {cand.title}
                      </h3>
                      <p className="mt-1 text-xs text-[var(--text-secondary)]">
                        {cand.authors.slice(0, 4).map((a) => `${a.family} ${a.given}`.trim() || a.literal).join(", ")}
                        {cand.authors.length > 4 ? " et al." : ""}
                        {cand.publication_year ? ` • ${cand.publication_year}` : ""}
                        {cand.venue ? ` • ${cand.venue}` : ""}
                      </p>
                    </div>

                    <Button
                      size="sm"
                      variant={isSaved ? "secondary" : "primary"}
                      disabled={Boolean(isSaved) || addingIdx === `cand-${idx}`}
                      onClick={() => void handleAddSource(cand, `cand-${idx}`)}
                      className="shrink-0 whitespace-nowrap"
                    >
                      {isSaved ? (
                        <>
                          <Check className="h-3.5 w-3.5" />
                          {t("research.saved")}
                        </>
                      ) : (
                        <>
                          <Plus className="h-3.5 w-3.5" />
                          {t("research.addToProject")}
                        </>
                      )}
                    </Button>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant={cand.is_verified ? "success" : "neutral"}>
                      {cand.doi
                        ? t("research.verifiedDoi", { doi: cand.doi })
                        : t("research.verifiedSource", { source: cand.verification_source })}
                    </Badge>
                    <Badge
                      variant={cand.peer_review_status === "verified" ? "success" : "neutral"}
                    >
                      {t("research.peerReview", { status: cand.peer_review_status })}
                    </Badge>
                    {cand.language ? (
                      <Badge variant="neutral" className="uppercase">
                        {cand.language}
                      </Badge>
                    ) : null}
                    {cand.url ? (
                      <a
                        href={cand.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] text-[var(--accent-primary)] hover:underline ml-1"
                      >
                        {t("research.open")}
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    ) : null}
                  </div>

                  {cand.abstract ? (
                    <div>
                      <p
                        className={`text-xs text-[var(--text-secondary)] ${
                          isExpanded ? "" : "line-clamp-2"
                        }`}
                      >
                        {cand.abstract}
                      </p>
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedAbstracts((prev) => ({ ...prev, [idx]: !isExpanded }))
                        }
                        className="mt-1 text-[11px] font-medium text-[var(--accent-primary)] hover:underline cursor-pointer"
                      >
                        {isExpanded ? t("research.showLess") : t("research.readAbstract")}
                      </button>
                    </div>
                  ) : null}
                </Card>
              );
            })}
          </div>
        ) : null}
      </div>

      {/* Right 5 Cols: Saved Sources & Dynamic Bibliography Drawer */}
      <div className="lg:col-span-5 bg-[var(--surface-panel)] p-4 flex flex-col gap-4 overflow-y-auto">
        {/* Saved Sources */}
        <div className="space-y-2.5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[var(--text-primary)] flex items-center gap-1.5">
              <BookOpen className="h-4 w-4 text-[var(--accent-primary)]" />
              {t("research.savedSourcesTitle")}
            </h2>
            <Badge variant="neutral">{t("research.savedCount", { count: sources.length })}</Badge>
          </div>

          {sources.length === 0 ? (
            <Card className="p-4 text-center text-xs text-[var(--text-muted)]">
              {t("research.noSavedSources")}
            </Card>
          ) : (
            <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
              {sources.map((src) => (
                <Card key={src.id} className="p-2.5 flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-medium text-[var(--text-primary)] line-clamp-2">
                      {src.title}
                    </p>
                    <p className="text-[11px] text-[var(--text-muted)] mt-0.5">
                      {src.publication_year || t("research.nd")} &middot;{" "}
                      {src.doi ? `DOI: ${src.doi}` : src.verification_source}
                    </p>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={t("research.removeSourceAria", { title: src.title })}
                    onClick={() => void handleDeleteSource(src.id)}
                    className="text-[var(--status-danger)] hover:bg-[var(--status-danger-bg)] shrink-0"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </Card>
              ))}
            </div>
          )}
        </div>

        {/* Bibliography Drawer */}
        <Card className="p-4 space-y-3 flex-1 flex flex-col min-h-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[var(--text-primary)]">
              {t("research.bibliographyTitle")}
            </h2>
            <div className="flex items-center gap-2">
              <Select
                className="h-8 text-xs"
                aria-label={t("research.citationStyleAria")}
                value={citationStyle}
                onChange={(e) => setCitationStyle(e.target.value)}
              >
                {CITATION_STYLES.map((st) => (
                  <option key={st.id} value={st.id}>
                    {st.label}
                  </option>
                ))}
              </Select>
              <Button
                variant="outline"
                size="sm"
                disabled={!bibliography?.bibliography_text}
                onClick={() =>
                  bibliography && void copyText(bibliography.bibliography_text, "all")
                }
              >
                {copiedKey === "all" ? (
                  <CheckCircle2 className="h-3.5 w-3.5 text-[var(--status-success)]" />
                ) : (
                  <Copy className="h-3.5 w-3.5" />
                )}
                {t("research.copyAll")}
              </Button>
            </div>
          </div>

          {loadingBib ? (
            <p className="text-xs text-[var(--text-muted)]">{t("research.formattingCitations")}</p>
          ) : !bibliography || bibliography.entries.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)]">
              {t("research.noBibliography", { style: citationStyle.toUpperCase() })}
            </p>
          ) : (
            <div className="space-y-2.5 overflow-y-auto pr-1">
              {bibliography.entries.map((entry) => (
                <div
                  key={entry.source_id}
                  className="rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-2.5 space-y-1.5"
                >
                  <p className="text-xs text-[var(--text-primary)] leading-relaxed">
                    {entry.bibliography}
                  </p>
                  <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)]">
                    <span className="font-mono">
                      {t("research.inText", { citation: entry.in_text })}
                    </span>
                    <button
                      type="button"
                      onClick={() => void copyText(entry.bibliography, entry.source_id)}
                      className="inline-flex items-center gap-1 text-[var(--accent-primary)] hover:underline cursor-pointer"
                    >
                      {copiedKey === entry.source_id ? t("research.copied") : t("research.copy")}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
