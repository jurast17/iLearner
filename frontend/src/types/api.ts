export type AcademicMode =
  | "coursework"
  | "essay"
  | "scientific_paper"
  | "report"
  | "general";

export type ProviderName = "antigravity";

export type ResearchProviderName = "openalex" | "crossref" | "semantic_scholar";

export type AgentRole =
  | "general"
  | "research"
  | "writing"
  | "evaluation"
  | "creative";

export type CitationStyle =
  | "dstu-8302-2015"
  | "apa-7"
  | "mla"
  | "chicago"
  | "harvard"
  | "custom";

export type ConfidenceStatus = "explicit" | "inferred" | "uncertain";

export interface HealthResponse {
  status: string;
  database: string;
  version: string;
}

export interface Project {
  id: string;
  title: string;
  description: string | null;
  academic_mode: AcademicMode;
  language: string;
  university_profile_id: string | null;
  created_at: string;
  updated_at: string;
  document_count: number;
  message_count: number;
  source_count: number;
}

export interface ProjectDetail extends Project {
  recent_messages: ChatMessage[];
}

export interface ProjectCreatePayload {
  title: string;
  description?: string | null;
  academic_mode: AcademicMode;
  language: string;
}

export interface ProjectUpdatePayload {
  title?: string;
  description?: string | null;
  academic_mode?: AcademicMode;
  language?: string;
}

export interface ProjectDocument {
  id: string;
  project_id: string;
  original_filename: string;
  file_type: string;
  file_size_bytes: number;
  text_length: number;
  text_preview: string;
  uploaded_at: string;
}

export interface ProjectDocumentDetail extends ProjectDocument {
  extracted_text: string | null;
}

export interface ProviderRead {
  id: string | null;
  provider_name: ProviderName;
  display_name: string;
  is_configured: boolean;
  is_active: boolean;
  masked_api_key: string | null;
  base_url: string | null;
  is_external: boolean;
  requires_api_key: boolean;
  updated_at: string | null;
}

export interface ProviderUpsertPayload {
  provider_name: ProviderName;
  api_key?: string | null;
  base_url?: string | null;
  is_active: boolean;
  clear_api_key?: boolean;
}

export interface ProviderTestResult {
  ok: boolean;
  provider_name: ProviderName;
  model_tested: string;
  latency_ms: number | null;
  message: string;
  error_code: string | null;
}

export interface AntigravityQuotaItem {
  group: string;
  window: string;
  remaining_percent: number | null;
  reset_info: string | null;
  raw_line: string;
}

export interface AntigravityStatusRead {
  installed: boolean;
  executable_path: string | null;
  version: string | null;
  signed_in: boolean;
  default_model: string;
  quota: AntigravityQuotaItem[];
  message: string;
}

export interface AntigravityLoginResponse {
  started: boolean;
  message: string;
}

export interface ResearchProviderRead {
  provider_name: ResearchProviderName;
  display_name: string;
  is_configured: boolean;
  is_active: boolean;
  masked_api_key: string | null;
  contact_email: string | null;
  requires_api_key: boolean;
  updated_at: string | null;
}

export interface ResearchProviderUpsertPayload {
  provider_name: ResearchProviderName;
  api_key?: string | null;
  contact_email?: string | null;
  is_active: boolean;
  clear_api_key?: boolean;
}

export interface ModelInfo {
  id: string;
  name: string;
  provider_name: ProviderName;
  is_recommended: boolean;
}

export interface AgentConfigRead {
  agent_role: AgentRole;
  provider_id: string | null;
  provider_name: ProviderName | null;
  model_name: string | null;
  temperature: number;
  max_tokens: number | null;
  is_inherited: boolean;
  effective_provider_name: ProviderName | null;
  effective_model_name: string | null;
}

export interface AgentConfigUpdateItem {
  agent_role: AgentRole;
  provider_name: ProviderName;
  model_name: string;
  temperature: number;
  max_tokens: number | null;
}

