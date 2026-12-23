# iLearner Architecture (v1.0 — Milestones 1–5)

## 1. System Overview

iLearner uses a two-app local-first architecture:

- **Frontend (`frontend/`)**: Next.js App Router (TypeScript, Tailwind CSS v4) communicating with the backend via typed REST helpers (`src/lib/api.ts`) and `ReadableStream` SSE parsing (`src/lib/sse.ts`). Visual styling properties remain centralized in `frontend/src/styles/tokens.css`.
- **Backend (`backend/`)**: FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic managing a local SQLite database (`backend/storage/ilearner.db`) and sanitized uploaded files (`backend/storage/uploads/{project_id}/{uuid}.{ext}`).
- **Inference Adapter Layer (`backend/app/services/ai_service.py`)**: Decoupled `BaseInferenceAdapter` interface with `LiteLLMAdapter` as the default implementation (`litellm.telemetry = False`, `litellm.drop_params = True`). Supports streaming completions, connection testing, live Gemini/Ollama model discovery, and strict Pydantic structured output (`generate_structured`).
- **Requirements & Rule Engine (`requirements_service.py`, `rule_engine.py`)**: Extracts typed `UniversityRules` + 3-tier `confidence_map` (`explicit` / `inferred` / `uncertain`) from uploaded PDF/DOCX guidelines, persists reusable profiles, and enforces language, domain, and year restrictions deterministically in Python.
- **Research & Citation Engine (`research_service.py`, `citation_service.py`)**: Concurrent async `httpx` clients for OpenAlex (2026 API key authentication + `429 Retry-After` backoff) and Crossref REST API, DOI resolution, normalized CSL-JSON storage, `citeproc-py` + bilingual DSTU 8302:2015 citation rendering, and `[@source_id]` validation/resolution.
- **Academic Writing Engine (`agent_orchestrator.py`, `docx_export_service.py`)**: Multi-agent orchestration (`Performer` SSE drafting/revision + concurrent `Evaluator` and `Maverick` structured JSON critiques bounded to `<= 2` revision cycles), immutable section version history, citation integrity checks, and native `python-docx` export formatted from `UniversityProfile.rules_json`.
- **Verification & Presentation Engines (`verification_service.py`, `presentation_service.py`, `pptx_export_service.py`)**: Transparent 4-layer draft verification (shingle similarity, citation/profile compliance, LLM `evaluation` claim/terminology audit, UK/EN style heuristics) and AI slide-deck planning with editable 16:9 `python-pptx` compilation (native charts, tables, Cyrillic typography, speaker notes, references).

## 2. Database Schema (SQLite + Alembic)

Foreign keys are enforced on every SQLite connection via `PRAGMA foreign_keys=ON`.

| Table | Purpose | Key Relations |
| --- | --- | --- |
| `projects` | Project metadata, `academic_mode`, `language`, `university_profile_id` | References `university_profiles.id` (`ON DELETE SET NULL`) |
| `project_documents` | Original/stored filename, `file_type`, size, `extracted_text` | `project_id -> projects.id` (`ON DELETE CASCADE`) |
| `ai_providers` | Provider name, Fernet `encrypted_api_key`, `base_url`, `is_active` | Parent of `agent_model_configs` |
| `agent_model_configs` | Per-role (`general`, `research`, `writing`, `evaluation`, `creative`) model & temperature | `provider_id -> ai_providers.id` (`ON DELETE CASCADE`) |
| `chat_messages` | Persisted user/assistant messages, `model_used`, tokens, `estimated_cost_usd` | `project_id -> projects.id` (`ON DELETE CASCADE`) |
| `university_profiles` | Reusable parsed rules (`rules_json`), certainty tags (`confidence_map_json`), institution | Optional `source_document_id -> project_documents.id` (`ON DELETE SET NULL`) |
| `project_sources` | Verified or manual bibliographic sources, DOI, OpenAlex ID, `peer_review_status`, `csl_json` | `project_id -> projects.id` (`ON DELETE CASCADE`) |
| `research_provider_configs` | Fernet-encrypted OpenAlex/Semantic Scholar keys & Crossref polite email | Unique `provider_name` |
| `writing_drafts` | Academic draft container, `title`, `citation_style`, `target_word_count`, `status` | `project_id -> projects.id` (`ON DELETE CASCADE`) |
| `draft_sections` | Hierarchical section outline, `order_index`, `content_markdown`, `word_count`, `revision_count`, `status` | `draft_id -> writing_drafts.id` (`ON DELETE CASCADE`), `parent_section_id -> draft_sections.id` |
| `section_versions` | Immutable per-section snapshots (`version_number`, `created_by`, `feedback_summary`) | `section_id -> draft_sections.id` (`ON DELETE CASCADE`) |
| `agent_runs` | Per-agent execution telemetry (`agent_role`, `model_used`, `tokens`, `estimated_cost_usd`, `duration_ms`, `structured_output_json`) | `draft_id -> writing_drafts.id`, `section_id -> draft_sections.id` (`ON DELETE CASCADE`) |
| `verification_reports` | Saved 4-layer verification audit snapshots (`scope_summary`, `summary_json`, `similarity_matches_json`, `issues_json`) | `project_id -> projects.id`, `draft_id -> writing_drafts.id` (`ON DELETE CASCADE`) |
| `presentations` | Academic presentation deck config (`presentation_type`, `language`, `theme`, `content_density`, `target_slide_count`) | `project_id -> projects.id` (`ON DELETE CASCADE`), `draft_id -> writing_drafts.id` (`ON DELETE SET NULL`) |
| `presentation_slides` | Individual editable slides (`slide_order`, `layout_type`, `title`, `content_json`, `speaker_notes`, `warnings_json`) | `presentation_id -> presentations.id` (`ON DELETE CASCADE`) |

