import React from 'react';
import { Moon, RefreshCw, Square, Sun, Monitor } from 'lucide-react';
import type { NavTab, SchedulerStatus, ThemeMode } from '../types';

interface TopBarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  theme: ThemeMode;
  onChangeTheme: (theme: ThemeMode) => void;
  scheduler: SchedulerStatus;
  onRefreshNow: () => void;
  onCancelRefresh: () => void;
}

const NAV_ITEMS: Array<{ id: NavTab; label: string }> = [
  { id: 'jobs', label: 'Jobs' },
  { id: 'live-search', label: 'Live Search' },
  { id: 'insights', label: 'Insights' },
  { id: 'shortlist', label: 'Shortlist' },
  { id: 'applications', label: 'Applications' },
  { id: 'resume', label: 'Résumé' },
  { id: 'sources', label: 'Sources' },
  { id: 'settings', label: 'Settings' },
];

const THEME_OPTIONS: Array<{ id: ThemeMode; label: string; Icon: React.FC<{ className?: string }> }> = [
  { id: 'dark', label: 'Dark', Icon: Moon },
  { id: 'light', label: 'Light', Icon: Sun },
  { id: 'system', label: 'System', Icon: Monitor },
];

export const TopBar: React.FC<TopBarProps> = ({
  activeTab,
  onSelectTab,
  theme,
  onChangeTheme,
  scheduler,
  onRefreshNow,
  onCancelRefresh,
}) => {
  const handleThemeKeyDown = (e: React.KeyboardEvent, idx: number) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
      e.preventDefault();
      onChangeTheme(THEME_OPTIONS[(idx + 1) % THEME_OPTIONS.length].id);
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
      e.preventDefault();
      onChangeTheme(THEME_OPTIONS[(idx - 1 + THEME_OPTIONS.length) % THEME_OPTIONS.length].id);
    }
  };

  return (
    <header className="sticky top-0 z-30 h-14 border-b border-slate-200 dark:border-slate-800 bg-white/95 dark:bg-[#111827]/95 backdrop-blur-sm px-4 lg:px-6 flex items-center justify-between gap-8">
      {/* Zone 1: Brand Wordmark */}
      <button
        type="button"
        onClick={() => onSelectTab('jobs')}
        className="text-lg font-bold tracking-tight text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded"
      >
        Job Hunter
      </button>

      {/* Zone 2: Clean single-line navigation links */}
      <nav aria-label="Primary navigation" className="flex items-center gap-5 overflow-x-auto no-scrollbar">
        {NAV_ITEMS.map((item) => {
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelectTab(item.id)}
              className={`relative py-4 text-sm font-medium whitespace-nowrap shrink-0 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded ${
                active
                  ? 'text-slate-950 dark:text-white'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100'
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                {item.id === 'live-search' && scheduler.active && (
                  <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" aria-hidden="true" />
                )}
                <span>{item.label}</span>
              </span>
              {active && (
                <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-blue-600 dark:bg-blue-500" />
              )}
            </button>
          );
        })}
      </nav>

      {/* Zone 3: Appearance selector + Refresh CTA */}
      <div className="flex items-center gap-3 shrink-0">
        <div
          role="radiogroup"
          aria-label="Appearance"
          className="hidden sm:inline-flex items-center p-0.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-100 dark:bg-slate-900"
        >
          {THEME_OPTIONS.map((opt, idx) => {
            const active = theme === opt.id;
            const Icon = opt.Icon;
            return (
              <button
                key={opt.id}
                type="button"
                role="radio"
                aria-checked={active}
                aria-label={`Appearance ${opt.label}`}
                onClick={() => onChangeTheme(opt.id)}
                onKeyDown={(e) => handleThemeKeyDown(e, idx)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium rounded-md whitespace-nowrap shrink-0 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${
                  active
                    ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>

        {scheduler.active ? (
          <button
            type="button"
            onClick={onCancelRefresh}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300 hover:bg-amber-500/20 whitespace-nowrap shrink-0 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500"
          >
            <Square className="w-3.5 h-3.5" />
            <span>Cancel ({scheduler.completed_sources}/{scheduler.total_sources || '?'})</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={onRefreshNow}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-medium rounded-lg bg-blue-600 hover:bg-blue-700 text-white whitespace-nowrap shrink-0 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh now</span>
          </button>
        )}
      </div>
    </header>
  );
};