export interface ModelUsageItem {
  model_used: string;
  message_count: number;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd: number;
}

export interface UsageSummary {
  total_messages: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  total_estimated_cost_usd: number;
  by_model: ModelUsageItem[];
}

export interface ChatMessage {
  id: string;
  project_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  model_used: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd: number;
  created_at: string;
}

export interface ChatStreamMeta {
  user_message_id: string;
  provider_name: ProviderName;
  model_used: string;
  agent_role: AgentRole;
  is_external: boolean;
  included_documents: string[];
}

export interface ChatStreamDone {
  message_id: string;
  model_used: string;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd: number;
}

export interface MarginsMm {
  top: number | null;
  bottom: number | null;
  left: number | null;
  right: number | null;
}

export interface FormattingRules {
  font_family: string | null;
  font_size_pt: number | null;
  line_spacing: number | null;
  margins_mm: MarginsMm;
  alignment: string | null;
}

export interface LengthLimits {
  min_pages: number | null;
  max_pages: number | null;
  min_words: number | null;
  max_words: number | null;
}

export interface SourceRequirements {
  min_total_sources: number | null;
  min_foreign_sources: number | null;
  max_age_years: number | null;
  required_source_types: string[];
}

export interface LanguageRestrictions {
  allowed_languages: string[];
  excluded_languages: string[];
}

export interface DomainRestrictions {
  excluded_domains: string[];
}

export interface UniversityRules {
  document_structure: string[];
  formatting: FormattingRules;
  citation_style: CitationStyle;
  length_limits: LengthLimits;
  source_requirements: SourceRequirements;
  language_restrictions: LanguageRestrictions;
  domain_restrictions: DomainRestrictions;
  submission_notes: string | null;
}

export interface ConfidenceEntry {
  status: ConfidenceStatus;
  quote: string | null;
  note: string | null;
}

export interface ParsedRequirementsDraft {
  suggested_name: string;
  suggested_institution: string | null;
  suggested_academic_mode: AcademicMode;
  source_document_id: string;
  rules: UniversityRules;
  confidence_map: Record<string, ConfidenceEntry>;
  model_used: string;
  was_truncated?: boolean;
  truncation_warning?: string | null;
}

export interface UniversityProfileRead {
  id: string;
  name: string;
  institution: string | null;
  academic_mode: AcademicMode;
  source_document_id: string | null;
  rules: UniversityRules;
  confidence_map: Record<string, ConfidenceEntry>;
  is_reusable_template: boolean;
  created_at: string;
  updated_at: string;
}

export interface UniversityProfileCreatePayload {
  name: string;
  institution?: string | null;
  academic_mode: AcademicMode;
  source_document_id?: string | null;
  rules: UniversityRules;
  confidence_map: Record<string, ConfidenceEntry>;
  is_reusable_template: boolean;
  attach_to_project_id?: string | null;
}

export interface AuthorSchema {
  family: string;
  given: string;
  literal?: string | null;
}

export interface SourceCandidate {
  doi: string | null;
  openalex_id: string | null;
  title: string;
  authors: AuthorSchema[];
  publication_year: number | null;
  venue: string | null;
  language: string | null;
  source_type: string;
  url: string | null;
  abstract: string | null;
  is_verified: boolean;
  verification_source: "openalex" | "crossref" | "manual";
  peer_review_status: "verified" | "unverified" | "not_applicable";
  csl_json: Record<string, unknown>;
}

export interface ResearchSearchRequest {
  query: string;
  expand_queries?: boolean;
  max_results?: number;
  min_year?: number | null;
  max_year?: number | null;
  languages?: string[] | null;
  source_types?: string[] | null;
  apply_profile_rules?: boolean;
}

export interface ResearchSearchResponse {
  query: string;
  expanded_queries: string[];
  results: SourceCandidate[];
  filtered_out_count: number;
  filter_breakdown: Record<string, number>;
  applied_profile_name: string | null;
  provider_notices: string[];
}

