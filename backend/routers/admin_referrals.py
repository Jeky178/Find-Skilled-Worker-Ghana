"""Administrator tools for the referral programme. Every endpoint requires the admin role and is audit-logged."""

import math

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from config import get_settings
from database import get_db
from dependencies import require_admin
from models import (
    ArtisanProfile,
    Referral,
    ReferralReward,
    ReferralRewardRule,
    ReferralStatus,
    RewardStatus,
    RewardType,
    User,
)
from schemas_referrals import (
    AdminReferralList,
    AdminReferralOut,
    AdminRewardList,
    AdminRewardOut,
    ReferralSettingsIO,
    RejectIn,
    RewardDecisionIn,
    RuleIn,
    RuleOut,
    RulePatch,
)
from services import referrals as svc
from services.audit import log_action
from services.notifications import notify

router = APIRouter(
    prefix="/api/admin/referrals",
    tags=["Administration: referrals"],
    dependencies=[Depends(require_admin)],
)
settings = get_settings()


def _pages(total: int, size: int) -> int:
    return max(1, math.ceil(total / size))


def _ref_out(r: Referral) -> AdminReferralOut:
    return AdminReferralOut(
        id=r.id,
        referrer_id=r.referrer_id,
        referrer_name=r.referrer.user.full_name,
        referred_artisan_id=r.referred_artisan_id,
        referred_name=r.referred_artisan.user.full_name,
        status=r.status.value,
        source=r.source,
        reject_reason=r.reject_reason,
        registered_at=r.created_at,
        verified_at=r.verified_at,
        qualified_at=r.qualified_at,
    )


