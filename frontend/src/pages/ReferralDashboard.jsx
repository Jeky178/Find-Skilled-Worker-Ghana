
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Award,
  BadgeCheck,
  Check,
  Clock3,
  Copy,
  Gift,
  Link2,
  MousePointerClick,
  RefreshCw,
  Share2,
  ShieldCheck,
  Target,
  Users,
} from "lucide-react";

import api, { getErrorMessage } from "../services/api";

const REFERRAL_STATUS = {
  registered: {
    label: "Registered",
    className: "bg-blue-50 text-blue-700",
  },
  verified: {
    label: "Verified",
    className: "bg-indigo-50 text-indigo-700",
  },
  qualified: {
    label: "Qualified",
    className: "bg-green-50 text-green-700",
  },
  not_counted: {
    label: "Not counted",
    className: "bg-slate-100 text-slate-600",
  },
};

const REWARD_STATUS = {
  pending: {
    label: "Pending review",
    className: "bg-amber-50 text-amber-800",
  },
  approved: {
    label: "Approved",
    className: "bg-blue-50 text-blue-700",
  },
  fulfilled: {
    label: "Fulfilled",
    className: "bg-green-50 text-green-700",
  },
  rejected: {
    label: "Rejected",
    className: "bg-slate-100 text-slate-600",
  },
};

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "—";

  return new Intl.DateTimeFormat("en-GH", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString("en-GH");
}

function formatPercent(value) {
  if (value === null || value === undefined) return "—";

  return `${Number(value).toLocaleString("en-GH", {
    maximumFractionDigits: 2,
  })}%`;
}

