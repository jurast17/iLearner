import io
from typing import Any
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from pptx import Presentation as PptxReader
from pptx.util import Inches

from app.schemas.presentation import ChartSeries, SlideContent
from app.services.presentation_service import (
    GeneratedPresentationPlan,
    _GeneratedSlideItem,
    _PresentationDeckLLMOutput,
    _SectionCondensationOutput,
)


def _seed_project_for_deck(client: TestClient) -> tuple[str, str, str]:
    proj = client.post(
        "/api/v1/projects",
        json={
            "title": "Захист курсової роботи — Нейронний переклад",
            "academic_mode": "coursework",
            "language": "uk",
        },
    ).json()
    project_id = proj["id"]

    src = client.post(
        f"/api/v1/projects/{project_id}/sources",
        json={
            "title": "Transformer Translation Benchmarks",
            "authors": [{"family": "Vaswani", "given": "A."}],
            "publication_year": 2022,
            "language": "en",
            "is_verified": True,
            "verification_source": "crossref",
            "csl_json": {
                "id": "src-vaswani",
                "type": "article-journal",
                "title": "Transformer Translation Benchmarks",
                "author": [{"family": "Vaswani", "given": "A."}],
                "issued": {"date-parts": [[2022]]},
            },
        },
    ).json()

    draft = client.post(
        f"/api/v1/projects/{project_id}/drafts",
        json={"title": "Курсова робота", "writing_mode": "coursework", "citation_style": "dstu-8302-2015"},
    ).json()
    return project_id, draft["id"], src["id"]


