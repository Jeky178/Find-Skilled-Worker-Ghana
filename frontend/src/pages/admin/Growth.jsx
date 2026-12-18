
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  CalendarDays,
  Eye,
  Gift,
  LoaderCircle,
  Plus,
  RefreshCw,
  Users,
  X,
} from "lucide-react";
import api from "../../services/api";

const PERIODS = [
  { label: "7 days", value: 7 },
  { label: "30 days", value: 30 },
  { label: "90 days", value: 90 },
  { label: "365 days", value: 365 },
];

const EMPTY_FORM = {
  name: "",
  description: "",
  campaign_type: "giveaway",
  prize_description: "",
  budget_ghs: "",
  winner_count: 1,
  starts_at: "",
  ends_at: "",
  terms: "",
};

const STATUS_OPTIONS = [
  "draft",
  "scheduled",
  "active",
  "paused",
  "completed",
];

function getError(error) {
  return (
    error?.response?.data?.detail ||
    error?.message ||
    "Something went wrong. Please try again."
  );
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString();
}

function formatDate(value) {
  if (!value) return "Not set";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "Not set";

  return date.toLocaleDateString("en-GH", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function percentage(value) {
  if (value === null || value === undefined) return "N/A";
  return `${(Number(value) * 100).toFixed(1)}%`;
}

function MetricCard({ title, value, description, icon: Icon }) {
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-gray-500">{title}</p>
        <div className="rounded-lg bg-blue-50 p-2 text-blue-600">
          <Icon size={20} />
        </div>
      </div>

      <p className="mt-3 text-2xl font-bold text-gray-900">
        {value}
      </p>

      <p className="mt-1 text-xs text-gray-500">{description}</p>
    </div>
  );
}

function SourceTable({ title, rows }) {
  const sorted = [...(rows || [])].sort(
    (a, b) => Number(b.count || 0) - Number(a.count || 0)
  );

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <h3 className="mb-4 font-semibold text-gray-900">{title}</h3>

      {sorted.length === 0 ? (
        <p className="text-sm text-gray-500">No source data available yet.</p>
      ) : (
        <div className="space-y-3">
          {sorted.map((item, index) => {
            const maximum = Math.max(
              ...sorted.map((row) => Number(row.count || 0)),
              1
            );

            const width = (Number(item.count || 0) / maximum) * 100;

            return (
              <div key={`${item.source}-${index}`}>
                <div className="mb-1 flex justify-between gap-3 text-sm">
                  <span className="truncate text-gray-700">
                    {item.source || "Unknown"}
                  </span>
                  <span className="font-semibold text-gray-900">
                    {formatNumber(item.count)}
                  </span>
                </div>

                <div className="h-2 overflow-hidden rounded-full bg-gray-100">
                  <div
                    className="h-full rounded-full bg-blue-600"
                    style={{ width: `${width}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function StatusBadge({ status }) {
  const styles = {
    active: "bg-green-100 text-green-700",
    scheduled: "bg-blue-100 text-blue-700",
    draft: "bg-gray-100 text-gray-700",
    paused: "bg-yellow-100 text-yellow-700",
    completed: "bg-purple-100 text-purple-700",
  };

  return (
    <span
      className={`rounded-full px-3 py-1 text-xs font-semibold ${
        styles[status] || "bg-gray-100 text-gray-700"
      }`}
    >
      {status || "unknown"}
    </span>
  );
}

export default function Growth() {
  const [days, setDays] = useState(30);
  const [overview, setOverview] = useState(null);
  const [sources, setSources] = useState(null);
  const [campaigns, setCampaigns] = useState([]);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);

  const [selectedCampaign, setSelectedCampaign] = useState(null);
  const [entries, setEntries] = useState([]);
  const [entriesLoading, setEntriesLoading] = useState(false);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const [overviewResponse, sourcesResponse, campaignsResponse] =
        await Promise.all([
          api.get("/api/admin/growth/overview", {
            params: { days },
          }),
          api.get("/api/admin/growth/sources"),
          api.get("/api/admin/campaigns"),
        ]);

      setOverview(overviewResponse.data);
      setSources(sourcesResponse.data);
      setCampaigns(
        Array.isArray(campaignsResponse.data)
          ? campaignsResponse.data
          : []
      );
    } catch (err) {
      setError(getError(err));
    } finally {
      setLoading(false);
    }
  }, [days]);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  function updateForm(event) {
    const { name, value } = event.target;

    setForm((current) => ({
      ...current,
      [name]: value,
    }));
  }

  async function createCampaign(event) {
    event.preventDefault();

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      const payload = {
        name: form.name.trim(),
        description: form.description.trim(),
        campaign_type: form.campaign_type,
        prize_description: form.prize_description.trim(),
        budget_ghs:
          form.budget_ghs === "" ? null : Number(form.budget_ghs),
        winner_count: Number(form.winner_count),
        starts_at: form.starts_at
          ? new Date(form.starts_at).toISOString()
          : null,
        ends_at: form.ends_at
          ? new Date(form.ends_at).toISOString()
          : null,
        eligibility_rules: {},
        scoring_template: [],
        terms: form.terms.trim() || null,
      };

      await api.post("/api/admin/campaigns", payload);

      setSuccess("Campaign created successfully.");
      setForm(EMPTY_FORM);
      setShowCreate(false);

      await loadDashboard();
    } catch (err) {
      setError(getError(err));
    } finally {
      setSaving(false);
    }
  }

  async function changeStatus(campaign, nextStatus) {
    const confirmed = window.confirm(
      `Change "${campaign.name}" to ${nextStatus}?`
    );

    if (!confirmed) return;

    setError("");
    setSuccess("");

    try {
      await api.patch(
        `/api/admin/campaigns/${campaign.id}/status`,
        { status: nextStatus }
      );

      setSuccess(`Campaign status changed to ${nextStatus}.`);
      await loadDashboard();
    } catch (err) {
      setError(getError(err));
    }
  }

  async function viewEntries(campaign) {
    setSelectedCampaign(campaign);
    setEntries([]);
    setEntriesLoading(true);
    setError("");

    try {
      const response = await api.get(
        `/api/admin/campaigns/${campaign.id}/entries`
      );

      setEntries(Array.isArray(response.data) ? response.data : []);
    } catch (err) {
      setError(getError(err));
    } finally {
      setEntriesLoading(false);
    }
  }

  if (loading && !overview) {
    return (
      <div className="flex min-h-64 items-center justify-center">
        <LoaderCircle className="animate-spin text-blue-600" size={32} />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">
            Growth and campaigns
          </h1>
          <p className="mt-1 text-sm text-gray-500">
            Monitor platform growth, acquisition sources and campaigns.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <select
            value={days}
            onChange={(event) => setDays(Number(event.target.value))}
            className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm"
          >
            {PERIODS.map((period) => (
              <option key={period.value} value={period.value}>
                Last {period.label}
              </option>
            ))}
          </select>

          <button
            onClick={loadDashboard}
            disabled={loading}
            className="flex items-center gap-2 rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium hover:bg-gray-50 disabled:opacity-50"
          >
            <RefreshCw size={16} />
            Refresh
          </button>

          <button
            onClick={() => setShowCreate(true)}
            className="flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
          >
            <Plus size={17} />
            Create campaign
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          {error}
        </div>
      )}

      {success && (
        <div className="rounded-lg border border-green-200 bg-green-50 p-4 text-sm text-green-700">
          {success}
        </div>
      )}

      {overview && (
        <>
          <div>
            <h2 className="mb-3 font-semibold text-gray-900">
              Platform performance
            </h2>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <MetricCard
                title="New artisans"
                value={formatNumber(overview.new_artisans)}
                description={`Registered in the last ${days} days`}
                icon={Users}
              />

              <MetricCard
                title="Active artisans"
                value={formatNumber(overview.active_artisans)}
                description="Active, non-suspended artisans"
                icon={Activity}
              />

              <MetricCard
                title="Verified artisans"
                value={formatNumber(overview.verified_artisans)}
                description="Approved artisan profiles"
                icon={Users}
              />

              <MetricCard
                title="Profile views"
                value={formatNumber(overview.profile_views)}
                description={`Views in the last ${days} days`}
                icon={Eye}
              />

              <MetricCard
                title="Referral clicks"
                value={formatNumber(overview.referral_clicks)}
                description="Tracked referral link clicks"
                icon={Activity}
              />

              <MetricCard
                title="Referral registrations"
                value={formatNumber(overview.referral_registrations)}
                description="Registrations attributed to referrals"
                icon={Users}
              />

              <MetricCard
                title="Qualified referrals"
                value={formatNumber(overview.referral_qualified)}
                description="Referrals meeting qualification rules"
                icon={Users}
              />

              <MetricCard
                title="Referral conversion"
                value={percentage(overview.referral_conversion_rate)}
                description="Registrations divided by clicks"
                icon={BarChart3}
              />

              <MetricCard
                title="Campaign entries"
                value={formatNumber(overview.campaign_entries)}
                description={`Entries in the last ${days} days`}
                icon={Gift}
              />

              <MetricCard
                title="Total campaigns"
                value={formatNumber(overview.campaigns_total)}
                description="All campaigns created"
                icon={CalendarDays}
              />
            </div>
          </div>

          <div>
            <h2 className="mb-3 font-semibold text-gray-900">
              Acquisition sources
            </h2>

            {sources && (
              <div className="grid gap-4 lg:grid-cols-2">
                <SourceTable
                  title="Artisan profile views"
                  rows={sources.profile_views}
                />

                <SourceTable
                  title="Campaign entries"
                  rows={sources.campaign_entries}
                />

                <SourceTable
                  title="Referral registrations"
                  rows={sources.referral_registrations}
                />

                <SourceTable
                  title="Referral clicks"
                  rows={sources.referral_clicks}
                />
              </div>
            )}
          </div>
        </>
      )}

      <div className="rounded-xl border border-gray-200 bg-white shadow-sm">
        <div className="flex items-center justify-between border-b border-gray-200 p-5">
          <div>
            <h2 className="font-semibold text-gray-900">Campaign management</h2>
            <p className="mt-1 text-sm text-gray-500">
              Create, monitor and manage promotional campaigns.
            </p>
          </div>

          <Gift className="text-blue-600" size={23} />
        </div>

        {campaigns.length === 0 ? (
          <div className="p-8 text-center">
            <Gift className="mx-auto mb-3 text-gray-400" size={35} />
            <p className="font-medium text-gray-700">No campaigns yet</p>
            <p className="mt-1 text-sm text-gray-500">
              Create your first campaign to start engaging artisans.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-gray-100">
            {campaigns.map((campaign) => (
              <div
                key={campaign.id}
                className="flex flex-col gap-4 p-5 lg:flex-row lg:items-center lg:justify-between"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-semibold text-gray-900">
                      {campaign.name}
                    </h3>
                    <StatusBadge status={campaign.status} />
                  </div>

                  <p className="mt-1 text-sm text-gray-600">
                    {campaign.prize_description}
                  </p>

                  <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-500">
                    <span>
                      Type: {campaign.campaign_type}
                    </span>
                    <span>
                      Entries: {formatNumber(campaign.entries)}
                    </span>
                    <span>
                      Winners: {campaign.winner_count}
                    </span>
                    <span>
                      Starts: {formatDate(campaign.starts_at)}
                    </span>
                    <span>
                      Ends: {formatDate(campaign.ends_at)}
                    </span>
                  </div>

                  <p className="mt-2 text-xs text-gray-400">
                    Campaign code: {campaign.code}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    onClick={() => viewEntries(campaign)}
                    className="rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium hover:bg-gray-50"
                  >
                    View entries
                  </button>

                  {campaign.status !== "completed" && (
                    <select
                      value={campaign.status}
                      onChange={(event) =>
                        changeStatus(campaign, event.target.value)
                      }
                      className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm"
                      aria-label={`Change status for ${campaign.name}`}
                    >
                      {STATUS_OPTIONS.map((status) => (
                        <option key={status} value={status}>
                          {status.charAt(0).toUpperCase() + status.slice(1)}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/50 p-4">
          <div className="my-8 w-full max-w-2xl rounded-xl bg-white shadow-xl">
            <div className="flex items-center justify-between border-b p-5">
              <div>
                <h2 className="text-lg font-bold text-gray-900">
                  Create campaign
                </h2>
                <p className="mt-1 text-sm text-gray-500">
                  Configure a new artisan growth campaign.
                </p>
              </div>

              <button
                onClick={() => setShowCreate(false)}
                className="rounded-lg p-2 text-gray-500 hover:bg-gray-100"
                aria-label="Close"
              >
                <X size={20} />
              </button>
            </div>

            <form onSubmit={createCampaign} className="space-y-4 p-5">
              <div>
                <label className="mb-1 block text-sm font-medium text-gray-700">
                  Campaign name *
                </label>
                <input
                  name="name"
                  value={form.name}
                  onChange={updateForm}
                  minLength={3}
                  maxLength={140}
                  required
                  className="w-full rounded-lg border border-gray-300 px-3 py-2"
                  placeholder="e.g. Find Skilled Worker Growth Challenge"
                />
              </div>

              <div>
                <label className="mb-1 block text-sm font-medium text-gray-700">
                  Description *
                </label>
                <textarea
                  name="description"
                  value={form.description}
                  onChange={updateForm}
                  minLength={10}
                  maxLength={5000}
                  required
                  rows={3}
                  className="w-full rounded-lg border border-gray-300 px-3 py-2"
                  placeholder="Explain how the campaign works."
                />
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-sm font-medium text-gray-700">
                    Campaign type
                  </label>
                  <select
                    name="campaign_type"
                    value={form.campaign_type}
                    onChange={updateForm}
                    className="w-full rounded-lg border border-gray-300 px-3 py-2"
                  >
                    <option value="giveaway">Giveaway</option>
                    <option value="contest">Contest</option>
                    <option value="growth">Growth campaign</option>
                    <option value="referral">Referral campaign</option>
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-sm font-medium text-gray-700">
                    Number of winners
                  </label>
                  <input
                    type="number"
                    name="winner_count"
                    value={form.winner_count}
                    onChange={updateForm}
                    min="1"
                    max="100"
                    required
                    className="w-full rounded-lg border border-gray-300 px-3 py-2"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-sm font-medium text-gray-700">
                  Prize description *
                </label>
                <input
                  name="prize_description"
                  value={form.prize_description}
                  onChange={updateForm}
                  minLength={2}
                  maxLength={300}
                  required
                  className="w-full rounded-lg border border-gray-300 px-3 py-2"
                  placeholder="e.g. GHS 100 total prize budget"
                />
              </div>

              <div>
                <label className="mb-1 block text-sm font-medium text-gray-700">
                  Budget (GHS)
                </label>
                <input
                  type="number"
                  name="budget_ghs"
                  value={form.budget_ghs}
                  onChange={updateForm}
                  min="0"
                  step="0.01"
                  className="w-full rounded-lg border border-gray-300 px-3 py-2"
                  placeholder="Optional"
                />
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-sm font-medium text-gray-700">
                    Start date
                  </label>
                  <input
                    type="datetime-local"
                    name="starts_at"
                    value={form.starts_at}
                    onChange={updateForm}
                    className="w-full rounded-lg border border-gray-300 px-3 py-2"
                  />
                </div>

                <div>
                  <label className="mb-1 block text-sm font-medium text-gray-700">
                    End date
                  </label>
                  <input
                    type="datetime-local"
                    name="ends_at"
                    value={form.ends_at}
                    onChange={updateForm}
                    className="w-full rounded-lg border border-gray-300 px-3 py-2"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-sm font-medium text-gray-700">
                  Terms and conditions
                </label>
                <textarea
                  name="terms"
                  value={form.terms}
                  onChange={updateForm}
                  maxLength={10000}
                  rows={3}
                  className="w-full rounded-lg border border-gray-300 px-3 py-2"
                  placeholder="Optional campaign terms."
                />
              </div>

              <div className="flex justify-end gap-3 border-t pt-4">
                <button
                  type="button"
                  onClick={() => setShowCreate(false)}
                  className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium"
                >
                  Cancel
                </button>

                <button
                  type="submit"
                  disabled={saving}
                  className="flex items-center gap-2 rounded-lg bg-blue-600 px-5 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  {saving && (
                    <LoaderCircle size={16} className="animate-spin" />
                  )}
                  Create campaign
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {selectedCampaign && (
        <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/50 p-4">
          <div className="my-8 w-full max-w-3xl rounded-xl bg-white shadow-xl">
            <div className="flex items-center justify-between border-b p-5">
              <div>
                <h2 className="font-bold text-gray-900">
                  Campaign entries
                </h2>
                <p className="mt-1 text-sm text-gray-500">
                  {selectedCampaign.name}
                </p>
              </div>

              <button
                onClick={() => setSelectedCampaign(null)}
                className="rounded-lg p-2 text-gray-500 hover:bg-gray-100"
                aria-label="Close entries"
              >
                <X size={20} />
              </button>
            </div>

            <div className="p-5">
              {entriesLoading ? (
                <div className="flex justify-center py-8">
                  <LoaderCircle
                    className="animate-spin text-blue-600"
                    size={28}
                  />
                </div>
              ) : entries.length === 0 ? (
                <p className="py-8 text-center text-sm text-gray-500">
                  No entries found for this campaign.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-sm">
                    <thead>
                      <tr className="border-b text-xs uppercase text-gray-500">
                        <th className="px-3 py-3">Artisan</th>
                        <th className="px-3 py-3">Status</th>
                        <th className="px-3 py-3">Score</th>
                        <th className="px-3 py-3">Source</th>
                        <th className="px-3 py-3">Winner</th>
                      </tr>
                    </thead>
                    <tbody>
                      {entries.map((entry) => (
                        <tr key={entry.id} className="border-b last:border-0">
                          <td className="px-3 py-3 font-medium text-gray-900">
                            {entry.name}
                          </td>
                          <td className="px-3 py-3">
                            {entry.status}
                          </td>
                          <td className="px-3 py-3">
                            {entry.score ?? 0}
                          </td>
                          <td className="px-3 py-3">
                            {entry.attribution_source || "Unknown"}
                          </td>
                          <td className="px-3 py-3">
                            {entry.is_winner ? (
                              <span className="font-semibold text-green-700">
                                {entry.winner_tier || "Winner"}
                              </span>
                            ) : (
                              "No"
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
