"""
Referral programme service.

Handles referral codes, signup attribution, qualification, statistics and
pending reward generation. Cash rewards are records only; this service never
transfers money.

Transaction ownership:
- attribute_registration() does not commit: signup owns the transaction.
- record_click() does not commit: its route owns the transaction.
- sync_artisan() does not commit: its route owns the transaction.
"""

from __future__ import annotations

import re
import secrets
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from models import (
    ArtisanProfile,
    Referral,
    ReferralClick,
    ReferralCode,
    ReferralReward,
    ReferralRewardRule,
    ReferralSettings,
    ReferralStatus,
    RewardStatus,
    RewardType,
    User,
    VerificationStatus,
)
from services.artisan_views import completeness

CODE_LENGTH = 8
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_PATTERN = re.compile(r"^[A-Z0-9]{4,16}$")

ALLOWED_SOURCES = {
    "whatsapp",
    "facebook",
    "instagram",
    "tiktok",
    "website",
    "telegram",
    "youtube",
    "referral",
    "other",
}


def now() -> datetime:
    """Return an aware UTC timestamp."""
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    """Treat legacy naive timestamps as UTC for comparisons."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _normalise_phone(value: str | None) -> str:
    """Normalise phone numbers without storing or displaying them."""
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("233"):
        digits = "0" + digits[3:]
    return digits


def normalize_source(source: str | None) -> str | None:
    """Accept known attribution sources and collapse everything else."""
    if source is None or not source.strip():
        return None

    value = source.strip().lower()
    if value in ALLOWED_SOURCES:
        return value

    return "other"


def display_name(full_name: str | None) -> str:
    """Return a privacy-safe first name and surname initial."""
    parts = (full_name or "").strip().split()
    if not parts:
        return "Artisan"
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} {parts[-1][0].upper()}."


def _new_code() -> str:
    """Generate an eight-character code without ambiguous characters."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def get_or_create_code(db: Session, artisan: ArtisanProfile) -> ReferralCode:
    """Return the permanent code for an artisan.

    A nested transaction keeps a uniqueness collision from invalidating the
    caller's transaction. If another request created this artisan's code
    concurrently, the winning row is returned.
    """
    existing = (
        db.query(ReferralCode).filter(ReferralCode.artisan_id == artisan.id).first()
    )
    if existing:
        return existing

    for _ in range(100):
        candidate = _new_code()

        try:
            with db.begin_nested():
                row = ReferralCode(
                    artisan_id=artisan.id,
                    code=candidate,
                )
                db.add(row)
                db.flush()
            return row
        except IntegrityError:
            # Either this code collided globally, or another request created
            # this artisan's permanent code.
            existing = (
                db.query(ReferralCode)
                .filter(ReferralCode.artisan_id == artisan.id)
                .first()
            )
            if existing:
                return existing

    raise RuntimeError("Could not generate a unique referral code")


def resolve_code(db: Session, code: str | None) -> ReferralCode | None:
    """Resolve a code only when its owner is an active, non-suspended artisan."""
    value = (code or "").strip().upper()
    if not CODE_PATTERN.fullmatch(value):
        return None

    row = (
        db.query(ReferralCode)
        .options(joinedload(ReferralCode.artisan).joinedload(ArtisanProfile.user))
        .filter(ReferralCode.code == value)
        .first()
    )
    if row is None or row.artisan is None or row.artisan.user is None:
        return None

    user = row.artisan.user
    if not user.is_active or user.is_suspended:
        return None

    return row


def get_settings_row(db: Session) -> ReferralSettings:
    """Get or create the singleton qualification settings row."""
    row = db.query(ReferralSettings).filter_by(id=1).first()
    if row:
        return row

    try:
        with db.begin_nested():
            row = ReferralSettings(
                id=1,
                min_profile_completeness=60,
                min_portfolio_items=1,
                require_verification=False,
            )
            db.add(row)
            db.flush()
        return row
    except IntegrityError:
        row = db.query(ReferralSettings).filter_by(id=1).first()
        if row is None:
            raise
        return row


def _is_verified(profile: ArtisanProfile) -> bool:
    return profile.verification_status == VerificationStatus.approved