def test_presentation_crud_validation_and_native_pptx_export(
    client: TestClient,
    monkeypatch: Any,
) -> None:
    project_id, draft_id, src_id = _seed_project_for_deck(client)

    mock_deck = _PresentationDeckLLMOutput(
        title="Захист курсової: Нейронний переклад",
        slides=[
            _GeneratedSlideItem(
                layout_type="title",
                title="Нейронний машинний переклад наукових текстів",
                content=SlideContent(subtitle="Захист курсової роботи • 2026"),
                speaker_notes="Шановна комісіє, представляю результати курсової роботи.",
                mapped_source_ids=[],
            ),
            _GeneratedSlideItem(
                layout_type="two_column",
                title="Актуальність та методи дослідження",
                content=SlideContent(
                    left_column=["Висока точність трансформерів [@" + src_id + "]"],
                    right_column=["Корпусний та порівняльний аналіз"],
                ),
                speaker_notes="У роботі поєднано корпусний та порівняльний аналіз.",
                mapped_source_ids=[src_id],
            ),
            _GeneratedSlideItem(
                layout_type="table",
                title="Порівняння якості перекладу",
                content=SlideContent(
                    table_headers=["Модель", "BLEU", "Точність термінів"],
                    table_rows=[["Baseline SMT", "24.5", "78%"], ["Transformer", "33.8", "91%"]],
                ),
                speaker_notes="Таблиця демонструє зростання BLEU на 9.3 пункти.",
            ),
            _GeneratedSlideItem(
                layout_type="chart",
                title="Динаміка точності за розділами",
                content=SlideContent(
                    chart_type="column",
                    chart_categories=["Вступ", "Теорія", "Практика"],
                    chart_series=[ChartSeries(name="BLEU Score", values=[26.0, 31.5, 34.2])],
                ),
                speaker_notes="Графік ілюструє стабільне зростання показника.",
            ),
            _GeneratedSlideItem(
                layout_type="key_takeaway",
                title="Головний висновок",
                content=SlideContent(takeaway_highlight="Нейронні моделі знижують кількість термінологічних помилок."),
                speaker_notes="Підсумок проведеного дослідження.",
            ),
            _GeneratedSlideItem(
                layout_type="references",
                title="Список використаних джерел",
                content=SlideContent(),
                speaker_notes="",
                mapped_source_ids=[src_id],
            ),
        ],
    )

    monkeypatch.setattr(
        "app.services.presentation_service.generate_structured",
        AsyncMock(return_value=(mock_deck, {"model_used": "gemini/gemini-3.5-flash-lite"})),
    )

    gen_resp = client.post(
        f"/api/v1/projects/{project_id}/presentations/generate",
        json={
            "draft_id": draft_id,
            "presentation_type": "coursework_defense",
            "theme": "classic_navy",
            "content_density": "concise",
            "target_slide_count": 6,
            "include_speaker_notes": True,
            "include_citations": True,
            "include_tables_and_charts": True,
        },
    )
    assert gen_resp.status_code == 201
    deck = gen_resp.json()
    pres_id = deck["id"]
    assert len(deck["slides"]) == 6
    assert deck["theme"] == "classic_navy"

    # Theme update without regenerating content
    patch_pres = client.patch(
        f"/api/v1/presentations/{pres_id}",
        json={"theme": "modern_teal"},
    )
    assert patch_pres.status_code == 200
    assert patch_pres.json()["theme"] == "modern_teal"

    # Manual add slide triggers warning on broken [@id] & empty notes
    add_resp = client.post(
        f"/api/v1/presentations/{pres_id}/slides",
        json={
            "title": "Додатковий слайд",
            "layout_type": "bullets",
            "content": {"bullets": ["Некоректне посилання [@missing-123]"]},
            "speaker_notes": "",
        },
    )
    assert add_resp.status_code == 201
    added_slide = add_resp.json()
    assert len(added_slide["warnings"]) >= 2

    # Edit & fix warnings on added slide
    edit_resp = client.patch(
        f"/api/v1/slides/{added_slide['id']}",
        json={
            "content": {"bullets": ["Оновлена теза [@" + src_id + "]"]},
            "speaker_notes": "Коментар доповідача до додаткового слайду.",
        },
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["warnings"] == []

    # Single-slide regenerate via mocked LLM
    monkeypatch.setattr(
        "app.services.presentation_service.generate_structured",
        AsyncMock(
            return_value=(
                _GeneratedSlideItem(
                    layout_type="bullets",
                    title="Дякую за увагу!",
                    content=SlideContent(bullets=["Запитання та обговорення"]),
                    speaker_notes="Готовий відповісти на запитання комісії.",
                ),
                {"model_used": "gemini/gemini-3.5-flash-lite"},
            )
        ),
    )
    regen_resp = client.post(
        f"/api/v1/slides/{added_slide['id']}/regenerate",
        json={"instruction": "Make it a Q&A closing slide in Ukrainian"},
    )
    assert regen_resp.status_code == 200
    assert regen_resp.json()["title"] == "Дякую за увагу!"

    # Reorder slides & delete one redundant slide (keep closing slide)
    all_ids = [s["id"] for s in deck["slides"]] + [added_slide["id"]]
    reorder_resp = client.put(
        f"/api/v1/presentations/{pres_id}/slides/reorder",
        json={"slide_ids": all_ids},
    )
    assert reorder_resp.status_code == 200

    # Export PPTX & inspect rendered binary with python-pptx
    export_resp = client.post(f"/api/v1/presentations/{pres_id}/export/pptx")
    assert export_resp.status_code == 200
    assert (
        export_resp.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    )
    pptx_bytes = export_resp.content
    assert len(pptx_bytes) > 10000

    prs = PptxReader(io.BytesIO(pptx_bytes))
    assert abs(prs.slide_width - Inches(13.333)) < 10000
    assert abs(prs.slide_height - Inches(7.5)) < 10000
    assert len(prs.slides) == 7

    # Title slide has Cyrillic title & speaker notes, no slide number '1' footer
    s0_texts = [sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame]
    assert any("Нейронний машинний переклад" in txt for txt in s0_texts)
    assert "Шановна комісіє" in prs.slides[0].notes_slide.notes_text_frame.text
    assert "1" not in s0_texts

    # Two-column slide resolves [@src_id] -> no raw [@...] token remains, and has slide number '2'
    s1_texts = [sh.text_frame.text for sh in prs.slides[1].shapes if sh.has_text_frame]
    assert not any("[@" in txt for txt in s1_texts)
    assert "2" in s1_texts

    # Table slide contains native table with 3 rows (header + 2 data)
    tables = [sh.table for sh in prs.slides[2].shapes if sh.has_table]
    assert len(tables) == 1
    assert len(tables[0].rows) == 3

    # Chart slide contains native chart
    charts = [sh.chart for sh in prs.slides[3].shapes if sh.has_chart]
    assert len(charts) == 1

    # References slide includes Vaswani source formatted
    s5_texts = "\n".join(sh.text_frame.text for sh in prs.slides[5].shapes if sh.has_text_frame)
    assert "Transformer Translation Benchmarks" in s5_texts

    # Slide delete re-indexes cleanly; project delete cascades presentation
    assert client.delete(f"/api/v1/slides/{added_slide['id']}").status_code == 204
    detail_after = client.get(f"/api/v1/presentations/{pres_id}").json()
    assert len(detail_after["slides"]) == 6

    assert client.delete(f"/api/v1/projects/{project_id}").status_code == 204
    assert client.get(f"/api/v1/presentations/{pres_id}").status_code == 404


def _seed_written_paper(client: TestClient, *, body_multiplier: int = 1) -> tuple[str, str, str]:
    project_id, draft_id, src_id = _seed_project_for_deck(client)
    intro_body = (
        f"Актуальність нейронного машинного перекладу підтверджено численними дослідженнями [@{src_id}]. "
        "Метою роботи є підвищення точності термінологічного перекладу наукових текстів. "
    ) * body_multiplier
    concl_body = (
        f"За результатами експериментів точність досягла 91% у порівнянні з базовою моделлю [@{src_id}]. "
        "Висновки засвідчують практичну цінність запропонованої архітектури."
    ) * body_multiplier

    outline = client.put(
        f"/api/v1/drafts/{draft_id}/outline",
        json={
            "sections": [
                {
                    "heading": "Вступ",
                    "level": 1,
                    "instructions": "Описати актуальність і мету",
                    "target_words": 400,
                    "mapped_source_ids": [src_id],
                },
                {
                    "heading": "Висновки та результати",
                    "level": 1,
                    "instructions": "Підсумувати результати",
                    "target_words": 400,
                    "mapped_source_ids": [src_id],
                },
            ]
        },
    ).json()
    sec1_id = outline["sections"][0]["id"]
    sec2_id = outline["sections"][1]["id"]
    assert (
        client.patch(f"/api/v1/sections/{sec1_id}", json={"content_markdown": intro_body}).status_code
        == 200
    )
    assert (
        client.patch(f"/api/v1/sections/{sec2_id}", json={"content_markdown": concl_body}).status_code
        == 200
    )
    return project_id, draft_id, src_id


def test_generate_presentation_from_paper_and_export_pptx(
    client: TestClient,
    monkeypatch: Any,
) -> None:
    project_id, draft_id, src_id = _seed_written_paper(client)

    captured_user_prompts: list[str] = []

    async def fake_structured(*, messages: list[dict[str, str]], **_kwargs: Any) -> Any:
        captured_user_prompts.append(messages[-1]["content"])
        plan = GeneratedPresentationPlan(
            title="Захист дослідження: Нейронний переклад",
            slides=[
                _GeneratedSlideItem(
                    layout_type="title",
                    title="Нейронний переклад наукових текстів",
                    content=SlideContent(subtitle="Захист курсової роботи"),
                    speaker_notes="Добрий день, шановні члени комісії.",
                ),
                _GeneratedSlideItem(
                    layout_type="bullets",
                    title="Актуальність та мета роботи",
                    content=SlideContent(bullets=[f"Зростання точності до 91% [@{src_id}]"]),
                    speaker_notes="У першому розділі обґрунтовано актуальність.",
                    mapped_source_ids=[src_id],
                ),
            ],
        )
        return (
            plan,
            {
                "model_used": "gemini/gemini-3.5-flash-lite",
                "prompt_tokens": 320,
                "completion_tokens": 180,
                "estimated_cost_usd": 0.0002,
            },
        )

    monkeypatch.setattr("app.services.presentation_service.generate_structured", fake_structured)

    resp = client.post(
        f"/api/v1/projects/{project_id}/presentations/generate-from-paper",
        json={
            "draft_id": draft_id,
            "presentation_type": "coursework_defense",
            "target_slide_count": 8,
            "language": "uk",
            "theme": "classic_navy",
            "content_density": "concise",
            "include_speaker_notes": True,
            "include_citations": True,
            "include_tables_and_charts": True,
            "custom_instructions": "Focus on empirical accuracy gains",
        },
    )
    assert resp.status_code == 201
    deck = resp.json()
    assert deck["draft_id"] == draft_id
    assert deck["prompt_tokens"] == 320
    assert deck["completion_tokens"] == 180
    assert deck["was_condensed"] is False
    assert "Focus on empirical accuracy gains" in captured_user_prompts[0]
    # Auto-appended localized references slide because sources were used across slides
    assert len(deck["slides"]) == 3
    ref_slide = deck["slides"][-1]
    assert ref_slide["layout_type"] == "references"
    assert ref_slide["title"] == "Список використаних джерел"
    assert any("Transformer Translation Benchmarks" in r for r in ref_slide["content"]["references"])

    export_resp = client.post(f"/api/v1/presentations/{deck['id']}/export/pptx")
    assert export_resp.status_code == 200
    prs = PptxReader(io.BytesIO(export_resp.content))
    assert len(prs.slides) == 3


def test_generate_presentation_from_paper_rejects_empty_draft(client: TestClient) -> None:
    project_id, draft_id, _src_id = _seed_project_for_deck(client)
    resp = client.post(
        f"/api/v1/projects/{project_id}/presentations/generate-from-paper",
        json={"draft_id": draft_id},
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == "empty_draft"


def test_generate_presentation_strips_and_flags_hallucinated_source_ids(
    client: TestClient,
    monkeypatch: Any,
) -> None:
    project_id, draft_id, src_id = _seed_written_paper(client)
    fake_id = "fake-source-9999"

    plan = GeneratedPresentationPlan(
        title="Deck With Flagged Source",
        slides=[
            _GeneratedSlideItem(
                layout_type="bullets",
                title="Findings",
                content=SlideContent(bullets=[f"Validated insight [@{src_id}]"]),
                speaker_notes="Notes referencing verified and unverified IDs.",
                mapped_source_ids=[src_id, fake_id],
            )
        ],
    )
    monkeypatch.setattr(
        "app.services.presentation_service.generate_structured",
        AsyncMock(return_value=(plan, {"model_used": "gemini/gemini-3.5-flash-lite"})),
    )

    resp = client.post(
        f"/api/v1/projects/{project_id}/presentations/generate-from-paper",
        json={"draft_id": draft_id, "language": "en"},
    )
    assert resp.status_code == 201
    deck = resp.json()
    assert deck["flagged_source_ids"] == [fake_id]
    first_slide = deck["slides"][0]
    assert first_slide["mapped_source_ids"] == [src_id]
    assert any(fake_id in w for w in first_slide["warnings"])


def test_generate_presentation_repairs_malformed_llm_json(
    client: TestClient,
    monkeypatch: Any,
) -> None:
    project_id, draft_id, src_id = _seed_written_paper(client)

    repaired_plan = GeneratedPresentationPlan(
        title="Repaired Deck",
        slides=[
            _GeneratedSlideItem(
                layout_type="title",
                title="Recovered Title",
                content=SlideContent(subtitle="Defense"),
                speaker_notes="Recovered presentation opening.",
                mapped_source_ids=[src_id],
            )
        ],
    )
    mock_calls = AsyncMock(
        side_effect=[
            ValueError("Model response did not contain a valid JSON object."),
            (repaired_plan, {"model_used": "gemini/gemini-3.5-flash-lite", "prompt_tokens": 50, "completion_tokens": 25}),
        ]
    )
    monkeypatch.setattr("app.services.presentation_service.generate_structured", mock_calls)

    resp = client.post(
        f"/api/v1/projects/{project_id}/presentations/generate-from-paper",
        json={"draft_id": draft_id, "language": "en"},
    )
    assert resp.status_code == 201
    assert mock_calls.await_count == 2
    assert resp.json()["title"] == "Repaired Deck"


def test_generate_presentation_condenses_long_paper(
    client: TestClient,
    monkeypatch: Any,
) -> None:
    # 130x pushes combined written text past 35,000 characters
    project_id, draft_id, src_id = _seed_written_paper(client, body_multiplier=130)

    async def fake_long_structured(*, schema_model: Any, messages: list[dict[str, str]], **_kwargs: Any) -> Any:
        if schema_model is _SectionCondensationOutput:
            return (
                _SectionCondensationOutput(
                    key_points=["Стиснутий аргумент розділу"],
                    methods_or_findings=["Порівняння точності"],
                    numeric_data=["91%"],
                    cited_source_ids=[src_id],
                ),
                {"model_used": "gemini/gemini-3.5-flash-lite", "prompt_tokens": 100, "completion_tokens": 40, "estimated_cost_usd": 0.0001},
            )
        final_user = messages[-1]["content"]
        assert "Condensed Digest" in final_user
        assert "Висновки та результати" in final_user
        return (
            GeneratedPresentationPlan(
                title="Condensed Long Paper Deck",
                slides=[
                    _GeneratedSlideItem(
                        layout_type="bullets",
                        title="Висновки з усієї роботи",
                        content=SlideContent(bullets=[f"Точність досягла 91% [@{src_id}]"]),
                        speaker_notes="Повний підсумок довгої роботи без втрати фінальних висновків.",
                        mapped_source_ids=[src_id],
                    )
                ],
            ),
            {"model_used": "gemini/gemini-3.5-flash-lite", "prompt_tokens": 200, "completion_tokens": 90, "estimated_cost_usd": 0.0002},
        )

    monkeypatch.setattr("app.services.presentation_service.generate_structured", fake_long_structured)

    resp = client.post(
        f"/api/v1/projects/{project_id}/presentations/generate-from-paper",
        json={"draft_id": draft_id},
    )
    assert resp.status_code == 201
    deck = resp.json()
    assert deck["was_condensed"] is True
    # 2 sections condensed (200p/80c) + final synthesis (200p/90c) = 400p / 170c
    assert deck["prompt_tokens"] == 400
    assert deck["completion_tokens"] == 170