# ------------------------------------------------------------- referral records
@router.get("", response_model=AdminReferralList)
def list_referrals(
    status_: ReferralStatus | None = Query(None, alias="status"),
    referrer_id: int | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(Referral)
    if status_:
        q = q.filter(Referral.status == status_)
    if referrer_id:
        q = q.filter(Referral.referrer_id == referrer_id)
    total = q.with_entities(func.count(Referral.id)).scalar() or 0
    rows = (
        q.options(
            joinedload(Referral.referrer).joinedload(ArtisanProfile.user),
            joinedload(Referral.referred_artisan).joinedload(ArtisanProfile.user),
        )
        .order_by(Referral.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    if svc.refresh_referrals(
        db, rows
    ):  # keep statuses honest even if nobody opened a dashboard
        db.commit()
    return AdminReferralList(
        items=[_ref_out(r) for r in rows],
        total=total,
        page=page,
        pages=_pages(total, page_size),
    )


@router.post("/{referral_id}/reject", response_model=AdminReferralOut)
def reject_referral(
    referral_id: int,
    data: RejectIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ref = db.get(Referral, referral_id)
    if ref is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Referral not found")
    if ref.status == ReferralStatus.rejected:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This referral is already rejected"
        )
    ref.status = ReferralStatus.rejected
    ref.reject_reason = data.reason.strip()
    ref.reviewed_by_id = admin.id
    # A rejected referral can no longer support an unapproved reward.
    log_action(db, admin, "referral.reject", "referral", ref.id, data.reason)
    db.commit()
    return _ref_out(ref)


@router.post("/{referral_id}/restore", response_model=AdminReferralOut)
def restore_referral(
    referral_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ref = db.get(Referral, referral_id)
    if ref is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Referral not found")
    if ref.status != ReferralStatus.rejected:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only rejected referrals can be restored"
        )
    ref.status = ReferralStatus.registered
    ref.reject_reason = None
    ref.reviewed_by_id = admin.id
    svc.refresh_referrals(db, [ref])
    log_action(db, admin, "referral.restore", "referral", ref.id)
    db.commit()
    return _ref_out(ref)


# ------------------------------------------------------------- qualification settings
@router.get("/settings", response_model=ReferralSettingsIO)
def get_referral_settings(db: Session = Depends(get_db)):
    cfg = svc.get_settings_row(db)
    db.commit()
    return ReferralSettingsIO(
        min_profile_completeness=cfg.min_profile_completeness,
        min_portfolio_items=cfg.min_portfolio_items,
        require_verification=cfg.require_verification,
    )


@router.put("/settings", response_model=ReferralSettingsIO)
def update_referral_settings(
    data: ReferralSettingsIO,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    cfg = svc.get_settings_row(db)
    cfg.min_profile_completeness = data.min_profile_completeness
    cfg.min_portfolio_items = data.min_portfolio_items
    cfg.require_verification = data.require_verification
    cfg.updated_by_id = admin.id
    log_action(
        db,
        admin,
        "referral.settings",
        "referral_settings",
        1,
        f"completeness>={data.min_profile_completeness}, portfolio>={data.min_portfolio_items}, verified={data.require_verification}",
    )
    db.commit()
    return data


# ------------------------------------------------------------- reward rules
@router.get("/rules", response_model=list[RuleOut])
def list_rules(db: Session = Depends(get_db)):
    return db.query(ReferralRewardRule).order_by(ReferralRewardRule.id.desc()).all()


@router.post("/rules", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
def create_rule(
    data: RuleIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    if (
        data.reward_type == RewardType.cash
        and not settings.REFERRAL_CASH_REWARDS_ENABLED
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Cash rewards are switched off. Set REFERRAL_CASH_REWARDS_ENABLED=true only after you have authorised them.",
        )
    rule = ReferralRewardRule(**data.model_dump())
    db.add(rule)
    db.flush()
    log_action(
        db,
        admin,
        "referral.rule.create",
        "reward_rule",
        rule.id,
        f"{rule.name} ({rule.reward_type.value})",
    )
    db.commit()
    return rule


@router.patch("/rules/{rule_id}", response_model=RuleOut)
def update_rule(
    rule_id: int,
    data: RulePatch,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rule = db.get(ReferralRewardRule, rule_id)
    if rule is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reward rule not found")
    changes = data.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(rule, k, v)
    log_action(
        db,
        admin,
        "referral.rule.update",
        "reward_rule",
        rule.id,
        ", ".join(sorted(changes)),
    )
    db.commit()
    return rule


# ------------------------------------------------------------- earned rewards
def _reward_out(w: ReferralReward) -> AdminRewardOut:
    return AdminRewardOut(
        id=w.id,
        rule_id=w.rule_id,
        rule_name=w.rule.name,
        reward=svc.reward_value_text(w.rule),
        reward_type=w.rule.reward_type,
        artisan_id=w.artisan_id,
        artisan_name=w.artisan.user.full_name,
        award_number=w.award_number,
        qualified_count_at_award=w.qualified_count_at_award,
        status=w.status,
        admin_note=w.admin_note,
        created_at=w.created_at,
        reviewed_at=w.reviewed_at,
        fulfilled_at=w.fulfilled_at,
    )


@router.get("/rewards", response_model=AdminRewardList)
def list_rewards(
    status_: RewardStatus | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = db.query(ReferralReward)
    if status_:
        q = q.filter(ReferralReward.status == status_)
    total = q.with_entities(func.count(ReferralReward.id)).scalar() or 0
    rows = (
        q.options(
            joinedload(ReferralReward.rule),
            joinedload(ReferralReward.artisan).joinedload(ArtisanProfile.user),
        )
        .order_by(ReferralReward.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return AdminRewardList(
        items=[_reward_out(w) for w in rows],
        total=total,
        page=page,
        pages=_pages(total, page_size),
    )


@router.post("/rewards/{reward_id}/decision", response_model=AdminRewardOut)
def decide_reward(
    reward_id: int,
    data: RewardDecisionIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """approve / reject / fulfil. Approving or fulfilling records a decision only: it never moves money.

    For Premium or featured rewards, an admin applies them with the existing plan/feature tools, then marks 'fulfil'."""
    w = db.get(ReferralReward, reward_id)
    if w is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reward not found")
    target = {
        "approve": RewardStatus.approved,
        "reject": RewardStatus.rejected,
        "fulfil": RewardStatus.fulfilled,
    }[data.action]
    if not svc.can_transition(w.status, target):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"A {w.status.value} reward cannot be {target.value}",
        )
    w.status = target
    w.reviewed_by_id = admin.id
    w.reviewed_at = svc.now()
    if data.note:
        w.admin_note = data.note.strip()
    if target == RewardStatus.fulfilled:
        w.fulfilled_at = svc.now()
    log_action(
        db, admin, f"referral.reward.{data.action}", "referral_reward", w.id, data.note
    )
    if target in (RewardStatus.approved, RewardStatus.rejected):
        verb = "approved" if target == RewardStatus.approved else "not approved"
        notify(
            db,
            w.artisan.user_id,
            f"Referral reward {verb}",
            f'Your reward "{w.rule.name}" was {verb}.',
            "/dashboard",
        )
    db.commit()
    return _reward_out(w)
