"""Public artisan sharing, profile view tracking, growth analytics and campaign management."""

import re
from datetime import UTC, datetime, timedelta
from html import escape
from secrets import token_hex

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, selectinload

from database import get_db
from dependencies import get_current_artisan_profile, require_admin
from models import (
    ArtisanProfile,
    ArtisanProfileView,
    Campaign,
    CampaignEntry,
    CampaignEntryStatus,
    CampaignStatus,
    Referral,
    ReferralClick,
    ReferralStatus,
    User,
    UserRole,
    VerificationStatus,
)
from services.artisan_views import completeness
from services.audit import log_action

router = APIRouter(tags=["Growth and campaigns"])
PUBLIC_ORIGIN = "https://findskilledworkerghana.com"


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:150] or "artisan"


class CampaignIn(BaseModel):
    name: str = Field(min_length=3, max_length=140)
    description: str = Field(min_length=10, max_length=5000)
    campaign_type: str = Field(default="giveaway", min_length=3, max_length=40)
    prize_description: str = Field(min_length=2, max_length=300)
    budget_ghs: float | None = Field(default=None, ge=0)
    winner_count: int = Field(default=1, ge=1, le=100)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    eligibility_rules: dict = Field(default_factory=dict)
    scoring_template: list[dict] = Field(default_factory=list)
    terms: str | None = Field(default=None, max_length=10000)

    @model_validator(mode="after")
    def valid_dates(self):
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("Campaign end must be after its start")
        if self.scoring_template:
            total = sum(int(x.get("weight", 0)) for x in self.scoring_template)
            if total != 100 or any(
                int(x.get("weight", 0)) < 0 for x in self.scoring_template
            ):
                raise ValueError(
                    "Scoring template weights must be non-negative and total exactly 100"
                )
        return self


class CampaignStatusIn(BaseModel):
    status: CampaignStatus


class ScoreIn(BaseModel):
    scores: dict[str, int]
    note: str | None = Field(default=None, max_length=1000)


class WinnerIn(BaseModel):
    winners: list[dict] = Field(min_length=1, max_length=100)


class ViewIn(BaseModel):
    source: str | None = Field(default=None, max_length=40)


@router.get("/api/artisans/by-slug/{slug}")
def artisan_by_slug(slug: str, request: Request, db: Session = Depends(get_db)):
    p = (
        db.query(ArtisanProfile)
        .join(ArtisanProfile.user)
        .filter(
            ArtisanProfile.slug == slug,
            User.is_active.is_(True),
            User.is_suspended.is_(False),
        )
        .options(
            joinedload(ArtisanProfile.user),
            joinedload(ArtisanProfile.category),
            selectinload(ArtisanProfile.locations),
            selectinload(ArtisanProfile.portfolio),
        )
        .first()
    )
    if not p:
        raise HTTPException(404, "This artisan could not be found")
    return {
        "id": p.id,
        "slug": p.slug,
        "name": p.user.full_name,
        "headline": p.headline,
        "category": {
            "id": p.category.id,
            "name": p.category.name,
            "slug": p.category.slug,
        },
        "profile_image": p.profile_image,
        "locations": [x.location for x in p.locations],
        "price_min": p.price_min,
        "price_max": p.price_max,
        "price_note": p.price_note,
        "avg_rating": p.avg_rating or 0,
        "review_count": p.review_count or 0,
        "years_experience": p.years_experience,
        "is_available": p.is_available,
        "verification_status": p.verification_status,
        "plan": p.plan,
        "is_featured": p.is_featured,
        "bio": p.bio,
        "phone": p.phone,
        "whatsapp_url": (
            f"https://wa.me/{p.whatsapp_number}" if p.whatsapp_number else None
        ),
        "portfolio": [
            {"id": x.id, "image_url": x.image_path, "caption": x.caption}
            for x in p.portfolio
        ],
        "member_since": p.created_at,
    }


@router.post("/api/artisans/{artisan_id}/view", status_code=204)
def track_profile_view(artisan_id: int, data: ViewIn, db: Session = Depends(get_db)):
    p = (
        db.query(ArtisanProfile)
        .join(ArtisanProfile.user)
        .filter(
            ArtisanProfile.id == artisan_id,
            User.is_active.is_(True),
            User.is_suspended.is_(False),
        )
        .first()
    )
    if p:
        db.add(
            ArtisanProfileView(
                artisan_id=artisan_id, source=(data.source or "direct")[:40]
            )
        )
        db.commit()


