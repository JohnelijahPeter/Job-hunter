import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  ExternalLink,
  RefreshCw,
  Square,
} from 'lucide-react';
import type { RoleItem, SchedulerStatus } from '../types';

interface LiveSearchViewProps {
  scheduler: SchedulerStatus;
  roles: RoleItem[];
  totalPostings: number;
  onRefreshNow: () => void;
  onCancelRefresh: () => void;
  onOpenJobs: (vacancyId?: string | null) => void;
}

function formatTimeIst(iso?: string | null): string {
  if (!iso) return '—';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleTimeString('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: true,
  });
}

function formatElapsed(startIso?: string | null, endIso?: string | null, nowMs?: number): string {
  if (!startIso) return '0s';
  const start = new Date(startIso).getTime();
  const end = endIso ? new Date(endIso).getTime() : nowMs || Date.now();
  if (Number.isNaN(start) || Number.isNaN(end)) return '0s';
  const secs = Math.max(0, Math.floor((end - start) / 1000));
  if (secs < 60) return `${secs}s`;
  return `${Math.floor(secs / 60)}m ${secs % 60}s`;
}

export const LiveSearchView: React.FC<LiveSearchViewProps> = ({
  scheduler,
  roles,
  totalPostings,
  onRefreshNow,
  onCancelRefresh,
  onOpenJobs,
}) => {
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    if (!scheduler.active) return;
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, [scheduler.active]);

  const totalSources = scheduler.total_sources || 0;
  const completedSources = scheduler.completed_sources || 0;
  const sources = scheduler.source_progress || [];
  const fractionalDone =
    sources.length > 0
      ? sources.reduce((acc, src) => {
          if (src.status === 'ok' || src.status === 'zero' || src.status === 'error' || src.status === 'blocked' || src.status === 'cancelled') {
            return acc + 1;
          }
          const tot = Math.max(1, src.step_total || 1);
          return acc + Math.min(1, (src.step_done || 0) / tot);
        }, 0)
      : completedSources;
  const denom = sources.length > 0 ? sources.length : totalSources;
  const pct = denom > 0 ? Math.min(100, Math.round((fractionalDone / denom) * 100)) : 0;

  const activeRoleNames =
    scheduler.active_roles && scheduler.active_roles.length > 0
      ? scheduler.active_roles
      : roles.filter((r) => r.state === 'enabled').map((r) => r.name);

  const keywords = scheduler.search_keywords || [];
  const logs = scheduler.activity_log || [];
  const discoveries = scheduler.recent_discoveries || [];

  return (
    <div className="space-y-4">
      {/* Header & Controls */}
      <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Activity
              className={`w-4 h-4 ${
                scheduler.active ? 'text-emerald-500 animate-pulse' : 'text-slate-500 dark:text-slate-400'
              }`}
            />
            <div>
              <h1 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Live Search Monitor
              </h1>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {scheduler.active
                  ? `Automatically scanning ${totalSources || 'enabled'} sources (${scheduler.trigger_type || 'live'})`
                  : scheduler.paused
                  ? 'Automatic refresh is currently paused'
                  : 'Most recent automatic search progression'}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <a
              href="?tab=live-search"
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 whitespace-nowrap"
            >
              <ExternalLink className="w-3.5 h-3.5" />
              <span>Open in separate tab</span>
            </a>

            <button
              type="button"
              onClick={() => onOpenJobs(null)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 whitespace-nowrap"
            >
              <span>Dashboard ({totalPostings})</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>

            {scheduler.active ? (
              <button
                type="button"
                onClick={onCancelRefresh}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300 hover:bg-amber-500/20 font-medium whitespace-nowrap"
              >
                <Square className="w-3.5 h-3.5" />
                <span>Cancel search</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={onRefreshNow}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-medium whitespace-nowrap"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>Start search now</span>
              </button>
            )}
          </div>
        </div>

        {/* Overall Progress Bar */}
        <div className="space-y-1.5 pt-1">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-medium text-slate-800 dark:text-slate-200 truncate">
              {scheduler.active
                ? scheduler.current_source || 'Preparing sources...'
                : scheduler.finished_at
                ? `Completed at ${formatTimeIst(scheduler.finished_at)}`
                : 'Ready'}
            </span>
            <span className="font-mono tabular-nums text-slate-600 dark:text-slate-300">
              {completedSources}/{totalSources || 0} sources ({pct}%)
            </span>
          </div>
          <div className="h-2 w-full rounded bg-slate-200 dark:bg-slate-800 overflow-hidden">
            <div
              className={`h-full transition-all duration-300 ${
                scheduler.errors > 0 && !scheduler.active
                  ? 'bg-amber-500'
                  : scheduler.active
                  ? 'bg-emerald-500'
                  : 'bg-blue-600'
              }`}
              style={{ width: `${scheduler.active && pct < 6 ? 6 : pct}%` }}
            />
          </div>
        </div>

        {/* Summary KPI Strip */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 pt-1">
          <div className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50">
            <div className="text-[11px] text-slate-500 dark:text-slate-400">Live Findings</div>
            <div className="text-base font-bold font-mono tabular-nums text-slate-900 dark:text-slate-100 mt-0.5">
              +{scheduler.added} new · ~{scheduler.changed} updated
            </div>
          </div>
          <div className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50">
            <div className="text-[11px] text-slate-500 dark:text-slate-400">Active Dashboard Matches</div>
            <div className="text-base font-bold font-mono tabular-nums text-slate-900 dark:text-slate-100 mt-0.5">
              {totalPostings} postings
            </div>
          </div>
          <div className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50">
            <div className="text-[11px] text-slate-500 dark:text-slate-400">Sources Completed</div>
            <div className="text-base font-bold font-mono tabular-nums text-slate-900 dark:text-slate-100 mt-0.5">
              {completedSources} / {totalSources || 0}
              {scheduler.errors > 0 ? ` (${scheduler.errors} err)` : ''}
            </div>
          </div>
          <div className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50">
            <div className="text-[11px] text-slate-500 dark:text-slate-400">Run Timing</div>
            <div className="text-base font-bold font-mono tabular-nums text-slate-900 dark:text-slate-100 mt-0.5">
              {scheduler.started_at
                ? `${formatTimeIst(scheduler.started_at)} (${formatElapsed(scheduler.started_at, scheduler.finished_at, nowMs)})`
                : 'Not started'}
            </div>
          </div>
        </div>
      </section>

      {/* What It Is Searching */}
      <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-2.5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            What Is Being Searched ({activeRoleNames.length} roles)
          </h2>
          {scheduler.run_id && (
            <span className="font-mono text-[11px] text-slate-500">Run {scheduler.run_id}</span>
          )}
        </div>
        <div className="text-slate-700 dark:text-slate-300 leading-relaxed">
          <span className="font-medium text-slate-900 dark:text-slate-100">Target roles: </span>
          {activeRoleNames.length > 0 ? activeRoleNames.join(' · ') : 'None selected'}
        </div>
        {keywords.length > 0 && (
          <div className="text-slate-500 dark:text-slate-400 leading-relaxed">
            <span className="font-medium text-slate-700 dark:text-slate-300">Query keywords: </span>
            <span className="font-mono text-[11px]">{keywords.join(', ')}</span>
          </div>
        )}
      </section>

      {/* Where It Is Searching (Per-Source & Board Progression) */}
      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Where It Is Searching — Source &amp; Board Progression
          </h2>
          <span className="text-xs text-slate-500 font-mono tabular-nums">
            {sources.length} active sources
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/70 text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                <th className="py-2.5 px-3">Source &amp; Endpoint</th>
                <th className="py-2.5 px-3">Current Step / Board</th>
                <th className="py-2.5 px-3">Progress</th>
                <th className="py-2.5 px-3">State</th>
                <th className="py-2.5 px-3 text-right">Matched / New / Upd</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {sources.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-8 px-4 text-center text-slate-500">
                    Waiting for search run details... Click Start search now to trace every source live.
                  </td>
                </tr>
              ) : (
                sources.map((src) => {
                  const subPct =
                    src.step_total > 0
                      ? Math.min(100, Math.round((src.step_done / src.step_total) * 100))
                      : 0;
                  const isSearching = src.status === 'searching';
                  const isErr = src.status === 'error' || src.status === 'blocked';
                  const isOk = src.status === 'ok' || src.status === 'zero';
                  return (
                    <tr
                      key={src.id}
                      className={isSearching ? 'bg-blue-50/50 dark:bg-blue-950/20' : ''}
                    >
                      <td className="py-2.5 px-3 max-w-[260px]">
                        <div className="font-semibold text-slate-900 dark:text-slate-100 truncate">
                          {src.name}
                        </div>
                        <div className="text-[11px] font-mono text-slate-500 truncate">
                          {src.base_url}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 max-w-[300px]">
                        <div
                          className={`truncate ${
                            isErr
                              ? 'text-red-600 dark:text-red-400'
                              : isSearching
                              ? 'text-blue-700 dark:text-blue-300 font-medium'
                              : 'text-slate-700 dark:text-slate-300'
                          }`}
                        >
                          {src.current_detail}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 w-36">
                        <div className="flex items-center gap-2">
                          <div className="flex-1 h-1.5 rounded bg-slate-200 dark:bg-slate-800 overflow-hidden">
                            <div
                              className={`h-full transition-all duration-200 ${
                                isErr
                                  ? 'bg-red-500'
                                  : isOk
                                  ? 'bg-emerald-500'
                                  : 'bg-blue-500'
                              }`}
                              style={{ width: `${isSearching && subPct < 10 ? 10 : subPct}%` }}
                            />
                          </div>
                          <span className="font-mono tabular-nums text-[11px] text-slate-500">
                            {src.step_done}/{src.step_total}
                          </span>
                        </div>
                      </td>
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        {isSearching ? (
                          <span className="inline-flex items-center gap-1.5 text-blue-600 dark:text-blue-400 font-medium">
                            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                            <span>Searching</span>
                          </span>
                        ) : isOk ? (
                          <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400 font-medium">
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            <span>{src.status === 'zero' ? 'No new' : 'Done'}</span>
                          </span>
                        ) : isErr ? (
                          <span className="inline-flex items-center gap-1 text-red-600 dark:text-red-400 font-medium">
                            <AlertCircle className="w-3.5 h-3.5" />
                            <span>{src.status}</span>
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-slate-500">
                            <Clock className="w-3.5 h-3.5" />
                            <span>{src.status}</span>
                          </span>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono tabular-nums whitespace-nowrap text-slate-700 dark:text-slate-300">
                        {src.found} · +{src.added} / ~{src.changed}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Bottom 2-Column Live Findings + Timestamped Log */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-2.5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Latest Discovered Jobs
            </h2>
            <span className="text-xs text-slate-500">Click to inspect on dashboard</span>
          </div>
          {discoveries.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">
              {scheduler.active ? 'Waiting for first matching jobs...' : 'No new discoveries in this run yet.'}
            </p>
          ) : (
            <div className="divide-y divide-slate-200 dark:divide-slate-800 text-xs">
              {discoveries.map((d, idx) => (
                <button
                  key={`${d.title}-${idx}`}
                  type="button"
                  onClick={() => onOpenJobs(d.id || null)}
                  className="w-full py-2 text-left flex items-center justify-between gap-3 hover:bg-slate-50 dark:hover:bg-slate-800/40 px-1 rounded"
                >
                  <div className="min-w-0">
                    <div className="font-medium text-slate-900 dark:text-slate-100 truncate">
                      {d.title}
                    </div>
                    <div className="text-slate-500 truncate">
                      {d.employer}{d.source ? ` · ${d.source}` : ''}
                    </div>
                  </div>
                  <ArrowRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-2.5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Live Search Activity Log
            </h2>
            <span className="font-mono text-[11px] text-slate-500">{logs.length} events</span>
          </div>
          {logs.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">No activity logged yet.</p>
          ) : (
            <div className="max-h-64 overflow-y-auto divide-y divide-slate-200/70 dark:divide-slate-800/70 text-xs">
              {logs.map((entry, idx) => (
                <div key={`${entry.ts}-${idx}`} className="py-1.5 flex items-start gap-2.5 font-mono text-[11px]">
                  <span className="text-slate-400 shrink-0 tabular-nums">
                    {formatTimeIst(entry.ts)}
                  </span>
                  <span className="font-semibold text-slate-700 dark:text-slate-200 shrink-0 max-w-[150px] truncate">
                    {entry.source}
                  </span>
                  <span
                    className={
                      entry.kind === 'error'
                        ? 'text-red-500'
                        : entry.kind === 'batch'
                        ? 'text-emerald-600 dark:text-emerald-400'
                        : 'text-slate-600 dark:text-slate-400'
                    }
                  >
                    {entry.message}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
};
