import React, { useEffect, useState } from 'react';
import { Activity, AlertTriangle, CheckCircle2, PauseCircle, ShieldCheck } from 'lucide-react';
import type { SchedulerStatus } from '../types';

interface LiveStatusBarProps {
  scheduler: SchedulerStatus;
  hostMode: string;
  onOpenMonitor: () => void;
  onOpenDiagnostics: () => void;
}

function formatShortIst(iso?: string | null): string {
  if (!iso) return 'Not run yet';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return `${dt.toLocaleTimeString('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  })} IST`;
}

export const LiveStatusBar: React.FC<LiveStatusBarProps> = ({
  scheduler,
  hostMode,
  onOpenMonitor,
  onOpenDiagnostics,
}) => {
  const [elapsedSec, setElapsedSec] = useState(0);

  useEffect(() => {
    if (!scheduler.active || !scheduler.started_at) {
      setElapsedSec(0);
      return;
    }
    const calc = () => {
      const st = new Date(scheduler.started_at || '').getTime();
      if (!Number.isNaN(st)) {
        setElapsedSec(Math.max(0, Math.floor((Date.now() - st) / 1000)));
      }
    };
    calc();
    const id = setInterval(calc, 1000);
    return () => clearInterval(id);
  }, [scheduler.active, scheduler.started_at]);

  const sources = scheduler.source_progress || [];
  const denom = sources.length > 0 ? sources.length : scheduler.total_sources || 0;
  const fractional =
    sources.length > 0
      ? sources.reduce((acc, s) => {
          if (['ok', 'zero', 'error', 'blocked', 'cancelled'].includes(s.status)) return acc + 1;
          return acc + Math.min(1, (s.step_done || 0) / Math.max(1, s.step_total || 1));
        }, 0)
      : scheduler.completed_sources;
  const pct = denom > 0 ? Math.min(100, Math.round((fractional / denom) * 100)) : 0;

  return (
    <footer className="h-9 shrink-0 border-t border-slate-200 dark:border-slate-800 bg-[#F8FAFC] dark:bg-[#0F172A] px-4 flex items-center justify-between gap-4 text-xs select-none">
      <div className="flex items-center gap-3 min-w-0">
        {scheduler.active ? (
          <button
            type="button"
            onClick={onOpenMonitor}
            className="inline-flex items-center gap-2 text-emerald-700 dark:text-emerald-400 font-medium hover:underline min-w-0"
          >
            <Activity className="w-3.5 h-3.5 shrink-0 animate-pulse" />
            <span className="whitespace-nowrap font-semibold">Searching</span>
            <span className="text-slate-400 dark:text-slate-600" aria-hidden="true">·</span>
            <span className="font-mono tabular-nums truncate text-slate-700 dark:text-slate-200">
              {pct}% ({scheduler.completed_sources}/{scheduler.total_sources || '?'})
              {scheduler.current_source ? ` · ${scheduler.current_source}` : ''}
              {` · +${scheduler.added} new, ~${scheduler.changed} updated`}
              {elapsedSec > 0 ? ` · ${elapsedSec}s` : ''}
            </span>
          </button>
        ) : scheduler.paused ? (
          <div className="inline-flex items-center gap-2 text-amber-700 dark:text-amber-400 font-medium min-w-0">
            <PauseCircle className="w-3.5 h-3.5 shrink-0" />
            <span className="whitespace-nowrap">Paused</span>
            <span className="text-slate-400 dark:text-slate-600" aria-hidden="true">·</span>
            <span className="text-slate-600 dark:text-slate-400 truncate">
              Automatic background search paused
            </span>
          </div>
        ) : scheduler.stale || scheduler.errors > 0 ? (
          <button
            type="button"
            onClick={onOpenMonitor}
            className="inline-flex items-center gap-2 text-amber-700 dark:text-amber-400 font-medium hover:underline min-w-0"
          >
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span className="whitespace-nowrap">Attention needed</span>
            <span className="text-slate-400 dark:text-slate-600" aria-hidden="true">·</span>
            <span className="font-mono tabular-nums truncate text-slate-600 dark:text-slate-300">
              {scheduler.errors} source error(s) · +{scheduler.added} new · Last checked {formatShortIst(scheduler.finished_at)}
            </span>
          </button>
        ) : (
          <div className="inline-flex items-center gap-2 text-slate-600 dark:text-slate-300 min-w-0">
            <CheckCircle2 className="w-3.5 h-3.5 shrink-0 text-slate-500 dark:text-slate-400" />
            <span className="font-medium whitespace-nowrap">Idle</span>
            <span className="text-slate-400 dark:text-slate-600" aria-hidden="true">·</span>
            <span className="font-mono tabular-nums truncate text-slate-500 dark:text-slate-400">
              {scheduler.finished_at
                ? `Last scan ${formatShortIst(scheduler.finished_at)} (+${scheduler.added} new, ~${scheduler.changed} updated)`
                : 'Ready to scan enabled sources'}
            </span>
          </div>
        )}
      </div>

      <div className="flex items-center gap-3 shrink-0">
        <span className="hidden md:inline text-[11px] text-slate-500 dark:text-slate-400 whitespace-nowrap">
          {hostMode === 'webview2' ? 'Edge WebView2 Desktop' : 'Local Browser Host'}
        </span>

        <button
          type="button"
          onClick={onOpenMonitor}
          className="px-2.5 py-1 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-700 font-medium whitespace-nowrap shrink-0"
        >
          Live Search Monitor
        </button>

        <button
          type="button"
          onClick={onOpenDiagnostics}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-700 font-medium whitespace-nowrap shrink-0"
        >
          <ShieldCheck className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
          <span>Diagnostics</span>
        </button>
      </div>
    </footer>
  );
};
