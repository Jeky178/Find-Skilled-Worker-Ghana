import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import (
    AdminAction,
    ArtisanPortfolio,
    ArtisanProfile,
    Notification,
    Referral,
    ReferralClick,
    ReferralCode,
    ReferralReward,
    ReferralRewardRule,
    RewardType,
    User,
    VerificationStatus,
)
from services import rate_limit
from services import referrals as svc
from tests.test_admin import PW, admin_headers, signup


# ------------------------------------------------------------------ helpers
def my(client, h):
    r = client.get("/api/referrals/me", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def referred_signup(
    client, code, email, phone="0245550001", name="Yaw Boateng", **extra
):
    return signup(
        client,
        email,
        role="artisan",
        name=name,
        phone=phone,
        referral_code=code,
        **extra,
    )


def make_complete(email, portfolio=1, verified=False):
    """Give an artisan a genuinely complete profile directly in the DB."""
    with SessionLocal() as db:
        p = db.query(ArtisanProfile).join(User).filter(User.email == email).one()
        p.profile_image = "https://example.com/p.jpg"
        p.headline = "Reliable plumber"
        p.bio = "x" * 80
        p.price_min = 50
        for i in range(portfolio):
            db.add(
                ArtisanPortfolio(
                    artisan_id=p.id,
                    image_path=f"https://example.com/{i}.jpg",
                )
            )
        if verified:
            p.verification_status = VerificationStatus.approved
        db.commit()


@pytest.fixture()
def two(client):
    """A referrer (Kwame) and the admin."""
    adm = admin_headers(client)
    kwame = signup(
        client,
        "kwame@example.com",
        role="artisan",
        name="Kwame Mensah",
        phone="0201110000",
    )
    code = my(client, kwame)["code"]
    return adm, kwame, code


# ------------------------------------------------------------------ codes
def test_every_artisan_gets_unique_stable_code(client):
    assert not set(svc.CODE_ALPHABET) & set("01OIL")
    a = signup(
        client, "a@example.com", role="artisan", name="Ama One", phone="0201110001"
    )
    b = signup(
        client, "b@example.com", role="artisan", name="Kofi Two", phone="0201110002"
    )
    ca, cb = my(client, a), my(client, b)
    assert ca["code"] != cb["code"]
    assert (
        len(ca["code"]) == svc.CODE_LENGTH
        and ca["code"].isalnum()
        and ca["code"] == ca["code"].upper()
    )
    assert not set(ca["code"]) & set("01OIL")
    assert my(client, a)["code"] == ca["code"]
    assert ca["link"].endswith(f"/register?ref={ca['code']}&role=artisan")
    with SessionLocal() as db:
        assert db.query(ReferralCode).count() == 2


def test_code_generation_survives_collisions(client, monkeypatch):
    a = signup(
        client, "a@example.com", role="artisan", name="Ama One", phone="0201110001"
    )
    first = my(client, a)["code"]
    b = signup(
        client, "b@example.com", role="artisan", name="Kofi Two", phone="0201110002"
    )
    seq = iter([first, first, "ZZZZ2222"])
    monkeypatch.setattr(svc, "_new_code", lambda: next(seq))
    assert my(client, b)["code"] == "ZZZZ2222"


def test_only_artisans_have_referral_dashboards(client):
    cust = signup(client, "c@example.com")
    assert client.get("/api/referrals/me").status_code == 401
    assert client.get("/api/referrals/me", headers=cust).status_code == 403


# ------------------------------------------------------------------ attribution
def test_valid_referral_is_attributed_and_private(client, two):
    _, kwame, code = two
    referred_signup(
        client, code.lower(), "yaw@example.com", attribution_source="whatsapp"
    )
    d = my(client, kwame)
    assert d["stats"]["registrations"] == 1 and d["stats"]["qualified"] == 0
    item = d["referrals"][0]
    assert (
        item["referred_name"] == "Yaw B."
        and item["status"] == "registered"
        and item["source"] == "whatsapp"
    )
    blob = str(d)
    assert (
        "yaw@example.com" not in blob
        and "233245550001" not in blob
        and "Boateng" not in blob
    )


def test_unknown_source_is_collapsed_and_invalid_code_never_blocks_signup(client, two):
    _, kwame, code = two
    referred_signup(
        client, code, "yaw@example.com", attribution_source="<script>alert(1)</script>"
    )
    assert my(client, kwame)["referrals"][0]["source"] == "other"
    for i, bad in enumerate(["NOPE1234", "!!", "x" * 20, ""]):
        signup(
            client,
            f"z{i}@example.com",
            role="artisan",
            phone=f"02455500{i:02d}",
            referral_code=bad,
        )
    assert my(client, kwame)["stats"]["registrations"] == 1


def test_customer_signup_with_a_code_creates_no_referral(client, two):
    _, kwame, code = two
    signup(client, "cust@example.com", role="customer", referral_code=code)
    assert my(client, kwame)["stats"]["registrations"] == 0
    with SessionLocal() as db:
        assert db.query(Referral).count() == 0


def test_same_phone_as_referrer_is_flagged_and_not_counted(client, two):
    adm, kwame, code = two
    referred_signup(client, code, "sock@example.com", phone="0201110000")
    d = my(client, kwame)
    assert d["stats"]["registrations"] == 0 and d["stats"]["rejected"] == 1
    assert d["referrals"][0]["status"] == "not_counted"
    assert "phone" not in str(d["referrals"][0]).lower().replace("registered_at", "")
    rows = client.get("/api/admin/referrals", headers=adm).json()["items"]
    assert (
        rows[0]["status"] == "rejected" and "phone" in rows[0]["reject_reason"].lower()
    )


def test_self_referral_is_blocked_at_service_and_database_level(client, two):
    _, _, code = two
    with SessionLocal() as db:
        profile = (
            db.query(ArtisanProfile)
            .join(User)
            .filter(User.email == "kwame@example.com")
            .one()
        )
        # service guard
        assert (
            svc.attribute_registration(
                db,
                referred_user=profile.user,
                referred_profile=profile,
                code=code,
                source=None,
            )
            == "invalid"
        )
        # database guard (CHECK referrer_id <> referred_artisan_id)
        cid = db.query(ReferralCode).one().id
        db.add(
            Referral(
                referrer_id=profile.id,
                referred_user_id=profile.user_id,
                referred_artisan_id=profile.id,
                code_id=cid,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()


def test_duplicate_attribution_is_blocked_by_database(client, two):
    _, kwame, code = two
    other = signup(
        client,
        "other@example.com",
        role="artisan",
        name="Esi Other",
        phone="0201110003",
    )
    other_code = my(client, other)["code"]
    referred_signup(client, code, "yaw@example.com")
    with SessionLocal() as db:
        yaw = (
            db.query(ArtisanProfile)
            .join(User)
            .filter(User.email == "yaw@example.com")
            .one()
        )
        assert (
            svc.attribute_registration(
                db,
                referred_user=yaw.user,
                referred_profile=yaw,
                code=other_code,
                source=None,
            )
            == "duplicate"
        )
        db.rollback()
        # and the constraint itself, bypassing the service:
        oc = db.query(ReferralCode).filter(ReferralCode.code == other_code).one()
        db.add(
            Referral(
                referrer_id=oc.artisan_id,
                referred_user_id=yaw.user_id,
                referred_artisan_id=yaw.id,
                code_id=oc.id,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
    assert (
        my(client, kwame)["stats"]["registrations"] == 1
        and my(client, other)["stats"]["registrations"] == 0
    )


def test_suspended_referrer_codes_stop_working(client, two):
    adm, _, code = two
    uid = client.get("/api/admin/users?role=artisan", headers=adm).json()["items"][0][
        "id"
    ]
    assert (
        client.post(
            f"/api/admin/users/{uid}/suspend",
            headers=adm,
            json={"reason": "fraud check"},
        ).status_code
        == 200
    )
    assert client.get(f"/api/referrals/validate/{code}").json() == {
        "valid": False,
        "referrer_name": None,
    }
    referred_signup(client, code, "yaw@example.com")
    with SessionLocal() as db:
        assert db.query(Referral).count() == 0


# ------------------------------------------------------------------ clicks & validation
def test_click_is_not_a_registration_and_is_rate_limited(client, two):
    _, kwame, code = two
    for _ in range(5):
        assert (
            client.post(
                "/api/referrals/click", json={"code": code, "source": "whatsapp"}
            ).status_code
            == 204
        )
    d = my(client, kwame)
    assert d["stats"]["clicks"] == 3
    assert d["stats"]["registrations"] == 0 and d["stats"]["conversion_rate"] == 0.0
    assert d["referrals"] == []
    assert (
        client.post("/api/referrals/click", json={"code": "NOPE1234"}).status_code
        == 204
    )
    with SessionLocal() as db:
        assert db.query(ReferralClick).count() == 3


def test_conversion_rate_is_null_without_clicks(client, two):
    _, kwame, code = two
    referred_signup(client, code, "yaw@example.com")
    s = my(client, kwame)["stats"]
    assert s["clicks"] == 0 and s["registrations"] == 1 and s["conversion_rate"] is None


def test_validate_endpoint(client, two):
    _, _, code = two
    assert client.get(f"/api/referrals/validate/{code}").json() == {
        "valid": True,
        "referrer_name": "Kwame M.",
    }
    assert client.get("/api/referrals/validate/NOPE1234").json()["valid"] is False
    rate_limit._attempts.clear()
    codes = [
        client.get("/api/referrals/validate/ABCD2345").status_code for _ in range(31)
    ]
    assert codes[-1] == 429


# ------------------------------------------------------------------ status progression
def test_status_progresses_with_real_activity_only(client, two):
    _, kwame, code = two
    referred_signup(client, code, "yaw@example.com")
    assert my(client, kwame)["referrals"][0]["status"] == "registered"
    make_complete("yaw@example.com", portfolio=1)
    item = my(client, kwame)["referrals"][0]
    assert (
        item["status"] == "qualified"
        and item["qualified_at"]
        and item["verified_at"] is None
    )


def test_verified_stage_and_verification_requirement(client, two):
    adm, kwame, code = two
    assert (
        client.put(
            "/api/admin/referrals/settings",
            headers=adm,
            json={
                "min_profile_completeness": 60,
                "min_portfolio_items": 1,
                "require_verification": True,
            },
        ).status_code
        == 200
    )
    referred_signup(client, code, "yaw@example.com")
    make_complete("yaw@example.com")
    assert my(client, kwame)["referrals"][0]["status"] == "registered"
    with SessionLocal() as db:
        p = (
            db.query(ArtisanProfile)
            .join(User)
            .filter(User.email == "yaw@example.com")
            .one()
        )
        p.verification_status = VerificationStatus.approved
        db.commit()
    item = my(client, kwame)["referrals"][0]
    assert item["status"] == "qualified" and item["verified_at"]


def test_thin_profile_does_not_qualify(client, two):
    _, kwame, code = two
    referred_signup(client, code, "yaw@example.com")
    make_complete("yaw@example.com", portfolio=0)
    assert my(client, kwame)["referrals"][0]["status"] == "registered"


# ------------------------------------------------------------------ admin: records & settings
def test_admin_can_reject_and_restore_with_audit(client, two):
    adm, kwame, code = two
    referred_signup(client, code, "yaw@example.com")
    rid = client.get("/api/admin/referrals", headers=adm).json()["items"][0]["id"]
    assert (
        client.post(
            f"/api/admin/referrals/{rid}/reject", headers=adm, json={"reason": "x"}
        ).status_code
        == 422
    )
    r = client.post(
        f"/api/admin/referrals/{rid}/reject",
        headers=adm,
        json={"reason": "Fake account"},
    )
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert (
        client.post(
            f"/api/admin/referrals/{rid}/reject", headers=adm, json={"reason": "again"}
        ).status_code
        == 409
    )
    assert my(client, kwame)["stats"]["registrations"] == 0
    assert (
        client.post(f"/api/admin/referrals/{rid}/restore", headers=adm).json()["status"]
        == "registered"
    )
    assert (
        client.post(f"/api/admin/referrals/{rid}/restore", headers=adm).status_code
        == 409
    )
    with SessionLocal() as db:
        acts = [
            a.action for a in db.scalars(select(AdminAction).order_by(AdminAction.id))
        ]
    assert acts == ["referral.reject", "referral.restore"]
    assert (
        client.get("/api/admin/referrals?status=registered", headers=adm).json()[
            "total"
        ]
        == 1
    )
    assert (
        client.get("/api/admin/referrals?status=rejected", headers=adm).json()["total"]
        == 0
    )


def test_settings_validation(client, two):
    adm, *_ = two
    base = {
        "min_profile_completeness": 60,
        "min_portfolio_items": 1,
        "require_verification": False,
    }
    assert client.get("/api/admin/referrals/settings", headers=adm).json() == base
    assert (
        client.put(
            "/api/admin/referrals/settings",
            headers=adm,
            json={**base, "min_profile_completeness": 101},
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/admin/referrals/settings",
            headers=adm,
            json={**base, "min_portfolio_items": -1},
        ).status_code
        == 422
    )


# ------------------------------------------------------------------ rewards
@pytest.mark.parametrize(
    ("value", "reward_type", "currency", "expected"),
    [
        ("10", RewardType.cash, "GHS", "GHS 10"),
        ("100", RewardType.cash, "GHS", "GHS 100"),
        ("10.50", RewardType.cash, "GHS", "GHS 10.5"),
        ("0.50", RewardType.cash, "GHS", "GHS 0.5"),
        ("30", RewardType.premium_days, None, "30 days of Premium"),
        ("14.00", RewardType.featured_days, None, "14 days of featured placement"),
    ],
)
def test_reward_value_text_preserves_integer_zeroes(
    value, reward_type, currency, expected
):
    rule = ReferralRewardRule(
        name="Formatting test",
        reward_type=reward_type,
        value=value,
        currency=currency,
    )
    assert svc.reward_value_text(rule) == expected


RULE = {
    "name": "7 days Premium",
    "reward_type": "premium_days",
    "value": "7",
    "qualified_referrals_required": 1,
}


def qualify_one(client, kwame, code, email, phone):
    referred_signup(client, code, email, phone=phone)
    make_complete(email)
    my(client, kwame)


def test_reward_lifecycle_and_no_duplicates(client, two):
    adm, kwame, code = two
    r = client.post("/api/admin/referrals/rules", headers=adm, json=RULE)
    assert r.status_code == 201
    qualify_one(client, kwame, code, "yaw@example.com", "0245550001")
    d = my(client, kwame)
    assert (
        len(d["rewards"]) == 1
        and d["rewards"][0]["status"] == "pending"
        and d["rewards"][0]["reward"] == "7 days of Premium"
    )
    for _ in range(3):
        my(client, kwame)
    qualify_one(client, kwame, code, "esi@example.com", "0245550002")
    assert len(my(client, kwame)["rewards"]) == 1

    rid = client.get("/api/admin/referrals/rewards", headers=adm).json()["items"][0][
        "id"
    ]
    assert (
        client.post(
            f"/api/admin/referrals/rewards/{rid}/decision",
            headers=adm,
            json={"action": "fulfil"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/admin/referrals/rewards/{rid}/decision",
            headers=adm,
            json={"action": "reject"},
        ).status_code
        == 422
    )
    ok = client.post(
        f"/api/admin/referrals/rewards/{rid}/decision",
        headers=adm,
        json={"action": "approve", "note": "ok"},
    )
    assert ok.status_code == 200 and ok.json()["status"] == "approved"
    assert my(client, kwame)["rewards"][0]["status"] == "approved"
    done = client.post(
        f"/api/admin/referrals/rewards/{rid}/decision",
        headers=adm,
        json={"action": "fulfil"},
    )
    assert done.json()["status"] == "fulfilled" and done.json()["fulfilled_at"]
    assert (
        client.post(
            f"/api/admin/referrals/rewards/{rid}/decision",
            headers=adm,
            json={"action": "reject", "note": "late"},
        ).status_code
        == 409
    )
    with SessionLocal() as db:
        assert db.query(ReferralReward).count() == 1
        assert (
            db.query(Notification)
            .filter(Notification.title == "Referral reward approved")
            .count()
            == 1
        )
        assert {a.action for a in db.scalars(select(AdminAction))} >= {
            "referral.rule.create",
            "referral.reward.approve",
            "referral.reward.fulfil",
        }


def test_repeatable_milestone_rule(client, two):
    adm, kwame, code = two
    client.post(
        "/api/admin/referrals/rules",
        headers=adm,
        json={
            "name": "Featured week per 2",
            "reward_type": "featured_days",
            "value": "7",
            "qualified_referrals_required": 2,
            "repeatable": True,
        },
    )
    for i in range(5):
        qualify_one(client, kwame, code, f"r{i}@example.com", f"024555010{i}")
    rewards = my(client, kwame)["rewards"]
    assert sorted(r["status"] for r in rewards) == [
        "pending",
        "pending",
    ]


def test_rejected_referrals_do_not_count_toward_rewards(client, two):
    adm, kwame, code = two
    client.post("/api/admin/referrals/rules", headers=adm, json=RULE)
    referred_signup(client, code, "yaw@example.com")
    rid = client.get("/api/admin/referrals", headers=adm).json()["items"][0]["id"]
    client.post(
        f"/api/admin/referrals/{rid}/reject",
        headers=adm,
        json={"reason": "Duplicate person"},
    )
    make_complete("yaw@example.com")
    assert my(client, kwame)["rewards"] == []


def test_reward_rule_window_ignores_earlier_referrals(client, two):
    adm, kwame, code = two
    qualify_one(client, kwame, code, "early@example.com", "0245550001")
    client.post(
        "/api/admin/referrals/rules",
        headers=adm,
        json={**RULE, "starts_at": "2999-01-01T00:00:00Z"},
    )
    assert my(client, kwame)["rewards"] == []


def test_cash_rewards_are_off_unless_explicitly_enabled(client, two, monkeypatch):
    adm, *_ = two
    cash = {"name": "GHS 50", "reward_type": "cash", "value": "50", "currency": "ghs"}
    r = client.post("/api/admin/referrals/rules", headers=adm, json=cash)
    assert r.status_code == 403 and "switched off" in r.json()["detail"]
    from routers import admin_referrals

    monkeypatch.setattr(admin_referrals.settings, "REFERRAL_CASH_REWARDS_ENABLED", True)
    ok = client.post("/api/admin/referrals/rules", headers=adm, json=cash)
    assert ok.status_code == 201 and ok.json()["currency"] == "GHS"


def test_rule_validation_and_safe_patching(client, two):
    adm, *_ = two
    post = lambda body: (
        client.post("/api/admin/referrals/rules", headers=adm, json=body).status_code
    )
    assert post({"name": "x1", "reward_type": "premium_days"}) == 422
    assert post({"name": "x1", "reward_type": "badge"}) == 422
    assert post({**RULE, "qualified_referrals_required": 0}) == 422
    assert (
        post(
            {
                **RULE,
                "starts_at": "2030-02-01T00:00:00Z",
                "ends_at": "2030-01-01T00:00:00Z",
            }
        )
        == 422
    )
    rule = client.post("/api/admin/referrals/rules", headers=adm, json=RULE).json()
    patched = client.patch(
        f"/api/admin/referrals/rules/{rule['id']}",
        headers=adm,
        json={"is_active": False, "reward_type": "cash", "value": "999"},
    )
    assert (
        patched.json()["is_active"] is False
        and patched.json()["reward_type"] == "premium_days"
        and patched.json()["value"] == "7.00"
    )
    assert (
        client.patch(
            "/api/admin/referrals/rules/999", headers=adm, json={"is_active": False}
        ).status_code
        == 404
    )


# ------------------------------------------------------------------ authorization & isolation
def test_admin_referral_endpoints_are_admin_only(client, two):
    adm, kwame, _ = two
    cust = signup(client, "c@example.com")
    gets = [
        "/api/admin/referrals",
        "/api/admin/referrals/settings",
        "/api/admin/referrals/rules",
        "/api/admin/referrals/rewards",
    ]
    for path in gets:
        assert client.get(path).status_code == 401, path
        assert client.get(path, headers=cust).status_code == 403, path
        assert client.get(path, headers=kwame).status_code == 403, path
        assert client.get(path, headers=adm).status_code == 200, path
    for method, path, body in [
        ("post", "/api/admin/referrals/rules", RULE),
        (
            "put",
            "/api/admin/referrals/settings",
            {
                "min_profile_completeness": 0,
                "min_portfolio_items": 0,
                "require_verification": False,
            },
        ),
        ("post", "/api/admin/referrals/1/reject", {"reason": "abc"}),
        ("post", "/api/admin/referrals/1/restore", None),
        ("post", "/api/admin/referrals/rewards/1/decision", {"action": "approve"}),
    ]:
        for h in (None, cust, kwame):
            r = getattr(client, method)(
                path, headers=h, **({"json": body} if body is not None else {})
            )
            assert r.status_code in (401, 403), (path, r.status_code)


def test_artisans_only_see_their_own_referrals(client, two):
    _, kwame, code = two
    other = signup(
        client,
        "other@example.com",
        role="artisan",
        name="Esi Other",
        phone="0201110003",
    )
    referred_signup(client, code, "yaw@example.com")
    assert my(client, kwame)["stats"]["registrations"] == 1
    mine = my(client, other)
    assert (
        mine["stats"]["registrations"] == 0
        and mine["referrals"] == []
        and mine["code"] != code
    )
    assert (
        client.patch(
            "/api/referrals/me", headers=other, json={"code": code}
        ).status_code
        == 405
    )
    assert (
        client.post("/api/referrals/me", headers=other, json={"code": code}).status_code
        == 405
    )


def test_referral_rules_do_not_break_normal_registration(client):
    signup(client, "plain@example.com", role="artisan", phone="0245559999")
    signup(client, "cust@example.com", role="customer")
    assert (
        client.post(
            "/api/auth/login", json={"email": "plain@example.com", "password": PW}
        ).status_code
        == 200
    )


# ------------------------------------------------------------------ concurrency
def test_concurrent_code_creation_yields_exactly_one_code(client):
    """Two requests for the same artisan's first code at once must converge on one row."""
    from concurrent.futures import ThreadPoolExecutor

    signup(client, "a@example.com", role="artisan", name="Ama One", phone="0201110001")
    with SessionLocal() as db:
        pid = db.query(ArtisanProfile).one().id

    def create():
        with SessionLocal() as db:
            code = svc.get_or_create_code(db, db.get(ArtisanProfile, pid)).code
            db.commit()
            return code

    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: create(), range(8)))
    assert len(set(codes)) == 1
    with SessionLocal() as db:
        assert db.query(ReferralCode).count() == 1