@router.get(
    "/share/artisans/{slug}", response_class=HTMLResponse, include_in_schema=False
)
def share_artisan(slug: str, db: Session = Depends(get_db)):
    query = (
        db.query(ArtisanProfile).join(ArtisanProfile.user).join(ArtisanProfile.category)
    )
    query = (
        query.filter(ArtisanProfile.id == int(slug))
        if slug.isdigit()
        else query.filter(ArtisanProfile.slug == slug)
    )
    p = query.filter(User.is_active.is_(True), User.is_suspended.is_(False)).first()
    if not p:
        raise HTTPException(404, "Profile not found")
    title = escape(
        f"{p.user.full_name} – {p.category.name} | Find Skilled Worker Ghana"
    )
    description = escape(
        (
            p.headline
            or p.bio
            or f"View {p.user.full_name}'s skilled worker profile in Ghana."
        )[:200]
    )
    url = f"{PUBLIC_ORIGIN}/artisans/{escape(p.slug or str(p.id))}"
    image = p.profile_image or (p.portfolio[0].image_path if p.portfolio else None)
    if image and not image.startswith("http"):
        image = f"https://api.findskilledworkerghana.com{image if image.startswith('/') else '/' + image}"
    image = escape(image or f"{PUBLIC_ORIGIN}/og-default.png")
    return HTMLResponse(f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<meta name="description" content="{description}"><link rel="canonical" href="{url}">
<meta property="og:type" content="profile"><meta property="og:title" content="{title}"><meta property="og:description" content="{description}"><meta property="og:url" content="{url}"><meta property="og:image" content="{image}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{title}"><meta name="twitter:description" content="{description}"><meta name="twitter:image" content="{image}">
<meta http-equiv="refresh" content="0;url={url}"></head><body><a href="{url}">View artisan profile</a></body></html>''')


@router.get("/api/admin/growth/overview", dependencies=[Depends(require_admin)])
def growth_overview(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    since = datetime.now(UTC) - timedelta(days=days)
    users_new = (
        db.query(func.count(User.id))
        .filter(User.role == UserRole.artisan, User.created_at >= since)
        .scalar()
        or 0
    )
    artisans = (
        db.query(func.count(ArtisanProfile.id))
        .join(ArtisanProfile.user)
        .filter(User.is_active.is_(True), User.is_suspended.is_(False))
        .scalar()
        or 0
    )
    verified_artisans = (
        db.query(func.count(ArtisanProfile.id))
        .join(ArtisanProfile.user)
        .filter(
            User.is_active.is_(True),
            User.is_suspended.is_(False),
            ArtisanProfile.verification_status == VerificationStatus.approved,
        )
        .scalar()
        or 0
    )
    views = (
        db.query(func.count(ArtisanProfileView.id))
        .filter(ArtisanProfileView.viewed_at >= since)
        .scalar()
        or 0
    )
    campaign_entries = (
        db.query(func.count(CampaignEntry.id))
        .filter(CampaignEntry.created_at >= since)
        .scalar()
        or 0
    )
    referral_registrations = (
        db.query(func.count(Referral.id)).filter(Referral.created_at >= since).scalar()
        or 0
    )
    referral_qualified = (
        db.query(func.count(Referral.id))
        .filter(
            Referral.created_at >= since, Referral.status == ReferralStatus.qualified
        )
        .scalar()
        or 0
    )
    referral_clicks = (
        db.query(func.count(ReferralClick.id))
        .filter(ReferralClick.created_at >= since)
        .scalar()
        or 0
    )
    referral_conversion = (
        (referral_registrations / referral_clicks) if referral_clicks else None
    )
    campaign_count = db.query(func.count(Campaign.id)).scalar() or 0
    return {
        "period_days": days,
        "new_artisans": users_new,
        "active_artisans": artisans,
        "verified_artisans": verified_artisans,
        "profile_views": views,
        "campaign_entries": campaign_entries,
        "referral_registrations": referral_registrations,
        "referral_qualified": referral_qualified,
        "referral_clicks": referral_clicks,
        "referral_conversion_rate": referral_conversion,
        "campaigns_total": campaign_count,
    }


@router.get("/api/admin/growth/sources", dependencies=[Depends(require_admin)])
def growth_sources(db: Session = Depends(get_db)):
    rows = (
        db.query(ArtisanProfileView.source, func.count(ArtisanProfileView.id))
        .group_by(ArtisanProfileView.source)
        .all()
    )
    campaign_rows = (
        db.query(CampaignEntry.attribution_source, func.count(CampaignEntry.id))
        .group_by(CampaignEntry.attribution_source)
        .all()
    )
    referral_rows = (
        db.query(Referral.source, func.count(Referral.id))
        .group_by(Referral.source)
        .all()
    )
    click_rows = (
        db.query(ReferralClick.source, func.count(ReferralClick.id))
        .group_by(ReferralClick.source)
        .all()
    )
    return {
        "profile_views": [
            {"source": source or "unknown", "count": count} for source, count in rows
        ],
        "campaign_entries": [
            {"source": source or "unknown", "count": count}
            for source, count in campaign_rows
        ],
        "referral_registrations": [
            {"source": source or "unknown", "count": count}
            for source, count in referral_rows
        ],
        "referral_clicks": [
            {"source": source or "unknown", "count": count}
            for source, count in click_rows
        ],
    }


@router.get("/api/campaigns")
def public_campaigns(db: Session = Depends(get_db)):
    refresh_campaign_statuses(db)
    rows = (
        db.query(Campaign)
        .filter(Campaign.status == CampaignStatus.active)
        .order_by(Campaign.ends_at.asc())
        .all()
    )
    return [campaign_out(x, db) for x in rows]


def refresh_campaign_statuses(db: Session) -> None:
    """Promote scheduled campaigns and complete expired active campaigns on read/entry requests."""
    now = datetime.now(UTC)
    changed = False
    rows = (
        db.query(Campaign)
        .filter(Campaign.status.in_((CampaignStatus.scheduled, CampaignStatus.active)))
        .all()
    )
    for campaign in rows:
        start = campaign.starts_at
        end = campaign.ends_at
        if start and start.tzinfo is None:
            start = start.replace(tzinfo=UTC)
        if end and end.tzinfo is None:
            end = end.replace(tzinfo=UTC)
        if campaign.status == CampaignStatus.scheduled and end and end < now:
            campaign.status = CampaignStatus.completed
            changed = True
        elif (
            campaign.status == CampaignStatus.scheduled
            and (start is None or start <= now)
            and (end is None or end >= now)
        ):
            campaign.status = CampaignStatus.active
            changed = True
        elif campaign.status == CampaignStatus.active and end and end < now:
            campaign.status = CampaignStatus.completed
            changed = True
    if changed:
        db.commit()


def campaign_out(c: Campaign, db: Session):
    count = (
        db.query(func.count(CampaignEntry.id))
        .filter(CampaignEntry.campaign_id == c.id)
        .scalar()
        or 0
    )
    return {
        "id": c.id,
        "name": c.name,
        "slug": c.slug,
        "code": c.code,
        "description": c.description,
        "campaign_type": c.campaign_type,
        "status": c.status.value,
        "prize_description": c.prize_description,
        "winner_count": c.winner_count,
        "budget_ghs": c.budget_ghs,
        "starts_at": c.starts_at,
        "ends_at": c.ends_at,
        "eligibility_rules": c.eligibility_rules,
        "scoring_template": c.scoring_template,
        "terms": c.terms,
        "entries": count,
    }


@router.get("/api/campaigns/{slug}")
def public_campaign(slug: str, db: Session = Depends(get_db)):
    refresh_campaign_statuses(db)
    c = (
        db.query(Campaign)
        .filter(Campaign.slug == slug, Campaign.status == CampaignStatus.active)
        .first()
    )
    if not c:
        raise HTTPException(404, "Campaign not found or not active")
    return campaign_out(c, db)


@router.post("/api/campaigns/{code}/enter", status_code=201)
def enter_campaign(
    code: str,
    request: Request,
    source: str | None = Query(None, max_length=40),
    artisan: ArtisanProfile = Depends(get_current_artisan_profile),
    db: Session = Depends(get_db),
):
    refresh_campaign_statuses(db)
    c = (
        db.query(Campaign)
        .filter(Campaign.code == code, Campaign.status == CampaignStatus.active)
        .first()
    )
    now = datetime.now(UTC)
    if not c or (c.starts_at and c.starts_at > now) or (c.ends_at and c.ends_at < now):
        raise HTTPException(404, "This campaign is not accepting entries")
    existing = (
        db.query(CampaignEntry)
        .filter_by(campaign_id=c.id, artisan_id=artisan.id)
        .first()
    )
    if existing and existing.status != CampaignEntryStatus.registered:
        raise HTTPException(409, "You have already entered this campaign")
    rules = c.eligibility_rules or {}
    score, _ = completeness(artisan)
    if rules.get("min_profile_completeness", 0) > score:
        raise HTTPException(
            400, "Complete more of your artisan profile before entering"
        )
    if (
        rules.get("require_verification")
        and artisan.verification_status.value != "approved"
    ):
        raise HTTPException(
            400, "This campaign requires an approved artisan verification"
        )
    if rules.get("min_portfolio_items", 0) > len(artisan.portfolio):
        raise HTTPException(400, "Upload more work photos before entering")
    if existing:
        # A signup attribution becomes a qualified entry only after the artisan meets the rules.
        existing.status = CampaignEntryStatus.eligible
        entry = existing
    else:
        referer = request.headers.get("referer", "") if request else ""
        entry = CampaignEntry(
            campaign_id=c.id,
            artisan_id=artisan.id,
            attribution_source=((source or referer or "campaign_link")[:40]),
            status=CampaignEntryStatus.eligible,
        )
        db.add(entry)
    db.commit()
    db.refresh(entry)
    return {"id": entry.id, "status": entry.status.value, "campaign": c.name}


@router.get("/api/admin/campaigns", dependencies=[Depends(require_admin)])
def admin_campaigns(db: Session = Depends(get_db)):
    refresh_campaign_statuses(db)
    return [
        campaign_out(c, db)
        for c in db.query(Campaign).order_by(Campaign.created_at.desc()).all()
    ]


@router.post(
    "/api/admin/campaigns", status_code=201, dependencies=[Depends(require_admin)]
)
def create_campaign(
    data: CampaignIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    base = slugify(data.name)
    slug = base
    n = 2
    while db.query(Campaign.id).filter(Campaign.slug == slug).first():
        slug = f"{base}-{n}"
        n += 1
    code = token_hex(4).upper()
    while db.query(Campaign.id).filter(Campaign.code == code).first():
        code = token_hex(4).upper()
    c = Campaign(**data.model_dump(), slug=slug, code=code, created_by_id=admin.id)
    db.add(c)
    db.flush()
    log_action(db, admin, "campaign.create", "campaign", c.id, c.name)
    db.commit()
    db.refresh(c)
    return campaign_out(c, db)


@router.put("/api/admin/campaigns/{campaign_id}", dependencies=[Depends(require_admin)])
def update_campaign(
    campaign_id: int,
    data: CampaignIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    c = db.get(Campaign, campaign_id)
    if not c:
        raise HTTPException(404, "Campaign not found")
    if c.status not in (CampaignStatus.draft, CampaignStatus.paused):
        raise HTTPException(409, "Only draft or paused campaigns can be edited")
    for key, value in data.model_dump().items():
        setattr(c, key, value)
    log_action(db, admin, "campaign.update", "campaign", c.id, c.name)
    db.commit()
    db.refresh(c)
    return campaign_out(c, db)


@router.patch(
    "/api/admin/campaigns/{campaign_id}/status", dependencies=[Depends(require_admin)]
)
def change_campaign_status(
    campaign_id: int,
    data: CampaignStatusIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    c = db.get(Campaign, campaign_id)
    if not c:
        raise HTTPException(404, "Campaign not found")
    c.status = data.status
    log_action(db, admin, "campaign.status", "campaign", c.id, data.status.value)
    db.commit()
    return campaign_out(c, db)


@router.get(
    "/api/admin/campaigns/{campaign_id}/entries", dependencies=[Depends(require_admin)]
)
def campaign_entries(campaign_id: int, db: Session = Depends(get_db)):
    if not db.get(Campaign, campaign_id):
        raise HTTPException(404, "Campaign not found")
    rows = (
        db.query(CampaignEntry)
        .options(joinedload(CampaignEntry.artisan).joinedload(ArtisanProfile.user))
        .filter(CampaignEntry.campaign_id == campaign_id)
        .order_by(CampaignEntry.score.desc(), CampaignEntry.created_at.asc())
        .all()
    )
    return [
        {
            "id": e.id,
            "artisan_id": e.artisan_id,
            "name": e.artisan.user.full_name,
            "status": e.status.value,
            "score": e.score,
            "score_breakdown": e.score_breakdown,
            "score_note": e.score_note,
            "attribution_source": e.attribution_source,
            "is_winner": e.is_winner,
            "winner_tier": e.winner_tier,
            "created_at": e.created_at,
        }
        for e in rows
    ]


@router.patch(
    "/api/admin/campaign-entries/{entry_id}/score",
    dependencies=[Depends(require_admin)],
)
def score_campaign_entry(
    entry_id: int,
    data: ScoreIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    e = db.get(CampaignEntry, entry_id)
    if not e:
        raise HTTPException(404, "Entry not found")
    c = db.get(Campaign, e.campaign_id)
    template = c.scoring_template or []
    allowed = {str(x.get("key")): int(x.get("weight", 0)) for x in template}
    if set(data.scores) - set(allowed):
        raise HTTPException(400, "Score contains an unknown criterion")
    if any(v < 0 or v > allowed[k] for k, v in data.scores.items()):
        raise HTTPException(
            400, "Each criterion score must be between 0 and its configured weight"
        )
    e.score_breakdown = data.scores
    e.score = sum(data.scores.values())
    e.score_note = data.note
    e.reviewed_by_id = admin.id
    e.reviewed_at = datetime.now(UTC)
    e.status = CampaignEntryStatus.eligible
    log_action(
        db,
        admin,
        "campaign.score",
        "campaign_entry",
        e.id,
        f"score={e.score}; note={data.note or ''}",
    )
    db.commit()
    return {"id": e.id, "score": e.score, "score_breakdown": e.score_breakdown}


@router.post(
    "/api/admin/campaigns/{campaign_id}/winners", dependencies=[Depends(require_admin)]
)
def select_winners(
    campaign_id: int,
    data: WinnerIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    c = db.get(Campaign, campaign_id)
    if not c:
        raise HTTPException(404, "Campaign not found")
    if len(data.winners) > c.winner_count:
        raise HTTPException(
            400, "Winner count exceeds this campaign's configured winner count"
        )
    ids = [int(x.get("entry_id", 0)) for x in data.winners]
    if len(set(ids)) != len(ids):
        raise HTTPException(400, "Duplicate winner entries are not allowed")
    entries = (
        db.query(CampaignEntry)
        .filter(
            CampaignEntry.campaign_id == c.id,
            CampaignEntry.id.in_(ids),
            CampaignEntry.status.in_(
                (CampaignEntryStatus.eligible, CampaignEntryStatus.winner)
            ),
        )
        .all()
    )
    if len(entries) != len(ids):
        raise HTTPException(
            400, "Every winner must be an eligible entry in this campaign"
        )
    for e in db.query(CampaignEntry).filter(CampaignEntry.campaign_id == c.id).all():
        e.is_winner = False
        if e.status == CampaignEntryStatus.winner:
            e.status = CampaignEntryStatus.eligible
    tiers = {
        int(x["entry_id"]): str(x.get("tier", "Winner"))[:80] for x in data.winners
    }
    for e in entries:
        e.is_winner = True
        e.status = CampaignEntryStatus.winner
        e.winner_tier = tiers[e.id]
    log_action(
        db,
        admin,
        "campaign.winners.select",
        "campaign",
        c.id,
        f"winner_entry_ids={ids}",
    )
    db.commit()
    return {
        "campaign_id": c.id,
        "winners": [
            {
                "entry_id": e.id,
                "artisan_id": e.artisan_id,
                "tier": e.winner_tier,
                "score": e.score,
            }
            for e in entries
        ],
    }
