"""Referral endpoints: public validation/click tracking and the artisan's own dashboard data."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from config import get_settings
from database import get_db
from dependencies import get_current_artisan_profile
from models import ArtisanProfile, ReferralReward
from schemas_referrals import (
    ClickIn,
    MyReferralsOut,
    QualificationRulesOut,
    ReferralItemOut,
    ReferralStats,
    ReferralValidateOut,
    RewardItemOut,
)
from services import rate_limit
from services import referrals as svc

router = APIRouter(prefix="/api/referrals", tags=["Referrals"])
settings = get_settings()


def referral_link(code: str) -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}/register?ref={code}&role=artisan"


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/validate/{code}", response_model=ReferralValidateOut)
def validate(code: str, request: Request, db: Session = Depends(get_db)):
    """Lets the registration page greet the person ('Invited by Kofi M.'). Rate limited against code guessing."""
    key = f"refvalidate:{_client_key(request)}"
    if rate_limit.is_blocked(key, max_attempts=30, window_seconds=600):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many requests. Please try again later.",
        )
    rate_limit.record_failure(key)
    row = svc.resolve_code(db, code)
    if row is None:
        return ReferralValidateOut(valid=False)
    return ReferralValidateOut(
        valid=True, referrer_name=svc.display_name(row.artisan.user.full_name)
    )


@router.post("/click", status_code=status.HTTP_204_NO_CONTENT)
def click(data: ClickIn, request: Request, db: Session = Depends(get_db)):
    """Record that a referral link was opened. Anonymous, capped per visitor, and the reply never reveals validity.

    A click is NOT a registration and is never counted as one."""
    code = svc.resolve_code(db, data.code)
    if code is not None:
        key = f"refclick:{_client_key(request)}:{code.code}"
        if not rate_limit.is_blocked(key, max_attempts=3, window_seconds=3600):
            rate_limit.record_failure(key)
            svc.record_click(db, code, data.source)
            db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=MyReferralsOut)
def my_referrals(
    profile: ArtisanProfile = Depends(get_current_artisan_profile),
    db: Session = Depends(get_db),
):
    """Everything the logged-in artisan needs for their referral dashboard. Only ever their own data."""
    referrals = svc.sync_artisan(db, profile.id)
    code = svc.get_or_create_code(db, profile)
    cfg = svc.get_settings_row(db)
    stats = svc.stats_for(db, profile, referrals)
    rewards = (
        db.query(ReferralReward)
        .filter(ReferralReward.artisan_id == profile.id)
        .order_by(ReferralReward.id.desc())
        .all()
    )
    db.commit()
    return MyReferralsOut(
        code=code.code,
        link=referral_link(code.code),
        stats=ReferralStats(**stats),
        qualification=QualificationRulesOut(
            min_profile_completeness=cfg.min_profile_completeness,
            min_portfolio_items=cfg.min_portfolio_items,
            require_verification=cfg.require_verification,
        ),
        referrals=[
            ReferralItemOut(
                id=r.id,
                referred_name=svc.display_name(r.referred_artisan.user.full_name),
                category=r.referred_artisan.category.name,
                # Rejections are internal anti-abuse decisions; the referrer just sees it isn't counted.
                status="not_counted"
                if r.status.value == "rejected"
                else r.status.value,
                source=r.source,
                registered_at=r.created_at,
                verified_at=r.verified_at,
                qualified_at=r.qualified_at,
            )
            for r in referrals
        ],
        rewards=[
            RewardItemOut(
                id=w.id,
                name=w.rule.name,
                reward=svc.reward_value_text(w.rule),
                reward_type=w.rule.reward_type,
                status=w.status,
                earned_at=w.created_at,
                reviewed_at=w.reviewed_at,
                fulfilled_at=w.fulfilled_at,
            )
            for w in rewards
        ],
    )
