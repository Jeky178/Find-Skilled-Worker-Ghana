"""Request/response shapes for the referral programme."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from models import RewardStatus, RewardType


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ------------------------------------------------------------- public
class ReferralValidateOut(BaseModel):
    valid: bool
    referrer_name: str | None = None  # privacy-safe: "Kofi M."


class ClickIn(BaseModel):
    code: str = Field(min_length=4, max_length=16)
    source: str | None = Field(default=None, max_length=30)


# ------------------------------------------------------------- artisan dashboard
class ReferralStats(BaseModel):
    clicks: int
    registrations: int
    verified: int
    qualified: int
    rejected: int
    conversion_rate: float | None
    qualification_rate: float | None


class ReferralItemOut(BaseModel):
    id: int
    referred_name: str  # "Kofi M." only: no email/phone is ever shown to a referrer
    category: str
    status: str
    source: str | None
    registered_at: datetime
    verified_at: datetime | None
    qualified_at: datetime | None


class RewardItemOut(BaseModel):
    id: int
    name: str
    reward: str
    reward_type: RewardType
    status: RewardStatus
    earned_at: datetime
    reviewed_at: datetime | None
    fulfilled_at: datetime | None


class QualificationRulesOut(BaseModel):
    min_profile_completeness: int
    min_portfolio_items: int
    require_verification: bool


class MyReferralsOut(BaseModel):
    code: str
    link: str
    stats: ReferralStats
    qualification: QualificationRulesOut
    referrals: list[ReferralItemOut]
    rewards: list[RewardItemOut]


# ------------------------------------------------------------- admin
class AdminReferralOut(BaseModel):
    id: int
    referrer_id: int
    referrer_name: str
    referred_artisan_id: int
    referred_name: str
    status: str
    source: str | None
    reject_reason: str | None
    registered_at: datetime
    verified_at: datetime | None
    qualified_at: datetime | None


class AdminReferralList(BaseModel):
    items: list[AdminReferralOut]
    total: int
    page: int
    pages: int


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


class ReferralSettingsIO(BaseModel):
    min_profile_completeness: int = Field(ge=0, le=100)
    min_portfolio_items: int = Field(ge=0, le=50)
    require_verification: bool


class RuleIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=300)
    reward_type: RewardType
    value: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    qualified_referrals_required: int = Field(default=1, ge=1, le=1000)
    repeatable: bool = False
    is_active: bool = True
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @model_validator(mode="after")
    def check(self):
        if self.reward_type in (
            RewardType.premium_days,
            RewardType.featured_days,
            RewardType.cash,
        ) and (not self.value or self.value <= 0):
            raise ValueError("A value greater than 0 is required for this reward type")

        if self.reward_type == RewardType.cash and not self.currency:
            raise ValueError("Cash rewards need a currency")

        if (
            self.reward_type in (RewardType.badge, RewardType.other_non_cash)
            and not (self.description or "").strip()
        ):
            raise ValueError("Describe the reward (for example the badge name)")

        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("The end date must be after the start date")

        if self.currency:
            self.currency = self.currency.upper()

        return self


class RulePatch(BaseModel):
    """Only safe fields can change after creation; reward_type and thresholds are fixed so history stays truthful."""

    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=300)
    is_active: bool | None = None
    ends_at: datetime | None = None


class RuleOut(ORM):
    id: int
    name: str
    description: str | None
    reward_type: RewardType
    value: Decimal | None
    currency: str | None
    qualified_referrals_required: int
    repeatable: bool
    is_active: bool
    starts_at: datetime | None
    ends_at: datetime | None


class AdminRewardOut(BaseModel):
    id: int
    rule_id: int
    rule_name: str
    reward: str
    reward_type: RewardType
    artisan_id: int
    artisan_name: str
    award_number: int
    qualified_count_at_award: int
    status: RewardStatus
    admin_note: str | None
    created_at: datetime
    reviewed_at: datetime | None
    fulfilled_at: datetime | None


class AdminRewardList(BaseModel):
    items: list[AdminRewardOut]
    total: int
    page: int
    pages: int


class RewardDecisionIn(BaseModel):
    action: str = Field(pattern="^(approve|reject|fulfil)$")
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def reject_needs_note(self):
        if self.action == "reject" and not (self.note or "").strip():
            raise ValueError("A reason is required when rejecting a reward")
        return self