function formatSource(value) {
  if (!value) return "Not specified";

  return value
    .replace(/_/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function StatusPill({ status, reward = false }) {
  const config = (reward ? REWARD_STATUS : REFERRAL_STATUS)[status] || {
    label: String(status || "Unknown").replace(/_/g, " "),
    className: "bg-slate-100 text-slate-600",
  };

  return (
    <span
      className={`inline-flex whitespace-nowrap rounded-full px-3 py-1 text-xs font-bold ${config.className}`}
    >
      {config.label}
    </span>
  );
}

function StatCard({ label, value, icon: Icon, description }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-slate-600">{label}</p>
        <span className="rounded-xl bg-brand-50 p-2 text-brand-800">
          <Icon size={19} aria-hidden="true" />
        </span>
      </div>

      <p className="mt-3 font-display text-3xl font-extrabold text-brand-900">
        {formatNumber(value)}
      </p>

      {description && (
        <p className="mt-1 text-xs text-slate-500">{description}</p>
      )}
    </div>
  );
}

export default function ReferralDashboard() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async (isRefresh = false) => {
    if (isRefresh) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }

    setError("");
    setNotice("");

    try {
      const response = await api.get("/api/referrals/me");
      setData(response.data);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const copyLink = async () => {
    if (!data?.link) return;

    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("Clipboard access is unavailable.");
      }

      await navigator.clipboard.writeText(data.link);
      setNotice("Your referral link has been copied.");
    } catch {
      setNotice(
        "Automatic copying is unavailable. Select the referral link below and copy it manually."
      );
    }
  };

  const shareLink = async () => {
    if (!data?.link) return;

    if (navigator.share) {
      try {
        await navigator.share({
          title: "Join Find Skilled Worker Ghana",
          text: "Register as an artisan on Find Skilled Worker Ghana using my referral link.",
          url: data.link,
        });
      } catch (err) {
        if (err.name !== "AbortError") {
          setNotice("Sharing was unavailable. You can copy your link instead.");
        }
      }

      return;
    }

    await copyLink();
  };

  if (loading) {
    return (
      <section className="mx-auto max-w-6xl px-4 py-16 text-center">
        <RefreshCw
          className="mx-auto animate-spin text-brand-700"
          size={28}
          aria-hidden="true"
        />
        <p className="mt-4 text-slate-600">Loading your referral dashboard...</p>
      </section>
    );
  }

  if (error && !data) {
    return (
      <section className="mx-auto max-w-xl px-4 py-16">
        <div
          className="rounded-2xl border border-red-200 bg-red-50 p-6"
          role="alert"
        >
          <h1 className="text-xl font-bold text-red-800">
            Unable to load referrals
          </h1>
          <p className="mt-2 text-sm text-red-700">{error}</p>

          <button
            type="button"
            className="btn-accent mt-5"
            onClick={() => load()}
          >
            Try again
          </button>
        </div>
      </section>
    );
  }

  const stats = data.stats;
  const rules = data.qualification;
  const referrals = data.referrals || [];
  const rewards = data.rewards || [];

  return (
    <section className="mx-auto max-w-6xl px-4 py-10">
      {/* Page heading */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link
            to="/dashboard"
            className="text-sm font-semibold text-brand-700 hover:underline"
          >
            ← Back to dashboard
          </Link>

          <h1 className="mt-3 text-3xl font-extrabold">
            Referral programme
          </h1>

          <p className="mt-2 max-w-2xl text-slate-600">
            Invite other skilled workers to join Find Skilled Worker Ghana.
            Track their registrations and see the rewards you have earned.
          </p>
        </div>

        <button
          type="button"
          className="btn-outline"
          onClick={() => load(true)}
          disabled={refreshing}
        >
          <RefreshCw
            size={16}
            className={refreshing ? "animate-spin" : ""}
            aria-hidden="true"
          />
          Refresh
        </button>
      </div>

      {error && (
        <p
          role="alert"
          className="mt-5 rounded-xl bg-red-50 p-4 text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {notice && (
        <p
          role="status"
          aria-live="polite"
          className="mt-5 rounded-xl bg-green-50 p-4 text-sm font-medium text-green-800"
        >
          {notice}
        </p>
      )}

      {/* Referral link */}
      <div className="mt-8 rounded-3xl bg-brand-900 p-6 text-white sm:p-8">
        <div className="flex items-center gap-2">
          <Link2 size={22} aria-hidden="true" />
          <h2 className="text-xl font-bold text-white">
            Your personal referral link
          </h2>
        </div>

        <p className="mt-2 text-sm leading-6 text-brand-100">
          Share this link with artisans you know. When they register through
          it, their referral can be tracked.
        </p>

        <div className="mt-5 flex flex-col gap-3 sm:flex-row">
          <input
            type="text"
            readOnly
            value={data.link}
            aria-label="Your personal referral link"
            onFocus={(event) => event.target.select()}
            className="min-w-0 flex-1 rounded-xl border border-white/20 bg-white/10 px-4 py-3 text-sm text-white outline-none"
          />

          <button
            type="button"
            onClick={copyLink}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-white px-5 py-3 font-bold text-brand-900 transition-colors hover:bg-brand-50"
          >
            <Copy size={17} aria-hidden="true" />
            Copy link
          </button>

          <button
            type="button"
            onClick={shareLink}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-accent-500 px-5 py-3 font-bold text-white transition-colors hover:bg-accent-600"
          >
            <Share2 size={17} aria-hidden="true" />
            Share
          </button>
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-3 text-sm text-brand-100">
          <span>Your referral code:</span>
          <span className="rounded-lg bg-white/15 px-3 py-1.5 font-mono font-extrabold tracking-widest text-white">
            {data.code}
          </span>
        </div>

        <p className="mt-4 text-xs leading-5 text-brand-100">
          Link copies and shares are not counted as referrals or clicks.
          A click is recorded when someone actually opens your referral link.
        </p>
      </div>

      {/* Statistics */}
      <div className="mt-8">
        <h2 className="text-xl font-bold">Your referral performance</h2>

        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard
            label="Link clicks"
            value={stats.clicks}
            icon={MousePointerClick}
            description="Recorded link opens"
          />

          <StatCard
            label="Registrations"
            value={stats.registrations}
            icon={Users}
            description="Counted artisan registrations"
          />

          <StatCard
            label="Verified"
            value={stats.verified}
            icon={ShieldCheck}
            description="Registered artisans verified"
          />

          <StatCard
            label="Qualified"
            value={stats.qualified}
            icon={BadgeCheck}
            description="Referrals meeting the rules"
          />
        </div>
      </div>

      {/* Conversion statistics */}
      <div className="mt-6 grid gap-4 sm:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 p-5">
          <div className="flex items-center gap-2 text-brand-800">
            <Target size={20} aria-hidden="true" />
            <h3 className="font-bold">Click-to-registration rate</h3>
          </div>

          <p className="mt-3 font-display text-3xl font-extrabold text-brand-900">
            {formatPercent(stats.conversion_rate)}
          </p>

          <p className="mt-1 text-sm text-slate-500">
            Registrations compared with recorded link clicks.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 p-5">
          <div className="flex items-center gap-2 text-brand-800">
            <Award size={20} aria-hidden="true" />
            <h3 className="font-bold">Qualification rate</h3>
          </div>

          <p className="mt-3 font-display text-3xl font-extrabold text-brand-900">
            {formatPercent(stats.qualification_rate)}
          </p>

          <p className="mt-1 text-sm text-slate-500">
            Qualified referrals compared with counted registrations.
          </p>
        </div>
      </div>

      {/* Qualification requirements */}
      <div className="mt-8 rounded-2xl border border-slate-200 p-6">
        <div className="flex items-center gap-2">
          <ShieldCheck size={21} className="text-brand-700" aria-hidden="true" />
          <h2 className="text-xl font-bold">Referral qualification rules</h2>
        </div>

        <p className="mt-2 text-sm text-slate-600">
          Referred artisans must meet the following configured requirements
          before their registration counts as a qualified referral.
        </p>

        <ul className="mt-5 space-y-3">
          <li className="flex items-start gap-3">
            <Check size={19} className="mt-0.5 shrink-0 text-green-700" />
            <span className="text-sm text-slate-700">
              At least{" "}
              <strong>{rules.min_profile_completeness}%</strong> profile
              completeness.
            </span>
          </li>

          <li className="flex items-start gap-3">
            <Check size={19} className="mt-0.5 shrink-0 text-green-700" />
            <span className="text-sm text-slate-700">
              At least{" "}
              <strong>{rules.min_portfolio_items}</strong> portfolio item(s).
            </span>
          </li>

          <li className="flex items-start gap-3">
            <Check size={19} className="mt-0.5 shrink-0 text-green-700" />
            <span className="text-sm text-slate-700">
              Verification is{" "}
              <strong>
                {rules.require_verification ? "required" : "not required"}
              </strong>
              .
            </span>
          </li>
        </ul>

        <div className="mt-5 flex flex-wrap gap-2">
          <Link to="/dashboard/profile" className="btn-outline">
            Manage my profile
          </Link>

          <Link to="/dashboard/verification" className="btn-outline">
            Verification
          </Link>
        </div>
      </div>

      {/* Referral history */}
      <div className="mt-10">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold">People you referred</h2>
            <p className="mt-1 text-sm text-slate-500">
              Track the registration and qualification progress of your referrals.
            </p>
          </div>

          <span className="rounded-full bg-brand-50 px-3 py-1.5 text-sm font-bold text-brand-800">
            {formatNumber(referrals.length)} referrals
          </span>
        </div>

        {referrals.length === 0 ? (
          <div className="mt-4 rounded-2xl border border-dashed border-slate-300 p-8 text-center">
            <Users
              size={30}
              className="mx-auto text-slate-400"
              aria-hidden="true"
            />
            <h3 className="mt-3 font-bold text-brand-900">
              No referrals yet
            </h3>
            <p className="mt-2 text-sm text-slate-500">
              Share your personal referral link to start inviting artisans.
            </p>
          </div>
        ) : (
          <div className="mt-4 overflow-hidden rounded-2xl border border-slate-200">
            <div className="hidden grid-cols-5 gap-3 bg-slate-50 px-5 py-3 text-xs font-bold uppercase tracking-wide text-slate-500 md:grid">
              <span>Artisan</span>
              <span>Category</span>
              <span>Status</span>
              <span>Source</span>
              <span>Registered</span>
            </div>

            <div className="divide-y divide-slate-100">
              {referrals.map((referral) => (
                <div
                  key={referral.id}
                  className="grid gap-3 px-5 py-4 md:grid-cols-5 md:items-center"
                >
                  <div>
                    <p className="font-semibold text-brand-900">
                      {referral.referred_name}
                    </p>
                    <p className="mt-1 text-xs text-slate-500 md:hidden">
                      {referral.category}
                    </p>
                  </div>

                  <p className="hidden text-sm text-slate-600 md:block">
                    {referral.category}
                  </p>

                  <div>
                    <StatusPill status={referral.status} />
                  </div>

                  <p className="text-xs text-slate-500">
                    <span className="md:hidden">Source: </span>
                    {formatSource(referral.source)}
                  </p>

                  <p className="text-xs text-slate-500">
                    <span className="md:hidden">Registered: </span>
                    {formatDate(referral.registered_at)}
                  </p>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Reward history */}
      <div className="mt-10">
        <div className="flex items-center gap-2">
          <Gift size={22} className="text-brand-800" aria-hidden="true" />
          <h2 className="text-xl font-bold">Your rewards</h2>
        </div>

        <p className="mt-1 text-sm text-slate-500">
          Rewards generated from your qualifying referrals and their current
          administrative status.
        </p>

        {rewards.length === 0 ? (
          <div className="mt-4 rounded-2xl border border-dashed border-slate-300 p-8 text-center">
            <Gift
              size={30}
              className="mx-auto text-slate-400"
              aria-hidden="true"
            />
            <h3 className="mt-3 font-bold text-brand-900">
              No rewards yet
            </h3>
            <p className="mt-2 text-sm text-slate-500">
              Your eligible rewards will appear here when they are generated.
            </p>
          </div>
        ) : (
          <div className="mt-4 space-y-3">
            {rewards.map((reward) => (
              <div
                key={reward.id}
                className="flex flex-col justify-between gap-3 rounded-2xl border border-slate-200 p-5 sm:flex-row sm:items-center"
              >
                <div className="min-w-0">
                  <h3 className="font-bold text-brand-900">
                    {reward.name}
                  </h3>

                  <p className="mt-1 text-sm text-slate-600">
                    {reward.reward}
                  </p>

                  <p className="mt-2 text-xs text-slate-500">
                    Earned: {formatDate(reward.earned_at)}
                    {reward.fulfilled_at &&
                      ` · Fulfilled: ${formatDate(reward.fulfilled_at)}`}
                  </p>
                </div>

                <div className="shrink-0">
                  <StatusPill status={reward.status} reward />
                </div>
              </div>
            ))}
          </div>
        )}

        {rewards.some((reward) => reward.reward_type === "cash") && (
          <p className="mt-4 rounded-xl bg-amber-50 p-4 text-sm leading-6 text-amber-900">
            Cash rewards are subject to administrative approval and recorded
            fulfilment. The platform does not automatically transfer cash
            rewards.
          </p>
        )}
      </div>

      {/* Footer */}
      <div className="mt-10 rounded-2xl bg-brand-50 p-5">
        <div className="flex items-start gap-3">
          <Gift
            size={22}
            className="mt-0.5 shrink-0 text-brand-800"
            aria-hidden="true"
          />
          <div>
            <h3 className="font-bold text-brand-900">
              Help grow the skilled-worker community
            </h3>
            <p className="mt-1 text-sm leading-6 text-slate-600">
              Invite artisans whose skills can help customers across Ghana.
              Keep sharing your referral link and follow the qualification
              requirements.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
