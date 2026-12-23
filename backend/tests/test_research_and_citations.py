from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.models.source import ProjectSource


def test_research_search_doi_verification_and_anti_fabrication(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
    monkeypatch,
) -> None:
    client, _session_factory, _storage_dir = test_env

    # Save an OpenAlex API key to verify it is passed via api_key param
    client.post(
        "/api/v1/research-providers",
        json={"provider_name": "openalex", "api_key": "oa_key_123456", "is_active": True},
    )

    project = client.post("/api/v1/projects", json={"title": "Research Pipeline"}).json()
    pid = project["id"]

    # Attach strict university profile excluding ru and .ru
    profile = client.post(
        "/api/v1/profiles",
        json={
            "name": "Strict UK/EN Profile",
            "academic_mode": "coursework",
            "rules": {
                "language_restrictions": {"allowed_languages": ["uk", "en"], "excluded_languages": ["ru"]},
                "domain_restrictions": {"excluded_domains": [".ru", "cyberleninka.ru"]},
                "source_requirements": {"max_age_years": 12},
            },
            "attach_to_project_id": pid,
        },
    )
    assert profile.status_code == 201

    openalex_calls = {"count": 0}

    async def fake_request(self, method: str, url: str, params=None, headers=None, **_kwargs):
        if "api.openalex.org/works/https://doi.org/" in url:
            return httpx.Response(
                200,
                json={
                    "id": "https://openalex.org/W999",
                    "doi": "https://doi.org/10.1038/nature12373",
                    "display_name": "Nanometre-scale thermometry in a living cell",
                    "publication_year": 2013,
                    "language": "en",
                    "type": "article",
                    "primary_location": {"source": {"display_name": "Nature", "is_in_doaj": False}},
                    "authorships": [{"author": {"display_name": "G. Kucsko"}}],
                },
                request=httpx.Request(method, url),
            )

        if "api.openalex.org/works" in url:
            assert params is not None
            assert params.get("api_key") == "oa_key_123456"
            openalex_calls["count"] += 1
            if openalex_calls["count"] == 1:
                return httpx.Response(
                    429,
                    headers={"Retry-After": "0.01"},
                    json={"error": "rate_limited"},
                    request=httpx.Request(method, url),
                )
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "https://openalex.org/W1",
                            "doi": "https://doi.org/10.1000/uk-study",
                            "display_name": "Цифрова трансформація освіти",
                            "publication_year": 2024,
                            "language": "uk",
                            "type": "article",
                            "primary_location": {
                                "landing_page_url": "https://journal.edu.ua/paper1",
                                "source": {"display_name": "Освіта України", "is_in_doaj": True},
                            },
                            "authorships": [{"author": {"display_name": "Олександр Коваленко"}}],
                            "abstract_inverted_index": {"Digital": [0], "education": [1], "framework.": [2]},
                        },
                        {
                            "id": "https://openalex.org/W2",
                            "doi": "https://doi.org/10.1000/ru-blocked",
                            "display_name": "Заблокированная статья",
                            "publication_year": 2024,
                            "language": "ru",
                            "type": "article",
                            "primary_location": {
                                "landing_page_url": "https://cyberleninka.ru/article/1",
                                "source": {"display_name": "Vestnik", "is_in_doaj": False},
                            },
                            "authorships": [{"author": {"display_name": "Ivanov I."}}],
                        },
                    ]
                },
                request=httpx.Request(method, url),
            )

        if "api.crossref.org/works/10.1038/nature12373" in url:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "DOI": "10.1038/nature12373",
                        "title": ["Nanometre-scale thermometry in a living cell"],
                        "author": [{"family": "Kucsko", "given": "G."}],
                        "issued": {"date-parts": [[2013]]},
                        "container-title": ["Nature"],
                        "type": "journal-article",
                    }
                },
                request=httpx.Request(method, url),
            )

        if "api.crossref.org/works" in url:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "items": [
                            {
                                "DOI": "10.1000/en-crossref",
                                "title": ["Evaluating Academic Writing Agents"],
                                "author": [{"family": "Smith", "given": "Elena"}],
                                "issued": {"date-parts": [[2023]]},
                                "container-title": ["Journal of AI Education"],
                                "language": "en",
                                "type": "journal-article",
                                "abstract": "<jats:p>Verified abstract text.</jats:p>",
                            }
                        ]
                    }
                },
                request=httpx.Request(method, url),
            )

        return httpx.Response(404, request=httpx.Request(method, url))

    monkeypatch.setattr("app.services.research_service.httpx.AsyncClient.request", fake_request)

    search_resp = client.post(
        f"/api/v1/projects/{pid}/research/search",
        json={"query": "academic writing AI", "apply_profile_rules": True},
    )
    assert search_resp.status_code == 200
    data = search_resp.json()
    assert data["filtered_out_count"] == 1
    assert data["applied_profile_name"] == "Strict UK/EN Profile"
    assert len(data["results"]) == 2
    uk_res = next(r for r in data["results"] if r["doi"] == "10.1000/uk-study")
    assert uk_res["abstract"] == "Digital education framework."
    assert uk_res["peer_review_status"] == "verified"
    en_res = next(r for r in data["results"] if r["doi"] == "10.1000/en-crossref")
    assert en_res["abstract"] == "Verified abstract text."
    assert en_res["peer_review_status"] == "unverified"

    # Verify DOI endpoint
    doi_resp = client.post(
        f"/api/v1/projects/{pid}/sources/verify-doi",
        json={"doi": "https://doi.org/10.1038/nature12373"},
    )
    assert doi_resp.status_code == 200
    assert doi_resp.json()["doi"] == "10.1038/nature12373"
    assert doi_resp.json()["is_verified"] is True

    # Anti-fabrication: manual source attempting to set is_verified=True is forced False / unverified
    manual = client.post(
        f"/api/v1/projects/{pid}/sources",
        json={
            "title": "Manual Textbook Entry",
            "authors": [{"family": "Doe", "given": "Jane"}],
            "publication_year": 2022,
            "is_verified": True,
            "verification_source": "manual",
            "peer_review_status": "verified",
        },
    )
    assert manual.status_code == 201
    assert manual.json()["is_verified"] is False
    assert manual.json()["peer_review_status"] == "unverified"