export interface ProjectSourceRead extends SourceCandidate {
  id: string;
  project_id: string;
  user_notes: string | null;
  created_at: string;
}

export interface FormattedCitationItem {
  source_id: string;
  title: string;
  in_text: string;
  bibliography: string;
}

export interface FormattedBibliographyResponse {
  style: string;
  style_label: string;
  bibliography_text: string;
  entries: FormattedCitationItem[];
}

export type WritingMode =
  | "coursework"
  | "scientific_paper"
  | "essay"
  | "report"
  | "general_assignment"
  | "creative_writing";

export type SectionStatus = "pending" | "drafted" | "needs_revision" | "approved";

export interface EvaluatorIssue {
  id: string;
  category: string;
  severity: "high" | "medium" | "low";
  location: string;
  description: string;
  suggested_action: string;
}

export interface EvaluatorOutput {
  overall_assessment: "ready" | "minor_revisions" | "needs_revision";
  revision_required: boolean;
  issues: EvaluatorIssue[];
}

export interface MaverickSuggestion {
  id: string;
  angle_type: string;
  summary: string;
  rationale: string;
  requires_source_verification: boolean;
}

export interface MaverickOutput {
  suggestions: MaverickSuggestion[];
}

export interface SectionVersionRead {
  id: string;
  section_id: string;
  version_number: number;
  content_markdown: string;
  change_summary: string | null;
  created_by: string;
  created_at: string;
}

export interface AgentRunRead {
  id: string;
  draft_id: string;
  section_id: string | null;
  agent_role: string;
  cycle_number: number;
  model_used: string | null;
  structured_output_json: Record<string, unknown> | null;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd: number;
  created_at: string;
}

export interface DraftSectionRead {
  id: string;
  draft_id: string;
  section_order: number;
  heading: string;
  level: number;
  instructions: string | null;
  target_words: number | null;
  mapped_source_ids: string[];
  content_markdown: string;
  word_count: number;
  current_cycle: number;
  status: SectionStatus;
  updated_at: string;
}

export interface WritingDraftSummary {
  id: string;
  project_id: string;
  title: string;
  writing_mode: WritingMode;
  citation_style: CitationStyle;
  status: string;
  max_revision_cycles: number;
  section_count: number;
  total_words: number;
  created_at: string;
  updated_at: string;
}

export interface WritingDraftDetail extends WritingDraftSummary {
  outline_json: Record<string, unknown>;
  sections: DraftSectionRead[];
  agent_runs: AgentRunRead[];
}

export interface SectionReviewResponse {
  section_id: string;
  cycle_number: number;
  evaluator: EvaluatorOutput;
  maverick: MaverickOutput;
  section_status: SectionStatus;
  agent_runs: AgentRunRead[];
}

export interface CitationViolation {
  token: string;
  source_id: string | null;
  section_id: string | null;
  section_heading: string | null;
  reason: string;
}

export interface DraftCitationCheckResponse {
  draft_id: string;
  is_export_ready: boolean;
  valid_cited_source_ids: string[];
  unutilized_source_ids: string[];
  violations: CitationViolation[];
}

export type VerificationLayer = "similarity" | "citations" | "claims" | "style";
export type VerificationSeverity = "high" | "medium" | "low";

export interface SimilarityMatch {
  id: string;
  section_id: string;
  section_heading: string;
  quoted_span: string;
  matched_source_title: string;
  matched_source_url: string | null;
  matched_source_doi: string | null;
  matched_source_type: "project_source" | "project_document" | "online_snippet";
  similarity_pct: number;
}

export interface VerificationIssue {
  id: string;
  layer: VerificationLayer;
  severity: VerificationSeverity;
  section_id: string | null;
  section_heading: string | null;
  quoted_span: string | null;
  description: string;
  suggested_action: string;
  source_attribution: string | null;
  source_url: string | null;
}

