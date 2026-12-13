import React from 'react';
import { ExternalLink, Menu, Monitor, Moon, RefreshCw, Square, Sun } from 'lucide-react';
import type { NavTab, SchedulerStatus, ThemeMode } from '../types';

interface TopBarProps {
  activeTab: NavTab;
  onOpenMobileNav: () => void;
  theme: ThemeMode;
  onChangeTheme: (theme: ThemeMode) => void;
  scheduler: SchedulerStatus;
  onRefreshNow: () => void;
  onCancelRefresh: () => void;
}

const TAB_LABELS: Record<NavTab, string> = {
  jobs: 'Jobs Workspace',
  'live-search': 'Live Search Monitor',
  insights: 'Market Insights',
  shortlist: 'Shortlist',
  applications: 'Applications',
  resume: 'Résumé & Profile',
  sources: 'Job Sources',
  settings: 'Settings & Health',
};

const THEME_OPTIONS: Array<{ id: ThemeMode; label: string; Icon: React.FC<{ className?: string }> }> = [
  { id: 'dark', label: 'Dark', Icon: Moon },
  { id: 'light', label: 'Light', Icon: Sun },
  { id: 'system', label: 'System', Icon: Monitor },
];

export const TopBar: React.FC<TopBarProps> = ({
  activeTab,
  onOpenMobileNav,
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
    <header className="h-14 shrink-0 border-b border-slate-200 dark:border-slate-800 bg-white/95 dark:bg-[#111827]/95 backdrop-blur-sm px-4 lg:px-6 flex items-center justify-between gap-4">
      {/* Left Zone: Mobile menu button + Contextual Breadcrumb */}
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileNav}
          aria-label="Open navigation menu"
          className="lg:hidden p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 shrink-0"
        >
          <Menu className="w-4 h-4" />
        </button>

        <div className="flex items-center gap-2 min-w-0 text-sm">
          <span className="lg:hidden font-bold text-slate-900 dark:text-slate-100 whitespace-nowrap">
            Job Hunter
          </span>
          <span className="lg:hidden text-slate-400" aria-hidden="true">/</span>
          <h1 className="font-semibold text-slate-900 dark:text-slate-100 truncate">
            {TAB_LABELS[activeTab]}
          </h1>
        </div>
      </div>

      {/* Right Zone: Appearance segmented switch + Separate tab popout + Refresh CTA */}
      <div className="flex items-center gap-2.5 shrink-0">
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
                    ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-2xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>

        <a
          href="?tab=live-search"
          target="_blank"
          rel="noopener noreferrer"
          className="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 whitespace-nowrap shrink-0 transition-colors"
        >
          <ExternalLink className="w-3.5 h-3.5" />
          <span>Popout monitor</span>
        </a>

        {scheduler.active ? (
          <button
            type="button"
            onClick={onCancelRefresh}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300 hover:bg-amber-500/20 whitespace-nowrap shrink-0 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500"
          >
            <Square className="w-3.5 h-3.5" />
            <span className="font-mono tabular-nums">
              Cancel ({scheduler.completed_sources}/{scheduler.total_sources || '?'})
            </span>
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