def meets_qualification(
    profile: ArtisanProfile,
    settings: ReferralSettings,
) -> bool:
    """Check profile completeness, portfolio count and optional verification."""
    score, _missing = completeness(profile)

    if score < settings.min_profile_completeness:
        return False

    if len(profile.portfolio) < settings.min_portfolio_items:
        return False

    if settings.require_verification and not _is_verified(profile):
        return False

    return profile.user.is_active and not profile.user.is_suspended


def attribute_registration(
    db: Session,
    *,
    referred_user: User,
    referred_profile: ArtisanProfile | None,
    code: str | None,
    source: str | None,
) -> str:
    """Attribute a new artisan signup to a valid referring artisan.

    Invalid codes and self-referrals never block signup. Duplicate attribution
    is prevented both here and by the database unique constraints.
    """
    if referred_profile is None or not code:
        return "invalid"

    # Only artisan registrations can become referrals.
    if referred_profile.user_id != referred_user.id:
        return "invalid"

    resolved = resolve_code(db, code)
    if resolved is None:
        return "invalid"

    referrer = resolved.artisan
    if referrer.id == referred_profile.id:
        return "invalid"

    # Check both unique attribution identities before inserting.
    duplicate = (
        db.query(Referral.id)
        .filter(
            (Referral.referred_user_id == referred_user.id)
            | (Referral.referred_artisan_id == referred_profile.id)
        )
        .first()
    )
    if duplicate:
        return "duplicate"

    same_phone = _normalise_phone(referrer.phone) and _normalise_phone(
        referrer.phone
    ) == _normalise_phone(referred_profile.phone)

    referral = Referral(
        referrer_id=referrer.id,
        referred_user_id=referred_user.id,
        referred_artisan_id=referred_profile.id,
        code_id=resolved.id,
        source=normalize_source(source),
        status=(ReferralStatus.rejected if same_phone else ReferralStatus.registered),
        reject_reason=(
            "Phone number matches the referring artisan" if same_phone else None
        ),
    )

    try:
        with db.begin_nested():
            db.add(referral)
            db.flush()
    except IntegrityError:
        return "duplicate"

    return "rejected" if same_phone else "attributed"


def record_click(
    db: Session,
    code: ReferralCode,
    source: str | None,
) -> ReferralClick:
    """Record an anonymous referral click. The caller commits."""
    row = ReferralClick(
        code_id=code.id,
        source=normalize_source(source),
    )
    db.add(row)
    db.flush()
    return row


def refresh_referrals(
    db: Session,
    rows: list[Referral],
) -> list[Referral]:
    """Refresh referral status using actual profile activity.

    Status is monotonic: a qualified referral is not downgraded merely
    because a profile later changes. Rejected referrals remain rejected
    until an administrator restores them.
    """
    settings = get_settings_row(db)

    for referral in rows:
        if referral.status == ReferralStatus.rejected:
            continue

        profile = referral.referred_artisan
        if profile is None or profile.user is None:
            continue

        if _is_verified(profile) and referral.verified_at is None:
            referral.verified_at = now()

        if referral.status == ReferralStatus.qualified:
            continue

        if meets_qualification(profile, settings):
            referral.status = ReferralStatus.qualified
            referral.qualified_at = referral.qualified_at or now()
        elif referral.verified_at is not None:
            referral.status = ReferralStatus.verified

    return rows


def can_transition(
    current: RewardStatus,
    target: RewardStatus,
) -> bool:
    """Validate the allowed reward lifecycle."""
    transitions = {
        RewardStatus.pending: {
            RewardStatus.approved,
            RewardStatus.rejected,
        },
        RewardStatus.approved: {
            RewardStatus.fulfilled,
            RewardStatus.rejected,
        },
        RewardStatus.rejected: set(),
        RewardStatus.fulfilled: set(),
    }
    return target in transitions.get(current, set())


def reward_value_text(rule: ReferralRewardRule) -> str:
    """Format a reward for display without losing integer zeroes."""
    value = rule.value

    if rule.reward_type == RewardType.premium_days:
        number = _format_number(value)
        return f"{number} days of Premium"

    if rule.reward_type == RewardType.featured_days:
        number = _format_number(value)
        return f"{number} days of featured placement"

    if rule.reward_type == RewardType.cash:
        number = _format_number(value)
        currency = (rule.currency or "GHS").upper()
        return f"{currency} {number}"

    return (rule.description or rule.name or "Non-cash reward").strip()