def test_openalex_without_key_returns_actionable_notice(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
    monkeypatch,
) -> None:
    client, _session_factory, _storage_dir = test_env
    project = client.post("/api/v1/projects", json={"title": "No OpenAlex Key"}).json()
    pid = project["id"]

    called_urls: list[str] = []

    async def fake_request(self, method: str, url: str, params=None, headers=None, **_kwargs):
        called_urls.append(url)
        if "api.crossref.org/works" in url:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "items": [
                            {
                                "DOI": "10.1000/cr-only",
                                "title": ["Crossref Fallback Study"],
                                "author": [{"family": "Ivanenko", "given": "O."}],
                                "issued": {"date-parts": [[2024]]},
                                "container-title": ["Academic Journal"],
                                "language": "uk",
                                "type": "journal-article",
                            }
                        ]
                    }
                },
                request=httpx.Request(method, url),
            )
        raise AssertionError(f"Unexpected HTTP call to {url}")

    monkeypatch.setattr("app.services.research_service.httpx.AsyncClient.request", fake_request)

    resp = client.post(
        f"/api/v1/projects/{pid}/research/search",
        json={"query": "academic journal", "apply_profile_rules": False},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert not any("openalex.org" in u for u in called_urls)
    assert len(data["results"]) == 1
    assert data["results"][0]["doi"] == "10.1000/cr-only"
    assert any("requires a free API key" in n for n in data["provider_notices"])


def test_citation_formatting_dstu_cyrillic_first_and_dynamic_style_switching(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
) -> None:
    client, session_factory, _storage_dir = test_env
    project = client.post("/api/v1/projects", json={"title": "Citation Formats"}).json()
    pid = project["id"]

    # Add Latin 4-author source FIRST, then Ukrainian Cyrillic 2-author source SECOND
    s1 = client.post(
        f"/api/v1/projects/{pid}/sources",
        json={
            "doi": "10.5555/3295222.3295349",
            "title": "Attention Is All You Need",
            "authors": [
                {"family": "Vaswani", "given": "Ashish"},
                {"family": "Shazeer", "given": "Noam"},
                {"family": "Parmar", "given": "Niki"},
                {"family": "Uszkoreit", "given": "Jakob"},
            ],
            "publication_year": 2017,
            "venue": "NeurIPS",
            "language": "en",
            "is_verified": True,
            "verification_source": "crossref",
        },
    )
    assert s1.status_code == 201

    s2 = client.post(
        f"/api/v1/projects/{pid}/sources",
        json={
            "doi": "10.1234/uk-ai",
            "title": "Методи академічного письма",
            "authors": [
                {"family": "Шевченко", "given": "Тарас"},
                {"family": "Коваленко", "given": "Ірина"},
            ],
            "publication_year": 2023,
            "venue": "Вісник університету",
            "language": "uk",
            "is_verified": True,
            "verification_source": "openalex",
        },
    )
    assert s2.status_code == 201

    # 1. DSTU 8302:2015: Cyrillic MUST appear before Latin; 4+ authors truncated with slash + et al.
    dstu = client.get(f"/api/v1/projects/{pid}/citations/format?style=dstu-8302-2015")
    assert dstu.status_code == 200
    entries = dstu.json()["entries"]
    assert len(entries) == 2
    assert "Шевченко" in entries[0]["bibliography"]
    assert entries[0]["in_text"] == "[1]"
    assert "Attention Is All You Need / A. Vaswani et al." in entries[1]["bibliography"]
    assert entries[1]["in_text"] == "[2]"

    # 2. Switch across APA 7, MLA, Chicago, Harvard dynamically without altering DB records
    for style in ("apa-7", "mla", "chicago", "harvard"):
        res = client.get(f"/api/v1/projects/{pid}/citations/format?style={style}")
        assert res.status_code == 200
        body = res.json()
        assert body["style"] == style
        assert len(body["entries"]) == 2
        assert len(body["bibliography_text"]) > 20

    with session_factory() as db:
        saved = db.query(ProjectSource).filter_by(project_id=pid).all()
        assert len(saved) == 2
        assert {s.title for s in saved} == {"Attention Is All You Need", "Методи академічного письма"}
