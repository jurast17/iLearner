import json
import logging
import math
import re
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import ProjectDocument
from app.models.project import Project
from app.models.source import ProjectSource
from app.models.university_profile import UniversityProfile
from app.models.verification import VerificationReport
from app.models.writing import DraftSection, WritingDraft
from app.schemas.requirements import UniversityRules
from app.schemas.research import AuthorSchema, SourceCandidate
from app.schemas.verification import (
    SimilarityMatch,
    VerificationClaimAudit,
    VerificationIssue,
    VerificationReportRead,
    VerificationReportSummary,
    VerificationSummary,
    VerifyDraftRequest,
)
from app.services.agent_orchestrator import audit_draft_citations
from app.services.ai_service import generate_structured, resolve_model_for_role
from app.services.citation_service import RAW_CITATION_BLOCK_RE
from app.services.rule_engine import evaluate_source_against_rules

logger = logging.getLogger("ilearner.verification")

_WORD_RE = re.compile(r"[0-9A-Za-zА-Яа-яІіЇїЄєҐґʼ']+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

# Generic filler / cliche academic phrases (Ukrainian & English)
_FILLER_PHRASES_EN: tuple[str, ...] = (
    "in today's rapidly evolving world",
    "in today's fast-paced world",
    "since the dawn of time",
    "needless to say",
    "it goes without saying",
    "in conclusion, it can be stated",
    "plays a pivotal role in modern society",
    "delve into the intricacies",
    "tapestry of",
    "a testament to",
)

_FILLER_PHRASES_UK: tuple[str, ...] = (
    "у сучасному швидкозмінному світі",
    "в сучасному світі",
    "не секрет що",
    "само собою зрозуміло",
    "на сьогоднішній день актуальність",
    "відіграє ключову роль у сучасному",
    "підсумовуючи вищесказане можна",
    "варто зазначити що в наш час",
)


def _strip_citations_and_markdown(text: str) -> str:
    no_cit = RAW_CITATION_BLOCK_RE.sub(" ", text or "")
    no_md = re.sub(r"[#*_`>|]", " ", no_cit)
    return re.sub(r"\s+", " ", no_md).strip()


def _normalize_tokens(text: str) -> list[str]:
    cleaned = _strip_citations_and_markdown(text).lower()
    return _WORD_RE.findall(cleaned)


def _split_sentences(text: str) -> list[str]:
    clean = RAW_CITATION_BLOCK_RE.sub("", text or "")
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    joined = " ".join(lines)
    return [s.strip() for s in _SENTENCE_SPLIT_RE.split(joined) if len(s.strip()) >= 12]


def _build_shingles(tokens: list[str], n: int) -> set[tuple[str, ...]]:
    if len(tokens) < n:
        return set()
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def _cosine_similarity(tokens_a: list[str], tokens_b: list[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    counts_a = Counter(tokens_a)
    counts_b = Counter(tokens_b)
    shared = set(counts_a.keys()) & set(counts_b.keys())
    if not shared:
        return 0.0
    dot = sum(counts_a[w] * counts_b[w] for w in shared)
    norm_a = math.sqrt(sum(v * v for v in counts_a.values()))
    norm_b = math.sqrt(sum(v * v for v in counts_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


async def _fetch_online_abstract_snippets(
    sections: list[DraftSection],
    max_queries: int = 3,
) -> list[dict[str, str | None]]:
    """Best-effort fetch of top Crossref abstract/title snippets for key draft sentences."""
    queries: list[str] = []
    for sec in sections:
        sentences = _split_sentences(sec.content_markdown)
        for sent in sentences:
            tokens = _normalize_tokens(sent)
            if len(tokens) >= 10:
                queries.append(" ".join(tokens[:14]))
                break
        if len(queries) >= max_queries:
            break

    snippets: list[dict[str, str | None]] = []
    if not queries:
        return snippets

    async with httpx.AsyncClient(timeout=6.0) as client:
        for q in queries:
            try:
                resp = await client.get(
                    "https://api.crossref.org/works",
                    params={"query.bibliographic": q, "rows": 2},
                )
                if resp.status_code != 200:
                    continue
                items = resp.json().get("message", {}).get("items", [])
                for item in items:
                    titles = item.get("title") or []
                    title = titles[0] if titles else "Crossref Work"
                    abstract_raw = item.get("abstract") or ""
                    abstract_clean = re.sub(r"<[^>]+>", " ", abstract_raw).strip()
                    combined = f"{title}. {abstract_clean}".strip()
                    if len(_normalize_tokens(combined)) >= 6:
                        snippets.append(
                            {
                                "title": title,
                                "url": item.get("URL"),
                                "doi": item.get("DOI"),
                                "text": combined,
                            }
                        )
            except Exception as exc:
                logger.debug("Optional online snippet check skipped for query: %s", exc)
    return snippets


async def analyze_similarity(
    sections: list[DraftSection],
    sources: list[ProjectSource],
    documents: list[ProjectDocument],
    *,
    include_online_snippets: bool = False,
) -> tuple[list[SimilarityMatch], list[VerificationIssue], int]:
    """Layer A: deterministic 5/8-word shingle + SequenceMatcher/cosine similarity check."""
    corpus: list[dict[str, Any]] = []

    for src in sources:
        ref_text = " ".join(part for part in (src.title, src.abstract or "", src.user_notes or "") if part).strip()
        toks = _normalize_tokens(ref_text)
        if len(toks) >= 5:
            corpus.append(
                {
                    "title": src.title,
                    "url": src.url,
                    "doi": src.doi,
                    "type": "project_source",
                    "tokens": toks,
                    "shingles5": _build_shingles(toks, 5),
                    "shingles8": _build_shingles(toks, 8),
                    "norm_text": " ".join(toks),
                }
            )

    for doc in documents:
        toks = _normalize_tokens(doc.extracted_text or "")
        if len(toks) >= 5:
            corpus.append(
                {
                    "title": doc.original_filename,
                    "url": None,
                    "doi": None,
                    "type": "project_document",
                    "tokens": toks[:12000],
                    "shingles5": _build_shingles(toks[:12000], 5),
                    "shingles8": _build_shingles(toks[:12000], 8),
                    "norm_text": " ".join(toks[:3000]),
                }
            )

    online_count = 0
    if include_online_snippets:
        online_hits = await _fetch_online_abstract_snippets(sections)
        online_count = len(online_hits)
        for hit in online_hits:
            toks = _normalize_tokens(hit["text"] or "")
            if len(toks) >= 5:
                corpus.append(
                    {
                        "title": hit["title"] or "Online Snippet",
                        "url": hit["url"],
                        "doi": hit["doi"],
                        "type": "online_snippet",
                        "tokens": toks,
                        "shingles5": _build_shingles(toks, 5),
                        "shingles8": _build_shingles(toks, 8),
                        "norm_text": " ".join(toks),
                    }
                )

    matches: list[SimilarityMatch] = []
    issues: list[VerificationIssue] = []
    seen_pairs: set[tuple[str, str]] = set()
    idx = 0

    for sec in sections:
        if not (sec.content_markdown or "").strip():
            continue
        for sent in _split_sentences(sec.content_markdown):
            sent_tokens = _normalize_tokens(sent)
            if len(sent_tokens) < 6:
                continue
            sent_sh5 = _build_shingles(sent_tokens, 5)
            sent_sh8 = _build_shingles(sent_tokens, 8)
            sent_norm = " ".join(sent_tokens)

            for item in corpus:
                sh5_overlap = len(sent_sh5 & item["shingles5"])
                sh8_overlap = len(sent_sh8 & item["shingles8"])
                cos_sim = _cosine_similarity(sent_tokens, item["tokens"])

                if sh8_overlap == 0 and sh5_overlap < 2 and cos_sim < 0.62:
                    continue

                ratio = SequenceMatcher(None, sent_norm, item["norm_text"][: max(len(sent_norm) * 3, 400)]).ratio()
                shingle_pct = (sh5_overlap / max(len(sent_sh5), 1)) * 100.0
                score_pct = round(max(shingle_pct, cos_sim * 100.0, ratio * 100.0), 1)
                score_pct = min(100.0, score_pct)
                if score_pct < 38.0 and sh8_overlap == 0:
                    continue

                pair_key = (sec.id, f"{sent[:60]}::{item['title']}")
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                idx += 1

                match_obj = SimilarityMatch(
                    id=f"sim-{idx}",
                    section_id=sec.id,
                    section_heading=sec.heading,
                    quoted_span=sent[:240],
                    matched_source_title=item["title"],
                    matched_source_url=item["url"],
                    matched_source_doi=item["doi"],
                    matched_source_type=item["type"],
                    similarity_pct=score_pct,
                )
                matches.append(match_obj)

                severity = "high" if (sh8_overlap >= 1 or score_pct >= 70.0) else "medium"
                issues.append(
                    VerificationIssue(
                        id=f"sim-{idx}",
                        layer="similarity",
                        severity=severity,
                        section_id=sec.id,
                        section_heading=sec.heading,
                        quoted_span=sent[:220],
                        description=(
                            f"{score_pct}% textual overlap detected with '{item['title']}' "
                            f"({sh5_overlap} matching 5-word shingles)."
                        ),
                        suggested_action=(
                            "Paraphrase in your own analytical voice or quote explicitly with a [@source_id] citation."
                        ),
                        source_attribution=item["title"],
                        source_url=item["url"] or (f"https://doi.org/{item['doi']}" if item["doi"] else None),
                    )
                )

    return matches, issues, online_count


def audit_citations_and_profile(
    db: Session,
    sections: list[DraftSection],
    draft: WritingDraft,
    sources: list[ProjectSource],
    rules: UniversityRules | None,
) -> list[VerificationIssue]:
    """Layer B: verify [@source_id] tokens, zero-citation sections, and University Profile constraints."""
    issues: list[VerificationIssue] = []
    source_by_id = {s.id: s for s in sources}
    audit = audit_draft_citations(db, draft)

    idx = 0
    for viol in audit.violations:
        idx += 1
        issues.append(
            VerificationIssue(
                id=f"cit-viol-{idx}",
                layer="citations",
                severity="high",
                section_id=viol.section_id,
                section_heading=viol.section_heading,
                quoted_span=viol.token,
                description=f"Invalid citation token {viol.token}: {viol.reason}",
                suggested_action="Replace or remove the invalid [@source_id] token using a saved verified source.",
            )
        )

    # Flag drafted prose sections without any citations (unless References or creative_writing)
    if draft.writing_mode != "creative_writing":
        for sec in sections:
            lowered_heading = sec.heading.lower()
            if "reference" in lowered_heading or "літератур" in lowered_heading or "джерел" in lowered_heading:
                continue
            if sec.word_count >= 60 and not RAW_CITATION_BLOCK_RE.search(sec.content_markdown or ""):
                idx += 1
                issues.append(
                    VerificationIssue(
                        id=f"cit-empty-{idx}",
                        layer="citations",
                        severity="medium",
                        section_id=sec.id,
                        section_heading=sec.heading,
                        quoted_span=None,
                        description=f"Section '{sec.heading}' has {sec.word_count} words but contains zero [@source_id] citations.",
                        suggested_action="Ground theoretical or empirical assertions with saved verified [@source_id] citations.",
                    )
                )

    if audit.unutilized_source_ids:
        idx += 1
        unused_titles = ", ".join(source_by_id[sid].title[:45] for sid in audit.unutilized_source_ids[:3] if sid in source_by_id)
        issues.append(
            VerificationIssue(
                id=f"cit-unused-{idx}",
                layer="citations",
                severity="low",
                section_id=None,
                section_heading=None,
                description=f"{len(audit.unutilized_source_ids)} saved project source(s) are not yet cited anywhere in the draft ({unused_titles}).",
                suggested_action="Incorporate relevant saved sources where appropriate or prune unneeded sources before final export.",
            )
        )

    # University Profile deterministic rule compliance
    if rules is not None:
        cited_sources = [source_by_id[sid] for sid in audit.valid_cited_source_ids if sid in source_by_id]
        min_total = rules.source_requirements.min_total_sources
        if min_total is not None and len(cited_sources) < min_total:
            idx += 1
            issues.append(
                VerificationIssue(
                    id=f"cit-prof-min-{idx}",
                    layer="citations",
                    severity="high",
                    description=f"Profile requires at least {min_total} cited sources, but only {len(cited_sources)} distinct verified sources are cited.",
                    suggested_action="Add and cite additional verified project sources to meet the university minimum.",
                )
            )

        min_foreign = rules.source_requirements.min_foreign_sources
        if min_foreign is not None:
            foreign_count = sum(1 for s in cited_sources if (s.language or "").lower() not in {"", "uk", "ua"})
            if foreign_count < min_foreign:
                idx += 1
                issues.append(
                    VerificationIssue(
                        id=f"cit-prof-foreign-{idx}",
                        layer="citations",
                        severity="medium",
                        description=f"Profile requires at least {min_foreign} foreign-language cited sources; currently {foreign_count} found.",
                        suggested_action="Cite additional international peer-reviewed sources (e.g., English/German) matching topic scope.",
                    )
                )

        # Check cited sources against language & domain blocklists via rule_engine
        for src in cited_sources:
            cand = SourceCandidate(
                title=src.title,
                authors=[AuthorSchema(literal=a.get("literal", "")) for a in (src.authors_json or [])],
                publication_year=src.publication_year,
                venue=src.venue,
                language=src.language,
                url=src.url,
                doi=src.doi,
                source_type=src.source_type,
                csl_json=src.csl_json or {},
            )
            decision = evaluate_source_against_rules(cand, rules)
            if not decision.passed:
                idx += 1
                issues.append(
                    VerificationIssue(
                        id=f"cit-prof-rule-{idx}",
                        layer="citations",
                        severity="high",
                        description=f"Cited source '{src.title[:70]}' violates attached University Profile rules ({', '.join(decision.reasons)}).",
                        suggested_action="Remove citations to restricted sources and replace them with compliant verified literature.",
                        source_attribution=src.title,
                        source_url=src.url,
                    )
                )

    return issues


def analyze_style_and_repetition(sections: list[DraftSection]) -> list[VerificationIssue]:
    """Layer D: deterministic bilingual repetition, opener monotony, cliché filler, and balance diagnostics."""
    issues: list[VerificationIssue] = []
    idx = 0

    for sec in sections:
        text = (sec.content_markdown or "").strip()
        if not text:
            continue

        # 1. Repeated 3-5 word phrases inside the section (excluding very common stopwords-only noise)
        tokens = _normalize_tokens(text)
        ngram_counts: Counter[tuple[str, ...]] = Counter()
        for i in range(max(len(tokens) - 3, 0)):
            gram = tuple(tokens[i : i + 4])
            if all(len(w) <= 3 for w in gram):
                continue
            ngram_counts[gram] += 1

        repeated_grams = [(g, c) for g, c in ngram_counts.most_common(3) if c >= 3]
        for gram, count in repeated_grams:
            idx += 1
            phrase = " ".join(gram)
            issues.append(
                VerificationIssue(
                    id=f"style-rep-{idx}",
                    layer="style",
                    severity="low",
                    section_id=sec.id,
                    section_heading=sec.heading,
                    quoted_span=phrase,
                    description=f"4-word phrase \"{phrase}\" is repeated {count} times in '{sec.heading}'.",
                    suggested_action="Vary phrasing and lexical choices to avoid repetitive academic cadence.",
                )
            )

        # 2. Repetitive sentence openers (3+ consecutive sentences starting with identical first token)
        sentences = _split_sentences(text)
        run_start = 0
        for s_idx in range(1, len(sentences) + 1):
            prev_first = (_normalize_tokens(sentences[s_idx - 1])[:1] or [""])[0]
            curr_first = (_normalize_tokens(sentences[s_idx])[:1] or [""])[0] if s_idx < len(sentences) else ""
            if s_idx == len(sentences) or curr_first != prev_first or not prev_first:
                run_len = s_idx - run_start
                if run_len >= 3 and prev_first:
                    idx += 1
                    issues.append(
                        VerificationIssue(
                            id=f"style-opener-{idx}",
                            layer="style",
                            severity="low",
                            section_id=sec.id,
                            section_heading=sec.heading,
                            quoted_span=sentences[run_start][:160],
                            description=f"{run_len} consecutive sentences in '{sec.heading}' open with \"{prev_first}\".",
                            suggested_action="Vary sentence openings and syntactic structures across paragraphs.",
                        )
                    )
                run_start = s_idx

        # 3. Generic / cliché academic filler lexicon (EN + UK)
        lowered_clean = " ".join(tokens)
        for filler in _FILLER_PHRASES_EN + _FILLER_PHRASES_UK:
            if filler in lowered_clean:
                idx += 1
                issues.append(
                    VerificationIssue(
                        id=f"style-filler-{idx}",
                        layer="style",
                        severity="medium",
                        section_id=sec.id,
                        section_heading=sec.heading,
                        quoted_span=filler,
                        description=f"Generic boilerplate phrase detected: \"{filler}\".",
                        suggested_action="Replace vague introductory clichés with specific thesis framing or empirical context.",
                    )
                )

        # 4. Target word-count imbalance check
        if sec.target_words and sec.target_words >= 100:
            ratio = sec.word_count / sec.target_words
            if ratio < 0.5 or ratio > 1.75:
                idx += 1
                issues.append(
                    VerificationIssue(
                        id=f"style-len-{idx}",
                        layer="style",
                        severity="medium" if ratio < 0.5 else "low",
                        section_id=sec.id,
                        section_heading=sec.heading,
                        description=(
                            f"Section length imbalance: '{sec.heading}' is {sec.word_count} words vs target {sec.target_words} words."
                        ),
                        suggested_action=(
                            "Expand key arguments with source evidence" if ratio < 0.5 else "Tighten verbose passages toward the target word budget."
                        ),
                    )
                )

    return issues


async def audit_claims_and_terminology(
    db: Session,
    draft: WritingDraft,
    sections: list[DraftSection],
) -> tuple[list[VerificationIssue], str | None, int, int, float, int, int]:
    """Layer C: structured LLM scan (evaluation role) for unsupported factual claims & terminology consistency."""
    drafted_sections = [s for s in sections if (s.content_markdown or "").strip()]
    if not drafted_sections:
        return [], None, 0, 0, 0.0, 0, 0

    config = resolve_model_for_role(db, "evaluation")
    section_blocks = "\n\n".join(
        f"[SECTION id={s.id} | heading={s.heading}]\n{(s.content_markdown or '')[:4500]}"
        for s in drafted_sections
    )

    system_prompt = (
        "You are an uncompromising academic verification auditor.\n"
        "Inspect the provided draft sections for TWO issues:\n"
        "1. unsupported_claims: Empirical findings, statistics, specific historical dates, or named theoretical models lacking a [@source_id] citation in the same or immediately adjacent sentence.\n"
        "2. terminology_inconsistencies: Key technical concepts translated or named inconsistently across sections.\n"
        "IMPORTANT: Quote verbatim spans from the section. Never invent sources.\n"
        'Return strict JSON: {"unsupported_claims": [{"section_id": "uuid", "quoted_span": "...", "reason": "...", "suggested_action": "...", "severity": "high"}], '
        '"terminology_inconsistencies": [{"section_id": "uuid", "term_a": "...", "term_b": "...", "description": "...", "suggested_action": "..."}]}.'
    )
    user_prompt = (
        f"Draft Title: {draft.title} | Mode: {draft.writing_mode}\n\n"
        f"{section_blocks}"
    )

    try:
        audit_res, meta = await generate_structured(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            config=config,
            schema_model=VerificationClaimAudit,
        )
    except Exception as exc:
        logger.warning("LLM verification audit fallback triggered: %s", exc)
        return (
            [
                VerificationIssue(
                    id="claim-fallback-1",
                    layer="claims",
                    severity="low",
                    description=f"Automated claim/terminology LLM pass could not complete ({type(exc).__name__}); deterministic similarity, citation, and style checks completed normally.",
                    suggested_action="Verify AI provider connectivity in AI Settings and re-run diagnostics if needed.",
                )
            ],
            config.model_name,
            0,
            0,
            0.0,
            0,
            0,
        )

    sec_by_id = {s.id: s for s in drafted_sections}
    issues: list[VerificationIssue] = []

    for i, item in enumerate(audit_res.unsupported_claims, start=1):
        sec = sec_by_id.get(item.section_id)
        issues.append(
            VerificationIssue(
                id=f"claim-{i}",
                layer="claims",
                severity=item.severity,
                section_id=sec.id if sec else None,
                section_heading=sec.heading if sec else None,
                quoted_span=item.quoted_span[:220],
                description=item.reason,
                suggested_action=item.suggested_action,
            )
        )

    for j, term in enumerate(audit_res.terminology_inconsistencies, start=1):
        sec = sec_by_id.get(term.section_id)
        issues.append(
            VerificationIssue(
                id=f"term-{j}",
                layer="claims",
                severity="medium",
                section_id=sec.id if sec else None,
                section_heading=sec.heading if sec else None,
                quoted_span=f"{term.term_a} / {term.term_b}",
                description=term.description,
                suggested_action=term.suggested_action,
            )
        )

    return (
        issues,
        meta.get("model_used"),
        int(meta.get("prompt_tokens", 0) or 0),
        int(meta.get("completion_tokens", 0) or 0),
        float(meta.get("estimated_cost_usd", 0.0) or 0.0),
        len(audit_res.unsupported_claims),
        len(audit_res.terminology_inconsistencies),
    )


async def run_draft_verification(
    db: Session,
    draft: WritingDraft,
    payload: VerifyDraftRequest,
) -> VerificationReport:
    """Execute the 4-layer verification audit on a draft and persist a VerificationReport snapshot."""
    project = db.get(Project, draft.project_id)
    assert project is not None

    sections = list(
        db.execute(
            select(DraftSection)
            .where(DraftSection.draft_id == draft.id)
            .order_by(DraftSection.section_order.asc())
        )
        .scalars()
        .all()
    )
    sources = list(
        db.execute(select(ProjectSource).where(ProjectSource.project_id == project.id))
        .scalars()
        .all()
    )
    documents = list(
        db.execute(select(ProjectDocument).where(ProjectDocument.project_id == project.id))
        .scalars()
        .all()
    )

    rules: UniversityRules | None = None
    if project.university_profile_id:
        profile = db.get(UniversityProfile, project.university_profile_id)
        if profile and profile.rules_json:
            rules = UniversityRules.model_validate(profile.rules_json)

    all_issues: list[VerificationIssue] = []
    similarity_matches: list[SimilarityMatch] = []
    citation_issue_count = 0
    style_warning_count = 0
    unsupported_claim_count = 0
    terminology_issue_count = 0
    online_checked = 0
    model_used: str | None = None
    prompt_tokens = 0
    completion_tokens = 0
    estimated_cost_usd = 0.0

    if payload.check_similarity:
        similarity_matches, sim_issues, online_checked = await analyze_similarity(
            sections,
            sources,
            documents,
            include_online_snippets=payload.include_online_snippets,
        )
        all_issues.extend(sim_issues)

    if payload.check_citations:
        cit_issues = audit_citations_and_profile(db, sections, draft, sources, rules)
        citation_issue_count = len(cit_issues)
        all_issues.extend(cit_issues)

    if payload.check_style:
        style_issues = analyze_style_and_repetition(sections)
        style_warning_count = len(style_issues)
        all_issues.extend(style_issues)

    if payload.check_claims:
        (
            claim_issues,
            model_used,
            prompt_tokens,
            completion_tokens,
            estimated_cost_usd,
            unsupported_claim_count,
            terminology_issue_count,
        ) = await audit_claims_and_terminology(db, draft, sections)
        all_issues.extend(claim_issues)

    online_note = f", {online_checked} online abstract snippets" if online_checked > 0 else ""
    scope_summary = (
        f"Checked against {len(sources)} project source(s), {len(documents)} uploaded document(s){online_note} "
        "— transparent local audit, not a Turnitin repository or authorship verdict."
    )[:255]

    summary = VerificationSummary(
        similarity_match_count=len(similarity_matches),
        citation_issue_count=citation_issue_count,
        unsupported_claim_count=unsupported_claim_count,
        terminology_issue_count=terminology_issue_count,
        style_warning_count=style_warning_count,
        total_issues=len(all_issues),
        checked_sources_count=len(sources),
        checked_documents_count=len(documents),
        online_snippets_checked=online_checked,
    )

    report = VerificationReport(
        project_id=project.id,
        draft_id=draft.id,
        scope_summary=scope_summary,
        summary_json=summary.model_dump(mode="json"),
        similarity_matches_json=[m.model_dump(mode="json") for m in similarity_matches],
        issues_json=[i.model_dump(mode="json") for i in all_issues],
        model_used=model_used,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_usd=estimated_cost_usd,
        created_at=datetime.now(timezone.utc),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def to_report_summary(report: VerificationReport) -> VerificationReportSummary:
    return VerificationReportSummary(
        id=report.id,
        project_id=report.project_id,
        draft_id=report.draft_id,
        scope_summary=report.scope_summary,
        summary=VerificationSummary.model_validate(report.summary_json or {}),
        model_used=report.model_used,
        prompt_tokens=report.prompt_tokens,
        completion_tokens=report.completion_tokens,
        estimated_cost_usd=report.estimated_cost_usd,
        created_at=report.created_at,
    )


def to_report_read(report: VerificationReport) -> VerificationReportRead:
    return VerificationReportRead(
        id=report.id,
        project_id=report.project_id,
        draft_id=report.draft_id,
        scope_summary=report.scope_summary,
        summary=VerificationSummary.model_validate(report.summary_json or {}),
        similarity_matches=[
            SimilarityMatch.model_validate(m) for m in (report.similarity_matches_json or [])
        ],
        issues=[VerificationIssue.model_validate(i) for i in (report.issues_json or [])],
        model_used=report.model_used,
        prompt_tokens=report.prompt_tokens,
        completion_tokens=report.completion_tokens,
        estimated_cost_usd=report.estimated_cost_usd,
        created_at=report.created_at,
    )
