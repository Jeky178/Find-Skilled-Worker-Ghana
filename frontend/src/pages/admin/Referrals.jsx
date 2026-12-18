
import { useCallback, useEffect, useState } from "react";
import api from "../../services/api";

const tabs = ["Referrals", "Reward rules", "Rewards", "Settings"];

function date(value) {
  return value ? new Date(value).toLocaleString() : "—";
}

function money(value, currency = "GHS") {
  if (value == null) return "—";
  return `${currency} ${Number(value).toFixed(2)}`;
}

function Status({ value }) {
  const styles = {
    qualified: "bg-green-100 text-green-800",
    verified: "bg-blue-100 text-blue-800",
    rejected: "bg-red-100 text-red-800",
    pending: "bg-amber-100 text-amber-800",
    approved: "bg-blue-100 text-blue-800",
    fulfilled: "bg-green-100 text-green-800",
  };
  return (
    <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${styles[value] || "bg-slate-100 text-slate-700"}`}>
      {value || "unknown"}
    </span>
  );
}

function Panel({ title, children }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5">
      <h2 className="mb-4 text-lg font-bold text-slate-900">{title}</h2>
      {children}
    </section>
  );
}

function Field({ label, children }) {
  return (
    <label className="block space-y-1">
      <span className="text-sm font-semibold text-slate-700">{label}</span>
      {children}
    </label>
  );
}

const inputClass = "w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-600 focus:outline-none";
const buttonClass = "rounded-lg bg-brand-800 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-900 disabled:opacity-50";
const secondaryButton = "rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50";

export default function Referrals() {
  const [tab, setTab] = useState("Referrals");
  const [referrals, setReferrals] = useState([]);
  const [rewards, setRewards] = useState([]);
  const [rules, setRules] = useState([]);
  const [settings, setSettings] = useState({
    min_profile_completeness: 70,
    min_portfolio_items: 3,
    require_verification: true,
  });
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [rewardStatus, setRewardStatus] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [rejecting, setRejecting] = useState(null);
  const [rejectReason, setRejectReason] = useState("");
  const [decision, setDecision] = useState(null);
  const [decisionNote, setDecisionNote] = useState("");
  const [ruleForm, setRuleForm] = useState({
    name: "",
    description: "",
    reward_type: "premium_days",
    value: "7",
    currency: "GHS",
    qualified_referrals_required: "1",
    repeatable: false,
    is_active: true,
  });

  const loadReferrals = useCallback(async () => {
    const response = await api.get("/api/admin/referrals", {
      params: { page, page_size: 20, ...(status ? { status } : {}) },
    });
    setReferrals(response.data.items || []);
    setTotalPages(response.data.pages || 1);
  }, [page, status]);

  const loadRewards = useCallback(async () => {
    const response = await api.get("/api/admin/referrals/rewards", {
      params: { page: 1, page_size: 50, ...(rewardStatus ? { status: rewardStatus } : {}) },
    });
    setRewards(response.data.items || []);
  }, [rewardStatus]);

  const loadRules = useCallback(async () => {
    const response = await api.get("/api/admin/referrals/rules");
    setRules(Array.isArray(response.data) ? response.data : response.data.items || []);
  }, []);

  const loadSettings = useCallback(async () => {
    const response = await api.get("/api/admin/referrals/settings");
    setSettings(response.data);
  }, []);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      if (tab === "Referrals") await loadReferrals();
      if (tab === "Rewards") await loadRewards();
      if (tab === "Reward rules") await loadRules();
      if (tab === "Settings") await loadSettings();
    } catch (err) {
      setError(err.response?.data?.detail || "Could not load referral administration data.");
    } finally {
      setLoading(false);
    }
  }, [tab, loadReferrals, loadRewards, loadRules, loadSettings]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function rejectReferral(id) {
    if (!rejectReason.trim()) {
      setError("Enter a reason before rejecting this referral.");
      return;
    }
    try {
      await api.post(`/api/admin/referrals/${id}/reject`, { reason: rejectReason.trim() });
      setRejecting(null);
      setRejectReason("");
      setNotice("Referral rejected.");
      await loadReferrals();
    } catch (err) {
      setError(err.response?.data?.detail || "Could not reject referral.");
    }
  }

  async function restoreReferral(id) {
    if (!window.confirm("Restore this referral?")) return;
    try {
      await api.post(`/api/admin/referrals/${id}/restore`);
      setNotice("Referral restored.");
      await loadReferrals();
    } catch (err) {
      setError(err.response?.data?.detail || "Could not restore referral.");
    }
  }

  async function saveSettings(event) {
    event.preventDefault();
    setError("");
    try {
      const response = await api.put("/api/admin/referrals/settings", {
        min_profile_completeness: Number(settings.min_profile_completeness),
        min_portfolio_items: Number(settings.min_portfolio_items),
        require_verification: Boolean(settings.require_verification),
      });
      setSettings(response.data);
      setNotice("Qualification settings saved.");
    } catch (err) {
      setError(err.response?.data?.detail || "Could not save settings.");
    }
  }

  async function createRule(event) {
    event.preventDefault();
    setError("");
    const payload = {
      name: ruleForm.name.trim(),
      description: ruleForm.description.trim() || null,
      reward_type: ruleForm.reward_type,
      qualified_referrals_required: Number(ruleForm.qualified_referrals_required),
      repeatable: ruleForm.repeatable,
      is_active: ruleForm.is_active,
    };
    if (["premium_days", "featured_days", "cash"].includes(ruleForm.reward_type)) {
      payload.value = Number(ruleForm.value);
    }
    if (ruleForm.reward_type === "cash") payload.currency = ruleForm.currency.toUpperCase();

    try {
      await api.post("/api/admin/referrals/rules", payload);
      setNotice("Reward rule created.");
      setRuleForm({
        name: "",
        description: "",
        reward_type: "premium_days",
        value: "7",
        currency: "GHS",
        qualified_referrals_required: "1",
        repeatable: false,
        is_active: true,
      });
      await loadRules();
    } catch (err) {
      setError(err.response?.data?.detail || "Could not create reward rule.");
    }
  }

  async function toggleRule(rule) {
    try {
      await api.patch(`/api/admin/referrals/rules/${rule.id}`, {
        is_active: !rule.is_active,
      });
      setNotice("Reward rule updated.");
      await loadRules();
    } catch (err) {
      setError(err.response?.data?.detail || "Could not update reward rule.");
    }
  }

  async function submitDecision(event) {
    event.preventDefault();
    if (!decision) return;
    try {
      await api.post(`/api/admin/referrals/rewards/${decision.id}/decision`, {
        action: decision.action,
        note: decisionNote.trim() || null,
      });
      setNotice(`Reward ${decision.action} decision recorded.`);
      setDecision(null);
      setDecisionNote("");
      await loadRewards();
    } catch (err) {
      setError(err.response?.data?.detail || "Could not record reward decision.");
    }
  }

  function changeTab(next) {
    setTab(next);
    setError("");
    setNotice("");
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Referral programme</h1>
        <p className="mt-1 text-sm text-slate-600">Manage referrals, qualification requirements, reward rules and reward decisions.</p>
      </div>

      <div className="flex gap-2 overflow-x-auto border-b border-slate-200 pb-3">
        {tabs.map((item) => (
          <button key={item} onClick={() => changeTab(item)}
            className={`shrink-0 rounded-full px-4 py-2 text-sm font-semibold ${tab === item ? "bg-brand-800 text-white" : "text-slate-600 hover:bg-slate-100"}`}>
            {item}
          </button>
        ))}
      </div>

      {error && <div role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-800">{error}</div>}
      {notice && <div role="status" className="rounded-xl bg-green-50 p-3 text-sm text-green-800">{notice}</div>}
      {loading && <p className="text-sm text-slate-500">Loading…</p>}

      {tab === "Referrals" && (
        <Panel title="Registered referrals">
          <div className="mb-4 flex flex-wrap items-end gap-3">
            <Field label="Filter by status">
              <select className={inputClass} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
                <option value="">All statuses</option>
                <option value="pending">Pending</option>
                <option value="registered">Registered</option>
                <option value="verified">Verified</option>
                <option value="qualified">Qualified</option>
                <option value="rejected">Rejected</option>
              </select>
            </Field>
            <button className={secondaryButton} onClick={refresh}>Refresh</button>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[850px] text-left text-sm">
              <thead className="border-b bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="p-3">Referrer</th><th className="p-3">New artisan</th>
                  <th className="p-3">Status</th><th className="p-3">Source</th>
                  <th className="p-3">Registered</th><th className="p-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {referrals.map((item) => (
                  <tr key={item.id}>
                    <td className="p-3"><div className="font-semibold">{item.referrer_name}</div><div className="text-xs text-slate-500">ID: {item.referrer_id}</div></td>
                    <td className="p-3"><div className="font-semibold">{item.referred_name}</div><div className="text-xs text-slate-500">ID: {item.referred_artisan_id}</div></td>
                    <td className="p-3"><Status value={item.status} />{item.reject_reason && <p className="mt-1 max-w-48 text-xs text-red-700">{item.reject_reason}</p>}</td>
                    <td className="p-3">{item.source || "—"}</td>
                    <td className="p-3">{date(item.registered_at)}</td>
                    <td className="p-3">
                      {item.status === "rejected" ? (
                        <button className={secondaryButton} onClick={() => restoreReferral(item.id)}>Restore</button>
                      ) : item.status !== "qualified" ? (
                        <button className="rounded-lg border border-red-200 px-3 py-2 text-xs font-semibold text-red-700 hover:bg-red-50" onClick={() => { setRejecting(item); setRejectReason(""); }}>Reject</button>
                      ) : <span className="text-xs text-slate-400">No action</span>}
                    </td>
                  </tr>
                ))}
                {referrals.length === 0 && <tr><td colSpan="6" className="p-6 text-center text-slate-500">No referrals found.</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="mt-4 flex items-center justify-between text-sm">
            <span className="text-slate-500">Page {page} of {totalPages}</span>
            <div className="flex gap-2">
              <button className={secondaryButton} disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
              <button className={secondaryButton} disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>Next</button>
            </div>
          </div>
        </Panel>
      )}

      {tab === "Reward rules" && (
        <div className="space-y-5">
          <Panel title="Create reward rule">
            <form onSubmit={createRule} className="grid gap-4 md:grid-cols-2">
              <Field label="Rule name"><input className={inputClass} required minLength="2" maxLength="100" value={ruleForm.name} onChange={(e) => setRuleForm({ ...ruleForm, name: e.target.value })} /></Field>
              <Field label="Reward type">
                <select className={inputClass} value={ruleForm.reward_type} onChange={(e) => setRuleForm({ ...ruleForm, reward_type: e.target.value })}>
                  <option value="premium_days">Premium days</option><option value="featured_days">Featured days</option>
                  <option value="badge">Badge</option><option value="other_non_cash">Other non-cash</option><option value="cash">Cash</option>
                </select>
              </Field>
              <Field label="Description"><input className={inputClass} maxLength="300" value={ruleForm.description} onChange={(e) => setRuleForm({ ...ruleForm, description: e.target.value })} placeholder="Describe the reward or badge" /></Field>
              {["premium_days", "featured_days", "cash"].includes(ruleForm.reward_type) && (
                <Field label={ruleForm.reward_type === "cash" ? "Cash amount" : "Number of days"}>
                  <input className={inputClass} type="number" min="0.01" step="0.01" required value={ruleForm.value} onChange={(e) => setRuleForm({ ...ruleForm, value: e.target.value })} />
                </Field>
              )}
              {ruleForm.reward_type === "cash" && <Field label="Currency"><input className={inputClass} maxLength="3" value={ruleForm.currency} onChange={(e) => setRuleForm({ ...ruleForm, currency: e.target.value })} /></Field>}
              <Field label="Qualified referrals required"><input className={inputClass} type="number" min="1" max="1000" required value={ruleForm.qualified_referrals_required} onChange={(e) => setRuleForm({ ...ruleForm, qualified_referrals_required: e.target.value })} /></Field>
              <div className="flex flex-wrap items-center gap-5">
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={ruleForm.repeatable} onChange={(e) => setRuleForm({ ...ruleForm, repeatable: e.target.checked })} /> Repeatable</label>
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={ruleForm.is_active} onChange={(e) => setRuleForm({ ...ruleForm, is_active: e.target.checked })} /> Active</label>
              </div>
              <div className="md:col-span-2"><button className={buttonClass} type="submit">Create rule</button></div>
              {ruleForm.reward_type === "cash" && <p className="md:col-span-2 text-xs text-amber-700">Cash rewards may be blocked by the server unless REFERRAL_CASH_REWARDS_ENABLED is enabled. Creating a rule does not transfer money.</p>}
            </form>
          </Panel>

          <Panel title="Existing reward rules">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[700px] text-left text-sm">
                <thead className="border-b bg-slate-50 text-xs uppercase text-slate-500"><tr><th className="p-3">Rule</th><th className="p-3">Reward</th><th className="p-3">Threshold</th><th className="p-3">Repeatable</th><th className="p-3">Status</th><th className="p-3">Action</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {rules.map((rule) => (
                    <tr key={rule.id}>
                      <td className="p-3"><strong>{rule.name}</strong><div className="text-xs text-slate-500">{rule.description}</div></td>
                      <td className="p-3">{rule.reward_type === "cash" ? money(rule.value, rule.currency) : rule.value != null ? `${rule.value} ${rule.reward_type === "premium_days" || rule.reward_type === "featured_days" ? "days" : ""}` : rule.description || rule.reward_type}</td>
                      <td className="p-3">{rule.qualified_referrals_required}</td><td className="p-3">{rule.repeatable ? "Yes" : "No"}</td>
                      <td className="p-3"><Status value={rule.is_active ? "active" : "inactive"} /></td>
                      <td className="p-3"><button className={secondaryButton} onClick={() => toggleRule(rule)}>{rule.is_active ? "Deactivate" : "Activate"}</button></td>
                    </tr>
                  ))}
                  {rules.length === 0 && <tr><td colSpan="6" className="p-5 text-center text-slate-500">No reward rules created.</td></tr>}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      )}

      {tab === "Rewards" && (
        <Panel title="Reward decisions">
          <div className="mb-4 flex flex-wrap items-end gap-3">
            <Field label="Filter by status">
              <select className={inputClass} value={rewardStatus} onChange={(e) => setRewardStatus(e.target.value)}>
                <option value="">All statuses</option><option value="pending">Pending</option><option value="approved">Approved</option><option value="rejected">Rejected</option><option value="fulfilled">Fulfilled</option>
              </select>
            </Field>
            <button className={secondaryButton} onClick={loadRewards}>Refresh</button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[850px] text-left text-sm">
              <thead className="border-b bg-slate-50 text-xs uppercase text-slate-500"><tr><th className="p-3">Artisan</th><th className="p-3">Reward</th><th className="p-3">Rule</th><th className="p-3">Status</th><th className="p-3">Created</th><th className="p-3">Decision</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {rewards.map((item) => (
                  <tr key={item.id}>
                    <td className="p-3"><strong>{item.artisan_name}</strong><div className="text-xs text-slate-500">ID: {item.artisan_id}</div></td>
                    <td className="p-3">{item.reward}<div className="text-xs text-slate-500">{item.reward_type}</div></td>
                    <td className="p-3">{item.rule_name}<div className="text-xs text-slate-500">Award #{item.award_number}</div></td>
                    <td className="p-3"><Status value={item.status} />{item.admin_note && <p className="mt-1 max-w-48 text-xs text-slate-500">{item.admin_note}</p>}</td>
                    <td className="p-3">{date(item.created_at)}</td>
                    <td className="p-3">
                      {item.status === "pending" ? (
                        <div className="flex flex-wrap gap-2">
                          <button className={buttonClass} onClick={() => { setDecision({ id: item.id, action: "approve" }); setDecisionNote(""); }}>Approve</button>
                          <button className="rounded-lg border border-red-200 px-3 py-2 text-xs font-semibold text-red-700" onClick={() => { setDecision({ id: item.id, action: "reject" }); setDecisionNote(""); }}>Reject</button>
                        </div>
                      ) : item.status === "approved" ? (
                        <button className={secondaryButton} onClick={() => { setDecision({ id: item.id, action: "fulfil" }); setDecisionNote(""); }}>Mark fulfilled</button>
                      ) : <span className="text-xs text-slate-400">No action</span>}
                    </td>
                  </tr>
                ))}
                {rewards.length === 0 && <tr><td colSpan="6" className="p-5 text-center text-slate-500">No rewards found.</td></tr>}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {tab === "Settings" && (
        <Panel title="Referral qualification requirements">
          <form onSubmit={saveSettings} className="max-w-xl space-y-5">
            <Field label="Minimum profile completeness (%)">
              <input className={inputClass} type="number" min="0" max="100" required value={settings.min_profile_completeness} onChange={(e) => setSettings({ ...settings, min_profile_completeness: e.target.value })} />
            </Field>
            <Field label="Minimum portfolio items">
              <input className={inputClass} type="number" min="0" max="50" required value={settings.min_portfolio_items} onChange={(e) => setSettings({ ...settings, min_portfolio_items: e.target.value })} />
            </Field>
            <label className="flex items-center gap-2 text-sm font-medium text-slate-700">
              <input type="checkbox" checked={Boolean(settings.require_verification)} onChange={(e) => setSettings({ ...settings, require_verification: e.target.checked })} />
              Require artisan verification
            </label>
            <button className={buttonClass} type="submit">Save qualification settings</button>
          </form>
        </Panel>
      )}

      {rejecting && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4">
          <form onSubmit={(e) => { e.preventDefault(); rejectReferral(rejecting.id); }} className="w-full max-w-md space-y-4 rounded-2xl bg-white p-6 shadow-xl">
            <h2 className="text-lg font-bold">Reject referral</h2>
            <p className="text-sm text-slate-600">Referral for {rejecting.referred_name}</p>
            <Field label="Reason"><textarea className={inputClass} rows="3" minLength="3" maxLength="200" required value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} /></Field>
            <div className="flex justify-end gap-2"><button type="button" className={secondaryButton} onClick={() => setRejecting(null)}>Cancel</button><button className="rounded-lg bg-red-700 px-4 py-2 text-sm font-semibold text-white">Confirm rejection</button></div>
          </form>
        </div>
      )}

      {decision && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4">
          <form onSubmit={submitDecision} className="w-full max-w-md space-y-4 rounded-2xl bg-white p-6 shadow-xl">
            <h2 className="text-lg font-bold">Confirm reward decision</h2>
            <p className="text-sm text-slate-600">Action: {decision.action}</p>
            <Field label={decision.action === "reject" ? "Reason (required)" : "Admin note (optional)"}>
              <textarea className={inputClass} rows="3" maxLength="500" required={decision.action === "reject"} value={decisionNote} onChange={(e) => setDecisionNote(e.target.value)} />
            </Field>
            <div className="rounded-lg bg-amber-50 p-3 text-xs text-amber-800">This records the decision only. It does not transfer funds or automatically apply a Premium or Featured benefit.</div>
            <div className="flex justify-end gap-2"><button type="button" className={secondaryButton} onClick={() => setDecision(null)}>Cancel</button><button className={buttonClass}>Confirm</button></div>
          </form>
        </div>
      )}
    </div>
  );
}