## 3. Security & Anti-Fabrication Guardrails

1. **Encryption at Rest**: Both AI provider keys and research API keys are encrypted via `cryptography.fernet.Fernet` (`backend/app/services/crypto_service.py`) using `ILEARNER_SECRET_KEY`.
2. **Zero Key Leakage**: API responses return only masked strings (`AIzaSy...XXXX` or `...XXXX`) and `SecretRedactingFilter` scrubs secret patterns from logs.
3. **Anti-Fabrication**: Sources receive `is_verified = true` only when resolved directly from OpenAlex or Crossref; manual entries are forced to `is_verified = false`. `peer_review_status` is set to `"verified"` only when venue metadata (e.g., OpenAlex `is_in_doaj`) explicitly confirms it, and `"unverified"` otherwise.

## 4. Bundled CSL Styles (`backend/app/csl_styles/`)

- `dstu-8302-2015.csl` (plus deterministic Cyrillic-before-Latin sorting & bilingual UK/EN formatting)
- `apa-7.csl`
- `mla.csl`
- `chicago.csl`
- `harvard.csl`

## 5. API Contracts (`/api/v1`)

### Milestone 1 Endpoints
- `GET /api/v1/health`
- `GET|POST /api/v1/projects`, `GET|PATCH|DELETE /api/v1/projects/{project_id}`
- `POST|GET /api/v1/projects/{project_id}/documents`, `GET|DELETE /api/v1/projects/{project_id}/documents/{doc_id}`
- `GET|POST /api/v1/providers`, `POST /api/v1/providers/{provider_name}/test`, `GET /api/v1/providers/{provider_name}/models`
- `GET|PUT /api/v1/agent-configs`, `GET /api/v1/usage`
- `GET /api/v1/projects/{project_id}/chat`, `POST /api/v1/projects/{project_id}/chat/stream`

### Milestone 2 Endpoints
- `POST /api/v1/providers/auto-connect`
- `GET|POST /api/v1/research-providers`
- `POST /api/v1/projects/{project_id}/parse-requirements`
- `GET|POST /api/v1/profiles`, `PATCH|DELETE /api/v1/profiles/{profile_id}`, `PATCH /api/v1/projects/{project_id}/profile`
- `POST /api/v1/projects/{project_id}/research/search`
- `POST /api/v1/projects/{project_id}/sources/verify-doi`
- `GET|POST /api/v1/projects/{project_id}/sources`, `PATCH|DELETE /api/v1/projects/{project_id}/sources/{source_id}`
- `GET /api/v1/projects/{project_id}/citations/format?style=dstu-8302-2015`

### Milestone 3 Endpoints
- `GET|POST /api/v1/projects/{project_id}/drafts`, `GET|DELETE /api/v1/drafts/{draft_id}`
- `POST /api/v1/drafts/{draft_id}/outline/generate`, `PUT /api/v1/drafts/{draft_id}/outline`
- `POST /api/v1/sections/{section_id}/draft/stream`
- `POST /api/v1/sections/{section_id}/review`
- `POST /api/v1/sections/{section_id}/revise/stream`
- `POST /api/v1/sections/{section_id}/run-pipeline/stream`
- `PATCH /api/v1/sections/{section_id}`
- `GET /api/v1/sections/{section_id}/versions`, `POST /api/v1/sections/{section_id}/versions/{version_id}/restore`
- `GET /api/v1/drafts/{draft_id}/citation-check`
- `POST /api/v1/drafts/{draft_id}/export/docx`

### Milestone 4 Endpoints
- `POST /api/v1/drafts/{draft_id}/verify`
- `GET /api/v1/drafts/{draft_id}/verification-reports`, `GET|DELETE /api/v1/verification-reports/{report_id}`
- `GET /api/v1/projects/{project_id}/presentations`, `POST /api/v1/projects/{project_id}/presentations/generate`
- `GET|PATCH|DELETE /api/v1/presentations/{presentation_id}`
- `PUT /api/v1/presentations/{presentation_id}/slides/reorder`, `POST /api/v1/presentations/{presentation_id}/slides`
- `PATCH|DELETE /api/v1/slides/{slide_id}`, `POST /api/v1/slides/{slide_id}/regenerate`
- `POST /api/v1/presentations/{presentation_id}/export/pptx`

### Milestone 4.5 & Milestone 5 / 5.5 (v1.0) Endpoints
- `POST /api/v1/projects/{project_id}/presentations/generate-from-paper`
- `GET /api/v1/system/diagnostics`
- `POST /api/v1/system/backup`, `POST /api/v1/system/restore`
- `POST /api/v1/projects/{project_id}/export-bundle`, `POST /api/v1/projects/import-bundle`
- `GET|PUT /api/v1/profile` (singleton `user_profile` table via Alembic `0005_user_profile`)
