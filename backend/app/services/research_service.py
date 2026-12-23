import asyncio
import html
import re
from typing import Any

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.research_provider import ResearchProviderConfig
from app.schemas.research import AuthorSchema, PeerReviewStatus, SourceCandidate
from app.services.ai_service import generate_structured, resolve_model_for_role
from app.services.crypto_service import decrypt_secret
from app.utils.errors import AppError

OPENALEX_BASE_URL = "https://api.openalex.org"
CROSSREF_BASE_URL = "https://api.crossref.org"

_TAG_RE = re.compile(r"<[^>]+>")


class _QueryExpansionSchema(BaseModel):
    queries: list[str] = Field(default_factory=list)


def normalize_doi(raw_doi: str | None) -> str | None:
    if not raw_doi:
        return None
    cleaned = raw_doi.strip()
    for prefix in (
        "https://doi.org/",
        "http://doi.org/",
        "https://dx.doi.org/",
        "http://dx.doi.org/",
        "doi:",
        "DOI:",
    ):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip()
    return cleaned or None


def strip_jats_html(raw: str | None) -> str | None:
    if not raw:
        return None
    text = html.unescape(_TAG_RE.sub(" ", raw))
    collapsed = " ".join(text.split())
    return collapsed or None


def reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str | None:
    if not inverted_index or not isinstance(inverted_index, dict):
        return None
    positions: list[tuple[int, str]] = []
    for word, idx_list in inverted_index.items():
        if not isinstance(idx_list, list):
            continue
        for pos in idx_list:
            if isinstance(pos, int):
                positions.append((pos, word))
    if not positions:
        return None
    positions.sort(key=lambda item: item[0])
    return " ".join(word for _pos, word in positions).strip() or None


def _split_author_name(full_name: str) -> AuthorSchema:
    parts = [p for p in full_name.strip().split() if p]
    if not parts:
        return AuthorSchema(family="Unknown", given="")
    if len(parts) == 1:
        return AuthorSchema(family=parts[0], given="")
    return AuthorSchema(family=parts[-1], given=" ".join(parts[:-1]))


def _map_openalex_type(work_type: str | None) -> str:
    mapping = {
        "article": "journal-article",
        "journal-article": "journal-article",
        "book": "book",
        "book-chapter": "chapter",
        "dissertation": "thesis",
        "thesis": "thesis",
        "proceedings-article": "journal-article",
        "preprint": "journal-article",
    }
    return mapping.get((work_type or "").lower(), "journal-article")


def _map_crossref_type(work_type: str | None) -> str:
    mapping = {
        "journal-article": "journal-article",
        "proceedings-article": "journal-article",
        "book": "book",
        "monograph": "book",
        "book-chapter": "chapter",
        "dissertation": "thesis",
        "posted-content": "journal-article",
    }
    return mapping.get((work_type or "").lower(), "journal-article")


def build_csl_json(
    *,
    item_id: str,
    title: str,
    authors: list[AuthorSchema],
    publication_year: int | None,
    venue: str | None,
    doi: str | None,
    url: str | None,
    language: str | None,
    source_type: str,
    volume: str | None = None,
    issue: str | None = None,
    page: str | None = None,
    publisher: str | None = None,
) -> dict[str, Any]:
    csl: dict[str, Any] = {
        "id": item_id,
        "type": source_type or "article-journal",
        "title": title,
    }
    if source_type == "journal-article":
        csl["type"] = "article-journal"
    elif source_type == "webpage":
        csl["type"] = "webpage"

    if authors:
        csl["author"] = [
            {"literal": a.literal}
            if a.literal
            else {k: v for k, v in {"family": a.family, "given": a.given}.items() if v}
            for a in authors
        ]
    if publication_year is not None:
        csl["issued"] = {"date-parts": [[publication_year]]}
    if venue:
        csl["container-title"] = venue
    if doi:
        csl["DOI"] = doi
    if url:
        csl["URL"] = url
    if language:
        csl["language"] = language
    if volume:
        csl["volume"] = volume
    if issue:
        csl["issue"] = issue
    if page:
        csl["page"] = page
    if publisher:
        csl["publisher"] = publisher
    return csl


async def _request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    max_attempts: int = 3,
) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        try:
            resp = await client.request(method, url, params=params, headers=headers)
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt < max_attempts - 1:
                    retry_after = resp.headers.get("Retry-After")
                    delay = 0.5 * (2**attempt)
                    if retry_after:
                        try:
                            delay = min(float(retry_after), 5.0)
                        except ValueError:
                            pass
                    await asyncio.sleep(delay)
                    continue
            return resp
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if attempt < max_attempts - 1:
                await asyncio.sleep(0.4 * (2**attempt))
                continue
            raise
    assert last_exc is not None
    raise last_exc


