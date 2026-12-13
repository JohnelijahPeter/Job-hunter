import React, { useEffect, useState } from 'react';
import { Camera, Download } from 'lucide-react';
import { apiDownloadBlob, apiGet, apiSend } from '../api';

interface InsightsViewProps {
  selectedRoleIds: string[];
  batchVersion: number;
  onDrillDownToJobs: (patch: { role_id?: string; query?: string }) => void;
}

export const InsightsView: React.FC<InsightsViewProps> = ({
  selectedRoleIds,
  batchVersion,
  onDrillDownToJobs,
}) => {
  const [tab, setTab] = useState<'demand' | 'skills' | 'location' | 'personal' | 'quality'>('demand');
  const [data, setData] = useState<any>(null);
  const [snapshots, setSnapshots] = useState<any[]>([]);
  const [compareSnap, setCompareSnap] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  const loadInsights = async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      for (const rid of selectedRoleIds) qs.append('role_ids', rid);
      const [ins, snaps] = await Promise.all([
        apiGet<any>(`/api/insights?${qs.toString()}`),
        apiGet<{ snapshots: any[] }>('/api/insights/snapshots'),
      ]);
      setData(ins);
      setSnapshots(snaps.snapshots);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadInsights();
  }, [batchVersion, selectedRoleIds.join(',')]);

  const handleSaveSnapshot = async () => {
    await apiSend('POST', '/api/insights/snapshots', {
      title: `Report ${new Date().toLocaleDateString()}`,
      filter_scope: { role_ids: selectedRoleIds, india_eligible_only: true },
    });
    await loadInsights();
  };

  if (loading && !data) {
    return <div className="py-12 text-center text-sm text-slate-500">Computing market insights...</div>;
  }
  if (!data) return null;

  const den = data.denominators;

  return (
    <div className="space-y-4">
      {/* Top Metric Denominators Strip */}
      <section className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3">
        {[
          { label: 'Active Postings', value: den.active_postings, sub: `${den.confirmed_openings} confirmed openings`, onClick: () => onDrillDownToJobs({}) },
          { label: 'New (24h / 7d)', value: `${den.new_24h} / ${den.new_7d}`, sub: `${den.new_30d} in 30d`, onClick: () => onDrillDownToJobs({}) },
          { label: 'Confirmed Closures', value: den.closed_postings, sub: 'Preserved for history' },
          { label: 'Full Descriptions', value: `${den.full_description_pct}%`, sub: `${den.full_description_count}/${den.active_postings} postings` },
          { label: 'Missing Salary', value: den.missing_salary_count, sub: `of ${den.active_postings} active` },
          { label: 'Active Sources', value: `${den.successful_sources_count}/${den.active_sources_count}`, sub: `Updated ${data.generated_at.slice(11, 16)} UTC` },
        ].map((kpi) => (
          <button
            key={kpi.label}
            type="button"
            onClick={kpi.onClick}
            className="text-left p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] hover:border-blue-500/40 transition-colors"
          >
            <div className="text-xs text-slate-500 dark:text-slate-400">{kpi.label}</div>
            <div className="text-xl font-bold font-mono tabular-nums text-slate-900 dark:text-slate-100 mt-1">{kpi.value}</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">{kpi.sub}</div>
          </button>
        ))}
      </section>

      {/* Tabs + Snapshot Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1 p-1 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827]">
          {[
            { id: 'demand', label: 'Demand by role' },
            { id: 'skills', label: 'Skills & responsibilities' },
            { id: 'location', label: 'Location & compensation' },
            { id: 'personal', label: 'Personal opportunities' },
            { id: 'quality', label: 'Collection quality' },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id as any)}
              className={`px-3 py-1.5 text-xs font-medium rounded-md ${
                tab === t.id ? 'bg-blue-600 text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={compareSnap?.id || ''}
            onChange={(e) => {
              const found = snapshots.find((s) => s.id === e.target.value);
              setCompareSnap(found || null);
            }}
            aria-label="Past snapshot comparison"
            className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
          >
            <option value="">Saved snapshots ({snapshots.length})</option>
            {snapshots.map((s) => (
              <option key={s.id} value={s.id}>{s.title} · {s.created_at.slice(0, 16)}</option>
            ))}
          </select>
          <button
            type="button"
            onClick={handleSaveSnapshot}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <Camera className="w-3.5 h-3.5" />
            <span>Save snapshot</span>
          </button>
          <button
            type="button"
            onClick={() => apiDownloadBlob('POST', '/api/insights/export', 'jobhunter_insights.csv', { format: 'csv', role_ids: selectedRoleIds })}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
          >
            <Download className="w-3.5 h-3.5" />
            <span>CSV</span>
          </button>
          <button
            type="button"
            onClick={() => apiDownloadBlob('POST', '/api/insights/export', 'jobhunter_insights.xlsx', { format: 'xlsx', role_ids: selectedRoleIds })}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
          >
            <Download className="w-3.5 h-3.5" />
            <span>XLSX</span>
          </button>
        </div>
      </div>

      {compareSnap && (
        <div className="p-3.5 rounded-xl border border-blue-500/40 bg-blue-500/10 text-xs space-y-1">
          <div className="font-semibold text-blue-800 dark:text-blue-200">
            Historical Report: {compareSnap.title} ({compareSnap.created_at})
          </div>
          <p className="text-slate-700 dark:text-slate-300">{compareSnap.summary_text}</p>
        </div>
      )}

      {/* Tab Content */}
      {tab === 'demand' && (
        <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/70 text-slate-500">
                <th className="py-2.5 px-3">Role</th>
                <th className="py-2.5 px-3">Category</th>
                <th className="py-2.5 px-3 text-right">Active Postings</th>
                <th className="py-2.5 px-3 text-right">Confirmed Openings</th>
                <th className="py-2.5 px-3 text-right">New 24h / 7d</th>
                <th className="py-2.5 px-3 text-right">Closures</th>
                <th className="py-2.5 px-3 text-right">India Remote %</th>
                <th className="py-2.5 px-3 text-right">Overlapping</th>
                <th className="py-2.5 px-3 text-right">Period Comparison</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {data.demand_by_role.map((r: any) => (
                <tr
                  key={r.role_id}
                  onClick={() => onDrillDownToJobs({ role_id: r.role_id })}
                  className="hover:bg-slate-50 dark:hover:bg-slate-800/50 cursor-pointer"
                >
                  <td className="py-2.5 px-3 font-medium text-slate-900 dark:text-slate-100">
                    {r.role_name} {r.state === 'paused' ? <span className="text-amber-500">(paused)</span> : ''}
                  </td>
                  <td className="py-2.5 px-3 text-slate-500">{r.category}</td>
                  <td className="py-2.5 px-3 text-right font-mono tabular-nums">{r.active_postings}</td>
                  <td className="py-2.5 px-3 text-right font-mono tabular-nums">{r.confirmed_openings} ({r.unknown_openings_postings} unk)</td>
                  <td className="py-2.5 px-3 text-right font-mono tabular-nums">{r.new_24h} / {r.new_7d}</td>
                  <td className="py-2.5 px-3 text-right font-mono tabular-nums">{r.closures}</td>
                  <td className="py-2.5 px-3 text-right font-mono tabular-nums">{r.india_remote_share_pct}%</td>
                  <td className="py-2.5 px-3 text-right font-mono tabular-nums">{r.overlapping_postings}</td>
                  <td className="py-2.5 px-3 text-right font-mono tabular-nums text-slate-500">{r.trend_status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {tab === 'skills' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-3">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Top Skills, Tools &amp; Certifications</h3>
            <div className="divide-y divide-slate-200 dark:divide-slate-800 text-xs">
              {data.skills_and_responsibilities.top_skills.map((s: any) => (
                <button
                  key={s.term}
                  type="button"
                  onClick={() => onDrillDownToJobs({ query: `"${s.term}"` })}
                  className="w-full py-2 flex items-center justify-between gap-3 text-left hover:bg-slate-50 dark:hover:bg-slate-800/40 px-1 rounded"
                >
                  <div>
                    <span className="font-medium text-slate-900 dark:text-slate-100">{s.term}</span>
                    <span className="text-slate-500"> · {s.kind}</span>
                  </div>
                  <div className="font-mono tabular-nums text-slate-600 dark:text-slate-300">
                    {s.total_vacancies} ({s.pct_active}%) · req {s.required_count} / pref {s.preferred_count}
                  </div>
                </button>
              ))}
            </div>
          </section>

          <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-3">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Recurring Responsibilities</h3>
            <div className="divide-y divide-slate-200 dark:divide-slate-800 text-xs">
              {data.skills_and_responsibilities.top_duties.length === 0 ? (
                <p className="text-slate-500 py-4">No recurring duties extracted yet.</p>
              ) : (
                data.skills_and_responsibilities.top_duties.map((d: any) => (
                  <div key={d.term} className="py-2 flex items-center justify-between gap-3">
                    <span className="text-slate-800 dark:text-slate-200">{d.term}</span>
                    <span className="font-mono tabular-nums text-slate-500 shrink-0">{d.total_vacancies} ({d.pct_active}%)</span>
                  </div>
                ))
              )}
            </div>
          </section>
        </div>
      )}

      {tab === 'location' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 text-xs">
          <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-2">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Top Hiring Employers</h3>
            {data.location_and_compensation.top_employers.map((e: any) => (
              <button
                key={e.employer}
                type="button"
                onClick={() => onDrillDownToJobs({ query: `employer:"${e.employer}"` })}
                className="w-full py-1.5 flex items-center justify-between text-left hover:underline"
              >
                <span>{e.employer}</span>
                <span className="font-mono tabular-nums text-slate-500">{e.postings} jobs · {e.confirmed_openings} open</span>
              </button>
            ))}
          </section>

          <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-2">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Cities &amp; Remote Eligibility</h3>
            {data.location_and_compensation.top_locations.map((l: any) => (
              <div key={l.location} className="py-1.5 flex items-center justify-between">
                <span>{l.location}</span>
                <span className="font-mono tabular-nums text-slate-500">{l.postings} jobs</span>
              </div>
            ))}
          </section>

          <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-2">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Compensation &amp; Experience</h3>
            {data.location_and_compensation.salary_medians.length === 0 ? (
              <p className="text-slate-500">No published salary bands in active postings.</p>
            ) : (
              data.location_and_compensation.salary_medians.map((sm: any) => (
                <div key={`${sm.currency}-${sm.period}`} className="py-1.5 flex items-center justify-between font-mono tabular-nums">
                  <span>{sm.currency} ({sm.period}, n={sm.sample_size})</span>
                  <span>Median {sm.median.toLocaleString()}</span>
                </div>
              ))
            )}
            <div className="pt-2 border-t border-slate-200 dark:border-slate-800">
              Median experience: {data.location_and_compensation.experience_median_years ?? 'Not published'} yrs (n={data.location_and_compensation.experience_sample_size})
            </div>
          </section>
        </div>
      )}

      {tab === 'personal' && (
        <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-4 text-xs">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div><span className="text-slate-500">Strong Apply-Now Matches:</span> <strong className="font-mono">{data.personal_opportunities.strong_matches}</strong></div>
            <div><span className="text-slate-500">Nearing Deadline (7d):</span> <strong className="font-mono">{data.personal_opportunities.nearing_deadline}</strong></div>
            <div><span className="text-slate-500">Shortlist → Apply:</span> <strong className="font-mono">{data.personal_opportunities.shortlist_to_apply_pct}%</strong></div>
            <div><span className="text-slate-500">Apply → Interview:</span> <strong className="font-mono">{data.personal_opportunities.apply_to_interview_pct}%</strong></div>
          </div>
          <div>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100 mb-2">Skill-Gap Simulation (Top Skills Closing Profile Gaps)</h3>
            {data.personal_opportunities.skill_simulations.length === 0 ? (
              <p className="text-slate-500">Confirm your candidate profile in Résumé to simulate gap closure.</p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {data.personal_opportunities.skill_simulations.map((sim: any) => (
                  <div key={sim.skill} className="flex items-center justify-between px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-800">
                    <span className="font-medium">{sim.skill}</span>
                    <span className="font-mono text-blue-600 dark:text-blue-400">Closes {sim.gaps_closed} job gaps</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {tab === 'quality' && (
        <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-3 text-xs">
          <div className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50">
            <div className="font-semibold text-slate-900 dark:text-slate-100 mb-1">Collection Summary</div>
            <p className="text-slate-700 dark:text-slate-300">{data.collection_quality.summary}</p>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 font-mono tabular-nums">
            <div>Duplicates merged: {data.collection_quality.duplicates_removed}</div>
            <div>Partial descriptions: {data.collection_quality.partial_descriptions}</div>
            <div>Coverage status: {data.collection_quality.incomplete_coverage ? 'Incomplete (errors reported)' : 'Nominal'}</div>
          </div>
        </section>
      )}
    </div>
  );
};