def _format_number(value: Decimal | float | str | None) -> str:
    if value is None:
        return ""
    try:
        number = Decimal(str(value)).normalize()
        return format(number, "f")
    except (InvalidOperation, ValueError):
        return str(value)


def award_eligible_rewards(
    db: Session,
    artisan_id: int,
) -> None:
    """Create pending rewards for earned milestones without duplicates."""
    current_time = now()

    rules = (
        db.query(ReferralRewardRule)
        .filter(ReferralRewardRule.is_active.is_(True))
        .order_by(ReferralRewardRule.id.asc())
        .all()
    )

    for rule in rules:
        start = _aware(rule.starts_at)
        end = _aware(rule.ends_at)

        if start and start > current_time:
            continue
        if end and end < current_time:
            continue

        query = db.query(Referral).filter(
            Referral.referrer_id == artisan_id,
            Referral.status == ReferralStatus.qualified,
        )

        # Rule windows apply to when the referral was registered.
        if start:
            query = query.filter(Referral.created_at >= start.replace(tzinfo=None))
        if end:
            query = query.filter(Referral.created_at <= end.replace(tzinfo=None))

        qualified_count = query.count()
        threshold = rule.qualified_referrals_required
        eligible_awards = qualified_count // threshold

        if not rule.repeatable:
            eligible_awards = min(eligible_awards, 1)

        if eligible_awards <= 0:
            continue

        existing_count = (
            db.query(func.count(ReferralReward.id))
            .filter(
                ReferralReward.rule_id == rule.id,
                ReferralReward.artisan_id == artisan_id,
            )
            .scalar()
            or 0
        )

        for award_number in range(existing_count + 1, eligible_awards + 1):
            try:
                with db.begin_nested():
                    reward = ReferralReward(
                        rule_id=rule.id,
                        artisan_id=artisan_id,
                        award_number=award_number,
                        status=RewardStatus.pending,
                        qualified_count_at_award=qualified_count,
                    )
                    db.add(reward)
                    db.flush()
            except IntegrityError:
                # Concurrent sync may already have created this milestone.
                continue


def sync_artisan(
    db: Session,
    artisan_id: int,
) -> list[Referral]:
    """Refresh one artisan's referrals and generate any earned pending rewards."""
    rows = (
        db.query(Referral)
        .options(
            joinedload(Referral.referred_artisan).joinedload(ArtisanProfile.user),
            joinedload(Referral.referred_artisan).joinedload(ArtisanProfile.category),
            joinedload(Referral.referred_artisan).joinedload(ArtisanProfile.portfolio),
        )
        .filter(Referral.referrer_id == artisan_id)
        .order_by(Referral.created_at.desc(), Referral.id.desc())
        .all()
    )

    refresh_referrals(db, rows)
    award_eligible_rewards(db, artisan_id)
    return rows


def stats_for(
    db: Session,
    artisan: ArtisanProfile,
    referrals: list[Referral],
) -> dict:
    """Build private dashboard statistics for one referring artisan."""
    code = db.query(ReferralCode).filter(ReferralCode.artisan_id == artisan.id).first()

    clicks = 0
    if code is not None:
        clicks = (
            db.query(func.count(ReferralClick.id))
            .filter(ReferralClick.code_id == code.id)
            .scalar()
            or 0
        )

    rejected = [row for row in referrals if row.status == ReferralStatus.rejected]
    counted = [row for row in referrals if row.status != ReferralStatus.rejected]
    verified = [row for row in counted if row.verified_at is not None]
    qualified = [row for row in counted if row.status == ReferralStatus.qualified]

    registrations = len(counted)

    return {
        "clicks": clicks,
        "registrations": registrations,
        "verified": len(verified),
        "qualified": len(qualified),
        "rejected": len(rejected),
        "conversion_rate": (
            round(registrations / clicks * 100, 2) if clicks > 0 else None
        ),
        "qualification_rate": (
            round(len(qualified) / registrations * 100, 2)
            if registrations > 0
            else None
        ),
    }