def _get_research_configs(db: Session) -> tuple[str | None, str]:
    rows = db.execute(select(ResearchProviderConfig)).scalars().all()
    by_name = {r.provider_name: r for r in rows}

    openalex_key: str | None = None
    oa_row = by_name.get("openalex")
    if oa_row and oa_row.is_active and oa_row.encrypted_api_key:
        try:
            openalex_key = decrypt_secret(oa_row.encrypted_api_key)
        except ValueError:
            openalex_key = None

    crossref_email = "dev@ilearner.local"
    cr_row = by_name.get("crossref")
    if cr_row and cr_row.is_active and cr_row.contact_email:
        crossref_email = cr_row.contact_email.strip()

    return openalex_key, crossref_email


def _parse_openalex_work(work: dict[str, Any]) -> SourceCandidate | None:
    title = (work.get("display_name") or work.get("title") or "").strip()
    if not title:
        return None

    doi = normalize_doi(work.get("doi"))
    openalex_id = (work.get("id") or "").strip() or None
    if openalex_id and openalex_id.startswith("https://openalex.org/"):
        openalex_id = openalex_id.removeprefix("https://openalex.org/")

    authors: list[AuthorSchema] = []
    for authorship in (work.get("authorships") or [])[:25]:
        author_obj = authorship.get("author") or {}
        display_name = (author_obj.get("display_name") or "").strip()
        if display_name:
            authors.append(_split_author_name(display_name))

    primary_loc = work.get("primary_location") or {}
    source_obj = primary_loc.get("source") or {}
    venue = (source_obj.get("display_name") or "").strip() or None

    open_access = work.get("open_access") or {}
    url = (
        open_access.get("oa_url")
        or primary_loc.get("landing_page_url")
        or (f"https://doi.org/{doi}" if doi else None)
        or (f"https://openalex.org/{openalex_id}" if openalex_id else None)
    )

    source_type = _map_openalex_type(work.get("type"))
    is_in_doaj = source_obj.get("is_in_doaj")
    if source_type == "webpage":
        peer_review_status: PeerReviewStatus = "not_applicable"
    elif is_in_doaj is True:
        peer_review_status = "verified"
    else:
        peer_review_status = "unverified"

    biblio = work.get("biblio") or {}
    volume = str(biblio.get("volume")) if biblio.get("volume") else None
    issue = str(biblio.get("issue")) if biblio.get("issue") else None
    first_page = biblio.get("first_page")
    last_page = biblio.get("last_page")
    page = f"{first_page}-{last_page}" if first_page and last_page else (str(first_page) if first_page else None)

    pub_year = work.get("publication_year")
    language = (work.get("language") or "").strip().lower() or None
    abstract = reconstruct_openalex_abstract(work.get("abstract_inverted_index"))
    is_verified = bool(doi or openalex_id)

    csl_json = build_csl_json(
        item_id=doi or openalex_id or title[:40],
        title=title,
        authors=authors,
        publication_year=pub_year,
        venue=venue,
        doi=doi,
        url=url,
        language=language,
        source_type=source_type,
        volume=volume,
        issue=issue,
        page=page,
    )

    return SourceCandidate(
        doi=doi,
        openalex_id=openalex_id,
        title=title,
        authors=authors,
        publication_year=pub_year,
        venue=venue,
        language=language,
        source_type=source_type,
        url=url,
        abstract=abstract,
        is_verified=is_verified,
        verification_source="openalex",
        peer_review_status=peer_review_status,
        csl_json=csl_json,
    )