export interface VerificationSummary {
  similarity_match_count: number;
  citation_issue_count: number;
  unsupported_claim_count: number;
  terminology_issue_count: number;
  style_warning_count: number;
  total_issues: number;
  checked_sources_count: number;
  checked_documents_count: number;
  online_snippets_checked: number;
}

export interface VerificationReportSummary {
  id: string;
  project_id: string;
  draft_id: string;
  scope_summary: string;
  summary: VerificationSummary;
  model_used: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd: number;
  created_at: string;
}

export interface VerificationReportRead extends VerificationReportSummary {
  similarity_matches: SimilarityMatch[];
  issues: VerificationIssue[];
}

export type PresentationType =
  | "coursework_defense"
  | "seminar"
  | "lecture"
  | "research_presentation"
  | "general";

export type PresentationTheme =
  | "classic_navy"
  | "clean_slate"
  | "warm_ivory"
  | "modern_teal";

export type ContentDensity = "concise" | "balanced";

export type SlideLayoutType =
  | "title"
  | "agenda"
  | "bullets"
  | "two_column"
  | "table"
  | "chart"
  | "key_takeaway"
  | "references";

export type ChartType = "bar" | "column" | "line" | "pie";

export interface ChartSeries {
  name: string;
  values: number[];
}

export interface SlideContent {
  subtitle?: string | null;
  bullets: string[];
  left_column: string[];
  right_column: string[];
  table_headers: string[];
  table_rows: string[][];
  chart_type?: ChartType | null;
  chart_categories: string[];
  chart_series: ChartSeries[];
  takeaway_highlight?: string | null;
  references: string[];
}

export interface PresentationSlideRead {
  id: string;
  presentation_id: string;
  slide_order: number;
  layout_type: SlideLayoutType;
  title: string;
  content: SlideContent;
  speaker_notes: string;
  mapped_source_ids: string[];
  warnings: string[];
  updated_at: string;
}

export interface PresentationSummary {
  id: string;
  project_id: string;
  draft_id: string | null;
  title: string;
  presentation_type: PresentationType;
  language: string;
  theme: PresentationTheme;
  content_density: ContentDensity;
  target_slide_count: number;
  include_speaker_notes: boolean;
  include_citations: boolean;
  status: string;
  slide_count: number;
  created_at: string;
  updated_at: string;
}

export interface PresentationDetail extends PresentationSummary {
  slides: PresentationSlideRead[];
  model_used?: string | null;
  prompt_tokens?: number;
  completion_tokens?: number;
  estimated_cost_usd?: number;
  was_condensed?: boolean;
  flagged_source_ids?: string[];
}

export interface StorageRecordCounts {
  projects: number;
  documents: number;
  sources: number;
  university_profiles: number;
  writing_drafts: number;
  draft_sections: number;
  verification_reports: number;
  presentations: number;
  presentation_slides: number;
}

export interface SystemDiagnosticsResponse {
  app_version: string;
  database_size_bytes: number;
  uploads_size_bytes: number;
  exports_size_bytes: number;
  total_storage_bytes: number;
  counts: StorageRecordCounts;
  configured_ai_providers: string[];
  configured_research_providers: string[];
}

export interface RestoreBackupResponse {
  ok: boolean;
  message: string;
  safety_snapshot_filename: string;
  restored_files_count: number;
  restored_db_size_bytes: number;
}

export type AvatarColorOption = "aqua" | "emerald" | "cyan" | "violet" | "amber" | "coral";

export interface UserProfileRead {
  id: string;
  display_name: string;
  institution: string;
  faculty_group: string;
  default_academic_language: "uk" | "en";
  default_citation_style: CitationStyle;
  avatar_initials: string;
  avatar_color: AvatarColorOption;
  updated_at: string;
}

export interface UserProfileUpdatePayload {
  display_name: string;
  institution: string;
  faculty_group: string;
  default_academic_language: "uk" | "en";
  default_citation_style: CitationStyle;
  avatar_initials: string;
  avatar_color: AvatarColorOption;
}
