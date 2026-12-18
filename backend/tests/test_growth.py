"""Regression coverage for public artisan sharing and reusable campaigns."""

from auth import hash_password
from database import SessionLocal
from models import User, UserRole


def signup_artisan(client, email="artisan@example.com", **extra):
    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "Ama Mensah",
            "email": email,
            "password": "Passw0rd1",
            "role": "artisan",
            "category_id": 1,
            "phone": "0201112222",
            **extra,
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def admin_headers(client):
    with SessionLocal() as db:
        db.add(
            User(
                full_name="Admin",
                email="growth-admin@example.com",
                password_hash=hash_password("AdminPass1"),
                role=UserRole.admin,
            )
        )
        db.commit()

    token = client.post(
        "/api/auth/login",
        json={
            "email": "growth-admin@example.com",
            "password": "AdminPass1",
        },
    ).json()["access_token"]

    return {"Authorization": f"Bearer {token}"}


def test_public_slug_share_and_profile_view_tracking(client):
    signup_artisan(client)

    with SessionLocal() as db:
        from models import ArtisanProfile

        profile = db.query(ArtisanProfile).one()
        slug = profile.slug
        assert slug and slug.startswith("ama-mensah-")

    detail = client.get(f"/api/artisans/by-slug/{slug}")
    assert detail.status_code == 200
    assert detail.json()["name"] == "Ama Mensah"

    share = client.get(f"/share/artisans/{slug}")
    assert share.status_code == 200
    assert 'property="og:title"' in share.text
    assert "findskilledworkerghana.com/artisans/" in share.text

    assert (
        client.post(
            "/api/artisans/1/view",
            json={"source": "whatsapp"},
        ).status_code
        == 204
    )

    admin = admin_headers(client)
    overview = client.get("/api/admin/growth/overview", headers=admin)
    assert overview.status_code == 200
    assert overview.json()["profile_views"] == 1

    sources = client.get(
        "/api/admin/growth/sources",
        headers=admin,
    ).json()

    assert {x["source"] for x in sources["profile_views"]} == {"whatsapp"}


def test_campaign_lifecycle_entry_scoring_and_winner_selection(client):
    artisan = signup_artisan(client)
    admin = admin_headers(client)

    payload = {
        "name": "December Artisan Awards",
        "description": "A merit-based promotion for skilled artisans.",
        "campaign_type": "giveaway",
        "prize_description": "GHS 100 cash prize",
        "winner_count": 1,
        "eligibility_rules": {
            "min_profile_completeness": 0,
            "min_portfolio_items": 0,
            "require_verification": False,
        },
        "scoring_template": [
            {"key": "profile", "label": "Profile completeness", "weight": 25},
            {"key": "portfolio", "label": "Portfolio quality", "weight": 30},
            {"key": "skills", "label": "Skills and experience", "weight": 20},
            {"key": "presentation", "label": "Professional presentation", "weight": 15},
            {"key": "trust", "label": "Trustworthiness", "weight": 10},
        ],
        "terms": "Eligibility and judging rules apply.",
    }

    created = client.post(
        "/api/admin/campaigns",
        headers=admin,
        json=payload,
    )
    assert created.status_code == 201, created.text

    campaign = created.json()
    assert campaign["status"] == "draft"
    assert campaign["code"]
    assert client.get("/api/campaigns").json() == []

    activated = client.patch(
        f"/api/admin/campaigns/{campaign['id']}/status",
        headers=admin,
        json={"status": "active"},
    )
    assert activated.status_code == 200
    assert client.get(f"/api/campaigns/{campaign['slug']}").status_code == 200

    entry = client.post(
        f"/api/campaigns/{campaign['code']}/enter?source=whatsapp",
        headers=artisan,
    )
    assert entry.status_code == 201, entry.text

    assert (
        client.post(
            f"/api/campaigns/{campaign['code']}/enter",
            headers=artisan,
        ).status_code
        == 409
    )

    score = {
        "profile": 20,
        "portfolio": 25,
        "skills": 18,
        "presentation": 13,
        "trust": 9,
    }

    scored = client.patch(
        f"/api/admin/campaign-entries/{entry.json()['id']}/score",
        headers=admin,
        json={
            "scores": score,
            "note": "Reviewed portfolio and references",
        },
    )
    assert scored.status_code == 200
    assert scored.json()["score"] == 85

    winners = client.post(
        f"/api/admin/campaigns/{campaign['id']}/winners",
        headers=admin,
        json={
            "winners": [
                {
                    "entry_id": entry.json()["id"],
                    "tier": "Grand prize",
                }
            ]
        },
    )
    assert winners.status_code == 200

    entries = client.get(
        f"/api/admin/campaigns/{campaign['id']}/entries",
        headers=admin,
    )
    assert entries.status_code == 200
    assert entries.json()[0]["is_winner"] is True
    assert entries.json()[0]["winner_tier"] == "Grand prize"
    assert entries.json()[0]["attribution_source"] == "whatsapp"


def test_campaign_rejects_bad_scoring_weights_and_duplicate_entry(client):
    admin = admin_headers(client)

    bad = client.post(
        "/api/admin/campaigns",
        headers=admin,
        json={
            "name": "Invalid Scoring Campaign",
            "description": "A campaign with an invalid scoring rubric.",
            "prize_description": "A prize",
            "scoring_template": [{"key": "one", "weight": 99}],
        },
    )
    assert bad.status_code == 422


def test_campaign_link_attributes_new_artisan_signup_and_then_entry(client):
    admin = admin_headers(client)

    payload = {
        "name": "New Artisan Drive",
        "description": "Join the platform through this campaign invitation.",
        "prize_description": "Artisan starter kit",
        "eligibility_rules": {
            "min_profile_completeness": 0,
            "min_portfolio_items": 0,
            "require_verification": False,
        },
    }

    campaign = client.post(
        "/api/admin/campaigns",
        headers=admin,
        json=payload,
    ).json()

    client.patch(
        f"/api/admin/campaigns/{campaign['id']}/status",
        headers=admin,
        json={"status": "active"},
    )

    artisan = signup_artisan(
        client,
        "campaign-signup@example.com",
        campaign_code=campaign["code"],
        campaign_source="whatsapp",
    )

    with SessionLocal() as db:
        from models import CampaignEntry

        entry = db.query(CampaignEntry).one()
        assert entry.status.value == "registered"
        assert entry.attribution_source == "whatsapp"

    entered = client.post(
        f"/api/campaigns/{campaign['code']}/enter",
        headers=artisan,
    )
    assert entered.status_code == 201, entered.text
    assert entered.json()["status"] == "eligible"

    assert (
        client.post(
            f"/api/campaigns/{campaign['code']}/enter",
            headers=artisan,
        ).status_code
        == 409
    )