def _parse_crossref_work(item: dict[str, Any]) -> SourceCandidate | None:
    titles = item.get("title") or []
    title = (titles[0] if isinstance(titles, list) and titles else str(titles or "")).strip()
    if not title:
        return None

    doi = normalize_doi(item.get("DOI"))
    authors: list[AuthorSchema] = []
    for raw_author in (item.get("author") or [])[:25]:
        family = (raw_author.get("family") or "").strip()
        given = (raw_author.get("given") or "").strip()
        name = (raw_author.get("name") or "").strip()
        if family or given:
            authors.append(AuthorSchema(family=family, given=given))
        elif name:
            authors.append(AuthorSchema(family=name, given="", literal=name))

    pub_year: int | None = None
    for date_key in ("published-print", "published-online", "issued", "created"):
        parts = ((item.get(date_key) or {}).get("date-parts") or [[]])[0]
        if parts and isinstance(parts[0], int):
            pub_year = parts[0]
            break

    containers = item.get("container-title") or []
    venue = (containers[0] if isinstance(containers, list) and containers else None)
    if venue:
        venue = venue.strip() or None

    source_type = _map_crossref_type(item.get("type"))
    language = (item.get("language") or "").strip().lower() or None
    url = (item.get("URL") or (f"https://doi.org/{doi}" if doi else None))
    abstract = strip_jats_html(item.get("abstract"))
    volume = str(item.get("volume")) if item.get("volume") else None
    issue = str(item.get("issue")) if item.get("issue") else None
    page = str(item.get("page")) if item.get("page") else None
    publisher = str(item.get("publisher")) if item.get("publisher") else None

    csl_json = build_csl_json(
        item_id=doi or title[:40],
        title=title,
        authors=authors,
        publication_year=pub_year,
        venue=venue,
        doi=doi,
        url=url,
        language=language,
        source_type=source_type,
        volume=volume,
        issue=issue,
        page=page,
        publisher=publisher,
    )

    return SourceCandidate(
        doi=doi,
        openalex_id=None,
        title=title,
        authors=authors,
        publication_year=pub_year,
        venue=venue,
        language=language,
        source_type=source_type,
        url=url,
        abstract=abstract,
        is_verified=bool(doi),
        verification_source="crossref",
        peer_review_status="not_applicable" if source_type == "webpage" else "unverified",
        csl_json=csl_json,
    )


async def _search_openalex(
    client: httpx.AsyncClient,
    query: str,
    *,
    per_page: int,
    api_key: str | None,
) -> tuple[list[SourceCandidate], str | None]:
    if not api_key:
        return (
            [],
            "OpenAlex requires a free API key ($1/day free usage). Add your key in AI Settings -> Research APIs (https://openalex.org/settings/api) to enable OpenAlex search; showing Crossref results only.",
        )

    params: dict[str, Any] = {
        "search": query,
        "per-page": min(per_page, 25),
        "api_key": api_key,
    }

    try:
        resp = await _request_with_retry(client, "GET", f"{OPENALEX_BASE_URL}/works", params=params)
        if resp.status_code == 401 or resp.status_code == 403:
            return [], "OpenAlex rejected the configured API key. Please verify your key in AI Settings -> Research APIs."
        if resp.status_code == 429:
            return [], "OpenAlex daily quota or rate limit was reached. Please wait and try again later."
        if resp.status_code != 200:
            return [], f"OpenAlex returned HTTP {resp.status_code}."
        works = resp.json().get("results") or []
        parsed = [c for w in works if (c := _parse_openalex_work(w)) is not None]
        return parsed, None
    except Exception as exc:
        return [], f"OpenAlex search unavailable: {type(exc).__name__}"


async def _search_crossref(
    client: httpx.AsyncClient,
    query: str,
    *,
    rows: int,
    contact_email: str,
) -> tuple[list[SourceCandidate], str | None]:
    headers = {"User-Agent": f"iLearner/0.2.0 (mailto:{contact_email})"}
    params = {"query": query, "rows": min(rows, 20)}
    try:
        resp = await _request_with_retry(
            client, "GET", f"{CROSSREF_BASE_URL}/works", params=params, headers=headers
        )
        if resp.status_code != 200:
            return [], f"Crossref returned HTTP {resp.status_code}."
        items = (resp.json().get("message") or {}).get("items") or []
        parsed = [c for item in items if (c := _parse_crossref_work(item)) is not None]
        return parsed, None
    except Exception as exc:
        return [], f"Crossref search unavailable: {type(exc).__name__}"


def _deduplicate_candidates(candidates: list[SourceCandidate]) -> list[SourceCandidate]:
    seen_dois: dict[str, SourceCandidate] = {}
    seen_titles: dict[str, SourceCandidate] = {}
    ordered: list[SourceCandidate] = []

    for cand in candidates:
        doi_key = (cand.doi or "").lower().strip()
        title_key = f"{' '.join(cand.title.lower().split())}|{cand.publication_year or ''}"

        existing = seen_dois.get(doi_key) if doi_key else None
        if existing is None:
            existing = seen_titles.get(title_key)

        if existing is None:
            ordered.append(cand)
            if doi_key:
                seen_dois[doi_key] = cand
            seen_titles[title_key] = cand
        else:
            if not existing.abstract and cand.abstract:
                existing.abstract = cand.abstract
            if not existing.language and cand.language:
                existing.language = cand.language
            if not existing.openalex_id and cand.openalex_id:
                existing.openalex_id = cand.openalex_id
            if existing.peer_review_status == "unverified" and cand.peer_review_status == "verified":
                existing.peer_review_status = "verified"
    return ordered


