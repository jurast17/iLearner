from typing import Any
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.schemas.verification import (
    LLMClaimFinding,
    LLMTerminologyFinding,
    VerificationClaimAudit,
)


def _seed_project_with_profile_sources_and_draft(client: TestClient) -> tuple[str, str, str, str]:
    proj = client.post(
        "/api/v1/projects",
        json={
            "title": "Verification Test Project",
            "academic_mode": "coursework",
            "language": "uk",
        },
    ).json()
    project_id = proj["id"]

    # Attach University Profile requiring >= 2 sources & excluding .ru
    profile = client.post(
        "/api/v1/profiles",
        json={
            "name": "DDPU Strict Profile",
            "academic_mode": "coursework",
            "attach_to_project_id": project_id,
            "rules": {
                "source_requirements": {"min_total_sources": 2, "min_foreign_sources": 1},
                "language_restrictions": {"allowed_languages": ["uk", "en"], "excluded_languages": ["ru"]},
                "domain_restrictions": {"excluded_domains": [".ru", "cyberleninka.ru"]},
            },
        },
    ).json()
    assert profile["id"]

    # Upload a local reference document with memorable overlap phrase
    doc_bytes = (
        "Методологія нейронного машинного перекладу дозволяє підвищити точність термінологічної узгодженості "
        "в наукових текстах англійської філології та знизити похибку передачі складних синтаксичних конструкцій."
    ).encode("utf-8")
    client.post(
        f"/api/v1/projects/{project_id}/documents",
        files={"file": ("reference_notes.txt", doc_bytes, "text/plain")},
    ).raise_for_status()

    # Add two saved verified sources (1 compliant EN, 1 restricted .ru domain to test profile audit)
    src_en = client.post(
        f"/api/v1/projects/{project_id}/sources",
        json={
            "title": "Neural Machine Translation Evaluation Methods",
            "authors": [{"family": "Kovacs", "given": "A."}],
            "publication_year": 2023,
            "language": "en",
            "abstract": "Transformer architectures improve long-range syntactic coherence across scholarly translation workflows.",
            "is_verified": True,
            "verification_source": "crossref",
            "csl_json": {"id": "s1", "type": "article-journal", "title": "Neural Machine Translation Evaluation Methods", "author": [{"family": "Kovacs", "given": "A."}], "issued": {"date-parts": [[2023]]}},
        },
    ).json()

    src_bad = client.post(
        f"/api/v1/projects/{project_id}/sources",
        json={
            "title": "Deprecated Russian Portal Article",
            "authors": [{"family": "Ivanov", "given": "P."}],
            "publication_year": 2020,
            "language": "ru",
            "url": "https://cyberleninka.ru/article/test",
            "is_verified": True,
            "verification_source": "manual",
            "csl_json": {"id": "s2", "type": "article-journal", "title": "Deprecated Russian Portal Article"},
        },
    ).json()

    draft = client.post(
        f"/api/v1/projects/{project_id}/drafts",
        json={"title": "Coursework Verification Draft", "writing_mode": "coursework", "citation_style": "dstu-8302-2015"},
    ).json()
    draft_id = draft["id"]

    updated = client.put(
        f"/api/v1/drafts/{draft_id}/outline",
        json={
            "sections": [
                {
                    "heading": "Розділ 1. Теоретичні основи",
                    "level": 1,
                    "target_words": 400,
                    "mapped_source_ids": [src_en["id"]],
                },
                {
                    "heading": "Розділ 2. Аналіз результатів",
                    "level": 1,
                    "target_words": 400,
                    "mapped_source_ids": [],
                },
            ]
        },
    ).json()
    sec1_id = updated["sections"][0]["id"]
    sec2_id = updated["sections"][1]["id"]

    # Populate section 1 with:
    # - Exact copied sentence from reference_notes.txt (similarity overlap)
    # - UK + EN generic filler phrases
    # - Repetitive 4-word phrase & repetitive openers
    # - Both valid [@src_en], invalid [@hallucinated-id], and restricted [@src_bad] citations
    sec1_text = (
        "У сучасному швидкозмінному світі дослідження мають велике значення. "
        "Методологія нейронного машинного перекладу дозволяє підвищити точність термінологічної узгодженості "
        "в наукових текстах англійської філології [@" + src_en["id"] + "]. "
        "Дослідження показує значний прогрес моделі перекладу. "
        "Дослідження показує повторення конструкцій у тексті. "
        "Дослідження показує потребу в кращій стилістиці. "
        "Аналіз корпусів текстів підтверджує точність нейронного машинного перекладу. "
        "Аналіз корпусів текстів демонструє перевагу підходу. "
        "Аналіз корпусів текстів залишається актуальним [@" + src_bad["id"] + "] [@missing-source-999]."
    )
    client.patch(f"/api/v1/sections/{sec1_id}", json={"content_markdown": sec1_text}).raise_for_status()

    # Section 2 >60 words with zero citations + EN filler
    sec2_text = (
        "In today's rapidly evolving world quantitative translation benchmarks show rapid progress across numerous academic disciplines "
        "and bilingual corpora evaluated by independent reviewers across multiple universities in Europe and North America over recent decades "
        "demonstrating clear measurable gains without adding explicit bibliographic citations anywhere in this entire empirical paragraph so far "
        "despite mentioning numerous experimental statistics across forty different datasets."
    )
    client.patch(f"/api/v1/sections/{sec2_id}", json={"content_markdown": sec2_text}).raise_for_status()

    return project_id, draft_id, sec1_id, sec2_id


