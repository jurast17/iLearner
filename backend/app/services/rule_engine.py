from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse

from app.schemas.requirements import UniversityRules
from app.schemas.research import SourceCandidate

RUSSIAN_SPECIFIC_CHARS = frozenset("ыэъёЫЭЪЁ")


@dataclass
class FilterDecision:
    passed: bool
    reasons: list[str]


def _extract_hosts(candidate: SourceCandidate) -> list[str]:
    hosts: list[str] = []
    for raw_url in (candidate.url,):
        if not raw_url:
            continue
        parsed = urlparse(raw_url if "://" in raw_url else f"https://{raw_url}")
        if parsed.hostname:
            hosts.append(parsed.hostname.lower().strip("."))
    if candidate.venue and "." in candidate.venue:
        for token in candidate.venue.lower().split():
            cleaned = token.strip(".,;:/()[]")
            if "." in cleaned and " " not in cleaned:
                hosts.append(cleaned)
    return hosts


def _domain_matches(host: str, blocked_pattern: str) -> bool:
    pattern = blocked_pattern.lower().strip()
    if not pattern:
        return False
    if pattern.startswith("*."):
        pattern = pattern[1:]
    if pattern.startswith("."):
        return host.endswith(pattern) or host == pattern.lstrip(".")
    return host == pattern or host.endswith(f".{pattern}")


def _looks_russian_text(text: str | None) -> bool:
    if not text:
        return False
    return any(ch in RUSSIAN_SPECIFIC_CHARS for ch in text)


def evaluate_source_against_rules(
    candidate: SourceCandidate,
    rules: UniversityRules | None = None,
    *,
    min_year: int | None = None,
    max_year: int | None = None,
    allowed_languages_override: list[str] | None = None,
    source_types_override: list[str] | None = None,
) -> FilterDecision:
    """Deterministically evaluate a source candidate against profile and manual rules."""
    reasons: list[str] = []
    lang = (candidate.language or "").strip().lower()

    if rules is not None:
        excluded_langs = {item.strip().lower() for item in rules.language_restrictions.excluded_languages if item.strip()}
        allowed_langs = {item.strip().lower() for item in rules.language_restrictions.allowed_languages if item.strip()}

        if lang and lang in excluded_langs:
            reasons.append("language")
        elif "ru" in excluded_langs and (
            _looks_russian_text(candidate.title) or _looks_russian_text(candidate.venue)
        ):
            reasons.append("language")
        elif allowed_langs and lang and lang not in allowed_langs:
            reasons.append("language")

        excluded_domains = [d.strip().lower() for d in rules.domain_restrictions.excluded_domains if d.strip()]
        if excluded_domains:
            hosts = _extract_hosts(candidate)
            if any(_domain_matches(host, blocked) for host in hosts for blocked in excluded_domains):
                reasons.append("domain")
            elif any(
                blocked == ".рф" and "xn--p1ai" in host
                for host in hosts
                for blocked in excluded_domains
            ):
                reasons.append("domain")

        if rules.source_requirements.max_age_years is not None and candidate.publication_year is not None:
            current_year = datetime.now(timezone.utc).year
            profile_min_year = current_year - rules.source_requirements.max_age_years
            if candidate.publication_year < profile_min_year:
                reasons.append("year")

    if allowed_languages_override:
        manual_langs = {item.strip().lower() for item in allowed_languages_override if item.strip()}
        if manual_langs and lang and lang not in manual_langs:
            if "language" not in reasons:
                reasons.append("language")

    if min_year is not None and candidate.publication_year is not None and candidate.publication_year < min_year:
        if "year" not in reasons:
            reasons.append("year")

    if max_year is not None and candidate.publication_year is not None and candidate.publication_year > max_year:
        if "year" not in reasons:
            reasons.append("year")

    if source_types_override:
        allowed_types = {t.strip().lower() for t in source_types_override if t.strip()}
        if allowed_types and candidate.source_type.lower() not in allowed_types:
            reasons.append("source_type")

    return FilterDecision(passed=len(reasons) == 0, reasons=reasons)


def filter_candidates(
    candidates: list[SourceCandidate],
    rules: UniversityRules | None = None,
    *,
    min_year: int | None = None,
    max_year: int | None = None,
    allowed_languages_override: list[str] | None = None,
    source_types_override: list[str] | None = None,
) -> tuple[list[SourceCandidate], int, dict[str, int]]:
    """Filter candidate sources programmatically and return kept list + breakdown counts."""
    kept: list[SourceCandidate] = []
    filtered_out_count = 0
    breakdown: dict[str, int] = {}

    for candidate in candidates:
        decision = evaluate_source_against_rules(
            candidate,
            rules,
            min_year=min_year,
            max_year=max_year,
            allowed_languages_override=allowed_languages_override,
            source_types_override=source_types_override,
        )
        if decision.passed:
            kept.append(candidate)
        else:
            filtered_out_count += 1
            for reason in decision.reasons:
                breakdown[reason] = breakdown.get(reason, 0) + 1

    return kept, filtered_out_count, breakdown
