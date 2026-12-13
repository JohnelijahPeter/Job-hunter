import React from 'react';
import {
  Activity,
  BarChart3,
  Bookmark,
  Briefcase,
  CheckSquare,
  FileText,
  Globe,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  X,
} from 'lucide-react';
import type { NavTab, SchedulerStatus } from '../types';

interface SidebarNavProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  scheduler: SchedulerStatus;
  totalPostings: number;
}

const NAV_ITEMS: Array<{
  id: NavTab;
  label: string;
  Icon: React.FC<{ className?: string }>;
}> = [
  { id: 'jobs', label: 'Jobs', Icon: Briefcase },
  { id: 'live-search', label: 'Live Search Monitor', Icon: Activity },
  { id: 'insights', label: 'Insights', Icon: BarChart3 },
  { id: 'shortlist', label: 'Shortlist', Icon: Bookmark },
  { id: 'applications', label: 'Applications', Icon: CheckSquare },
  { id: 'resume', label: 'Résumé & Profile', Icon: FileText },
  { id: 'sources', label: 'Job Sources', Icon: Globe },
  { id: 'settings', label: 'Settings & Health', Icon: Settings },
];

export const SidebarNav: React.FC<SidebarNavProps> = ({
  activeTab,
  onSelectTab,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
  scheduler,
  totalPostings,
}) => {
  const renderNavContent = (isCompact: boolean) => (
    <div className="flex flex-col h-full bg-[#F8FAFC] dark:bg-[#0F172A] border-r border-slate-200 dark:border-slate-800/90 select-none">
      {/* Brand header — single-line wordmark */}
      <div className="h-14 px-4 border-b border-slate-200 dark:border-slate-800/90 flex items-center justify-between gap-2 shrink-0">
        <button
          type="button"
          onClick={() => {
            onSelectTab('jobs');
            onCloseMobile();
          }}
          className="text-base font-bold tracking-tight text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded"
        >
          {isCompact ? 'JH' : 'Job Hunter'}
        </button>
        {mobileOpen && (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close navigation"
            className="lg:hidden p-1.5 rounded-md text-slate-500 hover:bg-slate-200/70 dark:hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      {/* Navigation links */}
      <nav aria-label="Workspace navigation" className="flex-1 overflow-y-auto px-2.5 py-3 space-y-1">
        {NAV_ITEMS.map(({ id, label, Icon }) => {
          const active = activeTab === id;
          const isLiveItem = id === 'live-search';
          return (
            <button
              key={id}
              type="button"
              onClick={() => {
                onSelectTab(id);
                onCloseMobile();
              }}
              title={label}
              className={`w-full flex items-center justify-between gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${
                active
                  ? 'bg-white dark:bg-slate-800 text-slate-950 dark:text-white border border-slate-200/90 dark:border-slate-700/80 shadow-2xs'
                  : 'border border-transparent text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-slate-200/50 dark:hover:bg-slate-800/50'
              }`}
            >
              <span className="flex items-center gap-2.5 min-w-0">
                <Icon
                  className={`w-4 h-4 shrink-0 ${
                    isLiveItem && scheduler.active
                      ? 'text-emerald-600 dark:text-emerald-400'
                      : active
                      ? 'text-blue-600 dark:text-blue-400'
                      : 'text-slate-500 dark:text-slate-400'
                  }`}
                />
                {!isCompact && <span className="truncate">{label}</span>}
              </span>

              {!isCompact && id === 'jobs' && (
                <span className="font-mono tabular-nums text-[11px] text-slate-500 dark:text-slate-400">
                  {totalPostings}
                </span>
              )}

              {!isCompact && isLiveItem && (
                <span
                  className={`font-mono tabular-nums text-[11px] ${
                    scheduler.active
                      ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                      : scheduler.paused
                      ? 'text-amber-600 dark:text-amber-400'
                      : 'text-slate-500 dark:text-slate-400'
                  }`}
                >
                  {scheduler.active
                    ? `${scheduler.completed_sources}/${scheduler.total_sources || '?'}`
                    : scheduler.paused
                    ? 'Paused'
                    : 'Idle'}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Rail collapse toggle on desktop */}
      <div className="hidden lg:flex items-center justify-between px-3 py-2.5 border-t border-slate-200 dark:border-slate-800/90 shrink-0">
        {!isCompact && (
          <span className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
            Windows Desktop
          </span>
        )}
        <button
          type="button"
          onClick={onToggleCollapse}
          aria-label={isCompact ? 'Expand navigation rail' : 'Collapse navigation rail'}
          className="p-1.5 rounded-md text-slate-500 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-slate-200/60 dark:hover:bg-slate-800 ml-auto"
        >
          {isCompact ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
        </button>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop persistent left rail */}
      <aside className={`hidden lg:block shrink-0 transition-[width] duration-150 ${collapsed ? 'w-16' : 'w-60'}`}>
        {renderNavContent(collapsed)}
      </aside>

      {/* Mobile / narrow overlay drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="w-64 h-full shadow-2xl">{renderNavContent(false)}</div>
          <div className="flex-1 bg-slate-950/50" onClick={onCloseMobile} />
        </div>
      )}
    </>
  );
};