def test_verification_layers_similarity_citations_style_and_claims(client: TestClient, monkeypatch: Any) -> None:
    project_id, draft_id, sec1_id, sec2_id = _seed_project_with_profile_sources_and_draft(client)

    mock_audit = VerificationClaimAudit(
        unsupported_claims=[
            LLMClaimFinding(
                section_id=sec2_id,
                quoted_span="forty different datasets",
                reason="Statistical dataset claim lacks a [@source_id] citation.",
                suggested_action="Add a verified source citation.",
                severity="high",
            )
        ],
        terminology_inconsistencies=[
            LLMTerminologyFinding(
                section_id=sec1_id,
                term_a="нейронний машинний переклад",
                term_b="нейромережевий переклад",
                description="Alternating Ukrainian translation terms across sections.",
                suggested_action="Standardize on one approved term.",
            )
        ],
    )
    monkeypatch.setattr(
        "app.services.verification_service.generate_structured",
        AsyncMock(
            return_value=(
                mock_audit,
                {
                    "model_used": "gemini/gemini-3.5-flash-lite",
                    "prompt_tokens": 120,
                    "completion_tokens": 60,
                    "estimated_cost_usd": 0.0002,
                },
            )
        ),
    )

    resp = client.post(
        f"/api/v1/drafts/{draft_id}/verify",
        json={
            "check_similarity": True,
            "check_citations": True,
            "check_claims": True,
            "check_style": True,
            "include_online_snippets": False,
        },
    )
    assert resp.status_code == 201
    report = resp.json()
    assert "not a Turnitin" in report["scope_summary"]
    assert report["summary"]["similarity_match_count"] >= 1
    assert report["summary"]["citation_issue_count"] >= 2
    assert report["summary"]["unsupported_claim_count"] == 1
    assert report["summary"]["terminology_issue_count"] == 1
    assert report["summary"]["style_warning_count"] >= 2

    layers_found = {i["layer"] for i in report["issues"]}
    assert {"similarity", "citations", "claims", "style"}.issubset(layers_found)

    # Verify history list, get, delete, and cascade delete on project
    hist = client.get(f"/api/v1/drafts/{draft_id}/verification-reports").json()
    assert len(hist) == 1
    report_id = hist[0]["id"]
    fetched = client.get(f"/api/v1/verification-reports/{report_id}")
    assert fetched.status_code == 200

    # Malformed/failing LLM claim audit gracefully recovers while preserving deterministic layers
    monkeypatch.setattr(
        "app.services.verification_service.generate_structured",
        AsyncMock(side_effect=ValueError("Malformed JSON")),
    )
    resp2 = client.post(f"/api/v1/drafts/{draft_id}/verify", json={})
    assert resp2.status_code == 201
    report2 = resp2.json()
    assert any(i["id"] == "claim-fallback-1" for i in report2["issues"])
    assert report2["summary"]["similarity_match_count"] >= 1

    # Delete first report explicitly
    del_resp = client.delete(f"/api/v1/verification-reports/{report_id}")
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/verification-reports/{report_id}").status_code == 404

    # Deleting project cascades remaining verification report
    rem_id = report2["id"]
    assert client.delete(f"/api/v1/projects/{project_id}").status_code == 204
    assert client.get(f"/api/v1/verification-reports/{rem_id}").status_code == 404