async def expand_academic_queries(db: Session, topic_query: str) -> list[str]:
    """Use the configured Research/General LLM to suggest concise EN + UK search queries."""
    try:
        try:
            config = resolve_model_for_role(db, "research")
        except AppError:
            config = resolve_model_for_role(db, "general")
        result, _meta = await generate_structured(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Generate 2 concise academic literature search queries (one English, one Ukrainian) "
                        "for OpenAlex/Crossref based on the user's topic. Return JSON {\"queries\": [\"...\"]}."
                    ),
                },
                {"role": "user", "content": topic_query},
            ],
            config=config,
            schema_model=_QueryExpansionSchema,
        )
        cleaned = [q.strip() for q in result.queries if q.strip()]
        return cleaned[:2]
    except Exception:
        return []


async def search_academic_sources(
    db: Session,
    *,
    query: str,
    expand_queries: bool = False,
    max_results: int = 15,
) -> tuple[list[SourceCandidate], list[str], list[str]]:
    """Query OpenAlex and Crossref concurrently and return deduplicated verified candidates."""
    openalex_key, crossref_email = _get_research_configs(db)
    queries = [query.strip()]
    expanded: list[str] = []
    if expand_queries:
        expanded = await expand_academic_queries(db, query.strip())
        for extra in expanded:
            if extra.lower() not in {q.lower() for q in queries}:
                queries.append(extra)

    notices: list[str] = []
    all_candidates: list[SourceCandidate] = []

    async with httpx.AsyncClient(timeout=12.0) as client:
        tasks = []
        for idx, q in enumerate(queries):
            per_query = max_results if idx == 0 else max(5, max_results // 2)
            tasks.append(_search_openalex(client, q, per_page=per_query, api_key=openalex_key))
            tasks.append(_search_crossref(client, q, rows=max(5, per_query // 2), contact_email=crossref_email))

        outcomes = await asyncio.gather(*tasks)
        for batch, notice in outcomes:
            all_candidates.extend(batch)
            if notice and notice not in notices:
                notices.append(notice)

    deduped = _deduplicate_candidates(all_candidates)
    return deduped, expanded, notices


async def verify_doi_metadata(db: Session, raw_doi: str) -> SourceCandidate:
    """Resolve and verify a DOI via Crossref first, falling back to OpenAlex."""
    doi = normalize_doi(raw_doi)
    if not doi or "/" not in doi:
        raise AppError("Please enter a valid DOI (e.g., 10.1038/nature12373).", code="invalid_doi", status_code=400)

    openalex_key, crossref_email = _get_research_configs(db)
    headers = {"User-Agent": f"iLearner/0.2.0 (mailto:{crossref_email})"}

    async with httpx.AsyncClient(timeout=12.0) as client:
        # 1. Crossref authoritative lookup
        try:
            cr_resp = await _request_with_retry(
                client, "GET", f"{CROSSREF_BASE_URL}/works/{doi}", headers=headers
            )
            if cr_resp.status_code == 200:
                msg = cr_resp.json().get("message") or {}
                candidate = _parse_crossref_work(msg)
                if candidate is not None:
                    # Enrich language/DOAJ/abstract from OpenAlex when available
                    try:
                        oa_params = {"api_key": openalex_key} if openalex_key else None
                        oa_resp = await _request_with_retry(
                            client,
                            "GET",
                            f"{OPENALEX_BASE_URL}/works/https://doi.org/{doi}",
                            params=oa_params,
                        )
                        if oa_resp.status_code == 200:
                            oa_cand = _parse_openalex_work(oa_resp.json())
                            if oa_cand:
                                candidate.openalex_id = oa_cand.openalex_id
                                if not candidate.language and oa_cand.language:
                                    candidate.language = oa_cand.language
                                if not candidate.abstract and oa_cand.abstract:
                                    candidate.abstract = oa_cand.abstract
                                if oa_cand.peer_review_status == "verified":
                                    candidate.peer_review_status = "verified"
                    except Exception:
                        pass
                    return candidate
        except Exception:
            pass

        # 2. Fallback to OpenAlex by DOI
        try:
            oa_params = {"api_key": openalex_key} if openalex_key else None
            oa_resp = await _request_with_retry(
                client,
                "GET",
                f"{OPENALEX_BASE_URL}/works/https://doi.org/{doi}",
                params=oa_params,
            )
            if oa_resp.status_code == 200:
                oa_cand = _parse_openalex_work(oa_resp.json())
                if oa_cand is not None:
                    return oa_cand
        except Exception:
            pass

    raise AppError(f"DOI '{doi}' could not be verified on Crossref or OpenAlex.", code="doi_not_found", status_code=404)
