from fastapi.testclient import TestClient


def test_local_user_profile_get_put_and_validation(client: TestClient) -> None:
    initial = client.get("/api/v1/profile")
    assert initial.status_code == 200
    data = initial.json()
    assert data["id"] == "default"
    assert data["default_academic_language"] == "uk"
    assert data["default_citation_style"] == "dstu-8302-2015"
    assert data["avatar_color"] == "aqua"

    updated = client.put(
        "/api/v1/profile",
        json={
            "display_name": "Олена Коваленко",
            "institution": "ДДПУ імені Івана Франка",
            "faculty_group": "Філологія · СОА-31",
            "default_academic_language": "en",
            "default_citation_style": "apa-7",
            "avatar_initials": "ок",
            "avatar_color": "emerald",
        },
    )
    assert updated.status_code == 200
    u = updated.json()
    assert u["display_name"] == "Олена Коваленко"
    assert u["institution"] == "ДДПУ імені Івана Франка"
    assert u["faculty_group"] == "Філологія · СОА-31"
    assert u["default_academic_language"] == "en"
    assert u["default_citation_style"] == "apa-7"
    assert u["avatar_initials"] == "ОК"
    assert u["avatar_color"] == "emerald"

    # Persistence check across second GET
    reloaded = client.get("/api/v1/profile").json()
    assert reloaded["display_name"] == "Олена Коваленко"
    assert reloaded["avatar_color"] == "emerald"

    # Invalid literal validation
    invalid = client.put(
        "/api/v1/profile",
        json={
            "default_academic_language": "fr",
            "default_citation_style": "unknown",
            "avatar_color": "neon",
        },
    )
    assert invalid.status_code == 422
