import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.schemas.requirements import ConfidenceEntry, UniversityRules
from app.schemas.research import SourceCandidate
from app.services.requirements_service import _normalize_confidence_map, _prepare_guideline_text
from app.services.rule_engine import filter_candidates


def test_requirements_extraction_profiles_and_project_attachment(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
    monkeypatch,
) -> None:
    client, _session_factory, _storage_dir = test_env

    project = client.post(
        "/api/v1/projects",
        json={"title": "Coursework Philology", "academic_mode": "coursework", "language": "uk"},
    ).json()
    pid = project["id"]

    guideline_text = (
        "Методичні рекомендації до написання курсової роботи.\n"
        "Шрифт Times New Roman 14 пт, інтервал 1.5, поля: ліве 30 мм, праве 15 мм.\n"
        "Оформлення списку літератури згідно ДСТУ 8302:2015.\n"
        "Заборонено використовувати джерела мовою країни-агресора (ru) та домени .ru, .su, cyberleninka.ru."
    )
    upload = client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("metodychka.txt", guideline_text.encode("utf-8"), "text/plain")},
    )
    assert upload.status_code == 201
    doc_id = upload.json()["id"]

    fake_json = {
        "suggested_name": "DDPU Coursework — English Philology",
        "suggested_institution": "DDPU",
        "suggested_academic_mode": "coursework",
        "rules": {
            "document_structure": ["Вступ", "Розділ 1", "Розділ 2", "Висновки", "Список використаних джерел"],
            "formatting": {
                "font_family": "Times New Roman",
                "font_size_pt": 14,
                "line_spacing": 1.5,
                "margins_mm": {"top": 20, "bottom": 20, "left": 30, "right": 15},
                "alignment": "justify",
            },
            "citation_style": "dstu-8302-2015",
            "length_limits": {"min_pages": 25, "max_pages": 35, "min_words": None, "max_words": None},
            "source_requirements": {
                "min_total_sources": 20,
                "min_foreign_sources": 5,
                "max_age_years": 10,
                "required_source_types": ["journal-article"],
            },
            "language_restrictions": {"allowed_languages": ["uk", "en"], "excluded_languages": ["ru"]},
            "domain_restrictions": {"excluded_domains": [".ru", ".su", ".рф", "cyberleninka.ru"]},
            "submission_notes": None,
        },
        "confidence_map": {
            "citation_style": {
                "status": "explicit",
                "quote": "Оформлення списку літератури згідно ДСТУ 8302:2015.",
            },
            "length_limits": {
                "status": "inferred",
                "note": "Typical coursework length when omitted.",
            },
        },
    }

    async def fake_structured_completion(_prompt: str, _model_id: str, timeout_s: float = 180.0):
        del timeout_s
        yield json.dumps(fake_json)

    monkeypatch.setattr(
        "app.services.antigravity_service._ACP_CLIENT.stream_prompt",
        fake_structured_completion,
    )

    parsed_resp = client.post(
        f"/api/v1/projects/{pid}/parse-requirements",
        json={"project_document_id": doc_id},
    )
    assert parsed_resp.status_code == 200
    draft = parsed_resp.json()
    assert draft["suggested_name"] == "DDPU Coursework — English Philology"
    assert draft["rules"]["citation_style"] == "dstu-8302-2015"
    assert draft["confidence_map"]["citation_style"]["status"] == "explicit"
    assert draft["confidence_map"]["length_limits"]["status"] == "inferred"
    assert draft["confidence_map"]["submission_notes"]["status"] == "uncertain"

    # Save profile and attach to project
    saved_profile = client.post(
        "/api/v1/profiles",
        json={
            "name": draft["suggested_name"],
            "institution": draft["suggested_institution"],
            "academic_mode": "coursework",
            "source_document_id": doc_id,
            "rules": draft["rules"],
            "confidence_map": draft["confidence_map"],
            "is_reusable_template": True,
            "attach_to_project_id": pid,
        },
    )
    assert saved_profile.status_code == 201
    profile_id = saved_profile.json()["id"]

    proj_after = client.get(f"/api/v1/projects/{pid}").json()
    assert proj_after["university_profile_id"] == profile_id

    # Update profile
    patched = client.patch(
        f"/api/v1/profiles/{profile_id}",
        json={"name": "DDPU Updated Standard"},
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "DDPU Updated Standard"

    # Detach and delete profile
    detached = client.patch(f"/api/v1/projects/{pid}/profile", json={"university_profile_id": None})
    assert detached.status_code == 200
    assert detached.json()["university_profile_id"] is None

    deleted = client.delete(f"/api/v1/profiles/{profile_id}")
    assert deleted.status_code == 204


def test_rule_engine_deterministic_filtering() -> None:
    rules = UniversityRules.model_validate(
        {
            "source_requirements": {"max_age_years": 10},
            "language_restrictions": {"allowed_languages": ["uk", "en"], "excluded_languages": ["ru"]},
            "domain_restrictions": {"excluded_domains": [".ru", ".su", ".рф", "cyberleninka.ru"]},
        }
    )

    candidates = [
        SourceCandidate(
            title="Valid Ukrainian Study",
            language="uk",
            publication_year=2024,
            url="https://journal.ukma.edu.ua/article/1",
            is_verified=True,
            verification_source="openalex",
        ),
        SourceCandidate(
            title="Valid English Study",
            language="en",
            publication_year=2023,
            url="https://doi.org/10.1038/nature12373",
            is_verified=True,
            verification_source="crossref",
        ),
        SourceCandidate(
            title="Russian Language Tagged Source",
            language="ru",
            publication_year=2024,
            url="https://example.org/paper",
            is_verified=True,
            verification_source="openalex",
        ),
        SourceCandidate(
            title="Blocked Cyberleninka Domain",
            language="uk",
            publication_year=2024,
            url="https://cyberleninka.ru/article/n/example",
            is_verified=True,
            verification_source="openalex",
        ),
        SourceCandidate(
            title="Blocked RU TLD Subdomain",
            language="en",
            publication_year=2024,
            url="https://elibrary.msu.ru/paper",
            is_verified=True,
            verification_source="openalex",
        ),
        SourceCandidate(
            title="Исследование с буквой ы и э без тега языка",
            language=None,
            publication_year=2024,
            url="https://example.com/no-lang",
            is_verified=True,
            verification_source="crossref",
        ),
        SourceCandidate(
            title="Too Old Study",
            language="en",
            publication_year=2005,
            url="https://example.org/old",
            is_verified=True,
            verification_source="openalex",
        ),
    ]

    kept, filtered_out, breakdown = filter_candidates(candidates, rules)
    assert [c.title for c in kept] == ["Valid Ukrainian Study", "Valid English Study"]
    assert filtered_out == 5
    assert breakdown["language"] >= 2
    assert breakdown["domain"] >= 2
    assert breakdown["year"] >= 1


def test_normalize_confidence_map_safeguards() -> None:
    rules_incomplete = UniversityRules.model_validate(
        {
            "formatting": {
                "margins_mm": {"top": None, "bottom": None, "left": 30, "right": 15},
            },
            "domain_restrictions": {"excluded_domains": []},
        }
    )
    raw_map = {
        "domain_restrictions": ConfidenceEntry(status="explicit", quote="Prohibited domains."),
        "formatting.margins_mm": ConfidenceEntry(status="explicit", quote="Left 30 mm, right 15 mm."),
    }

    normalized = _normalize_confidence_map(raw_map, rules_incomplete)
    assert normalized["domain_restrictions"].status == "uncertain"
    assert "verify excluded domains manually" in (normalized["domain_restrictions"].note or "").lower()
    assert normalized["formatting.margins_mm"].status == "explicit"
    margins_note = normalized["formatting.margins_mm"].note or ""
    assert "top" in margins_note
    assert "bottom" in margins_note
    assert "left" not in margins_note

    rules_complete = UniversityRules.model_validate(
        {
            "formatting": {
                "margins_mm": {"top": 20, "bottom": 20, "left": 30, "right": 15},
            },
            "domain_restrictions": {"excluded_domains": [".ru", "cyberleninka.ru"]},
        }
    )
    raw_complete = {
        "domain_restrictions": ConfidenceEntry(status="explicit", quote="No .ru domains."),
        "formatting.margins_mm": ConfidenceEntry(status="explicit", quote="20/20/30/15 mm."),
    }
    normalized_complete = _normalize_confidence_map(raw_complete, rules_complete)
    assert normalized_complete["domain_restrictions"].status == "explicit"
    assert normalized_complete["formatting.margins_mm"].note is None


def test_guideline_truncation_preserves_head_and_tail_with_warning(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
    monkeypatch,
) -> None:
    prepared_short, trunc_short, warn_short = _prepare_guideline_text("Short guideline", max_chars=100)
    assert prepared_short == "Short guideline"
    assert trunc_short is False
    assert warn_short is None

    long_head = "OPENING_HEADER " + ("A" * 52000)
    long_tail = " APPENDIX_BIBLIOGRAPHY_DSTU_8302_2015"
    prepared_long, trunc_long, warn_long = _prepare_guideline_text(long_head + long_tail, max_chars=50000)
    assert trunc_long is True
    assert warn_long is not None and "omitted" in warn_long
    assert prepared_long.startswith("OPENING_HEADER")
    assert prepared_long.endswith("APPENDIX_BIBLIOGRAPHY_DSTU_8302_2015")
    assert "middle characters omitted" in prepared_long

    client, _session_factory, _storage_dir = test_env
    project = client.post("/api/v1/projects", json={"title": "Long Guideline"}).json()
    pid = project["id"]

    full_doc = ("START_SECTION " + ("X" * 55000) + " END_BIBLIOGRAPHY_RULE").encode("utf-8")
    doc_id = client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("long_metodychka.txt", full_doc, "text/plain")},
    ).json()["id"]

    seen_prompts: list[str] = []

    async def fake_structured(prompt_text: str, _model_id: str, timeout_s: float = 180.0):
        del timeout_s
        seen_prompts.append(prompt_text)
        yield json.dumps({"rules": {}})

    monkeypatch.setattr("app.services.antigravity_service._ACP_CLIENT.stream_prompt", fake_structured)
    resp = client.post(
        f"/api/v1/projects/{pid}/parse-requirements",
        json={"project_document_id": doc_id},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["was_truncated"] is True
    assert body["truncation_warning"] is not None
    assert "START_SECTION" in seen_prompts[0]
    assert "END_BIBLIOGRAPHY_RULE" in seen_prompts[0]
