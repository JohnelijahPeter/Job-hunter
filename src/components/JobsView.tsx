import React, { useMemo, useRef, useState } from 'react';
import {
  BookmarkPlus,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  ExternalLink,
  Plus,
  Search,
  SlidersHorizontal,
  X,
  AlertTriangle,
  CheckCircle2,
} from 'lucide-react';
import { apiDownloadBlob, apiSend } from '../api';
import { JobDrawer } from './JobDrawer';
import type {
  RoleItem,
  SavedView,
  SchedulerStatus,
  SearchFilters,
  VacancyListItem,
} from '../types';

interface JobsViewProps {
  roles: RoleItem[];
  categories: string[];
  savedViews: SavedView[];
  filters: SearchFilters;
  onChangeFilters: (next: SearchFilters) => void;
  results: VacancyListItem[];
  totalPostings: number;
  confirmedOpenings: number;
  unknownOpenings: number;
  groups: {
    by_role: Array<{ name: string; postings: number; confirmed_openings: number; unknown_openings: number }>;
    by_company: Array<{ name: string; postings: number; confirmed_openings: number; unknown_openings: number }>;
    by_location: Array<{ name: string; postings: number; confirmed_openings: number; unknown_openings: number }>;
  };
  loading: boolean;
  scheduler: SchedulerStatus;
  pendingBatchNotice: boolean;
  newlyArrivedIds?: Record<string, number>;
  selectedVacancyId?: string | null;
  isDesktopSplit?: boolean;
  onApplyBatchUpdates: () => void;
  onOpenAddRole: (mode: 'add' | 'manage') => void;
  onSelectVacancy: (vid: string) => void;
  onCloseDrawer?: () => void;
  onOpenPrompt: (vid: string, mode: 'prompt' | 'keywords') => void;
  onOpenTailor?: (vid: string) => void;
  onShortlisted: () => void;
  onSearchAllEnabled: () => void;
  onSearchSelected: () => void;
  onSaveView: (name: string, isAllEnabled: boolean) => void;
  onApplyView: (view: SavedView) => void;
  onOpenLiveSearch?: () => void;
}

const ELIGIBILITY_OPTIONS = [
  { id: 'india_onsite', label: 'India onsite' },
  { id: 'india_hybrid', label: 'India hybrid' },
  { id: 'india_remote', label: 'India remote' },
  { id: 'worldwide_remote', label: 'Worldwide remote' },
  { id: 'restricted_remote', label: 'Restricted remote' },
  { id: 'unclear', label: 'Eligibility unclear' },
];

export const JobsView: React.FC<JobsViewProps> = ({
  roles,
  categories,
  savedViews,
  filters,
  onChangeFilters,
  results,
  totalPostings,
  confirmedOpenings,
  unknownOpenings,
  groups,
  loading,
  scheduler,
  pendingBatchNotice,
  newlyArrivedIds = {},
  selectedVacancyId = null,
  isDesktopSplit = false,
  onApplyBatchUpdates,
  onOpenAddRole,
  onSelectVacancy,
  onCloseDrawer,
  onOpenPrompt,
  onOpenTailor,
  onShortlisted,
  onSearchAllEnabled,
  onSearchSelected,
  onSaveView,
  onApplyView,
  onOpenLiveSearch,
}) => {
  const [rolesExpanded, setRolesExpanded] = useState(false);
  const [roleSearch, setRoleSearch] = useState('');
  const [showFilters, setShowFilters] = useState(false);
  const [groupTab, setGroupTab] = useState<'none' | 'by_role' | 'by_company' | 'by_location'>('none');
  const [saveViewName, setSaveViewName] = useState('');
  const [showSaveView, setShowSaveView] = useState(false);
  const [suggestedDismissed, setSuggestedDismissed] = useState(false);
  const [selectedForShortlist, setSelectedForShortlist] = useState<Record<string, boolean>>({});
  const [splitPct, setSplitPct] = useState<number>(58);
  const splitContainerRef = useRef<HTMLDivElement | null>(null);

  const startSplitResize = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    const container = splitContainerRef.current;
    if (!container) return;
    const onMove = (ev: PointerEvent) => {
      const rect = container.getBoundingClientRect();
      if (rect.width <= 0) return;
      const pct = ((ev.clientX - rect.left) / rect.width) * 100;
      setSplitPct(Math.max(38, Math.min(72, Math.round(pct))));
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  };

  const enabledRoles = useMemo(() => roles.filter((r) => r.state === 'enabled'), [roles]);
  const selectedRoleSet = useMemo(() => new Set(filters.role_ids), [filters.role_ids]);
  const allEnabledSelected =
    enabledRoles.length > 0 && enabledRoles.every((r) => selectedRoleSet.has(r.id)) && filters.role_ids.length === enabledRoles.length;

  const filteredRolesForPicker = useMemo(() => {
    const q = roleSearch.trim().toLowerCase();
    return roles.filter(
      (r) =>
        r.state !== 'archived' &&
        (!q || r.name.toLowerCase().includes(q) || r.aliases.some((a) => a.toLowerCase().includes(q))),
    );
  }, [roles, roleSearch]);

  const rolePostingCounts = useMemo(() => {
    const map: Record<string, number> = {};
    for (const item of results) {
      for (const mr of item.matched_roles) {
        map[mr.role_id] = (map[mr.role_id] || 0) + 1;
      }
    }
    return map;
  }, [results]);

  const suggestedCandidates = useMemo(
    () =>
      results
        .filter((r) => !r.shortlist_stage && (r.score.bucket === 'apply_now' || r.score.bucket === 'review' || (r.score.profile_needed && r.matched_roles.length > 0)))
        .slice(0, 5),
    [results],
  );

  const toggleRoleId = (id: string) => {
    const next = selectedRoleSet.has(id)
      ? filters.role_ids.filter((r) => r !== id)
      : [...filters.role_ids, id];
    onChangeFilters({ ...filters, role_ids: next });
  };

  const toggleEligibility = (id: string) => {
    const has = filters.eligibility.includes(id);
    const next = has ? filters.eligibility.filter((e) => e !== id) : [...filters.eligibility, id];
    onChangeFilters({ ...filters, eligibility: next });
  };

  const clearAllFilters = () => {
    onChangeFilters({
      q: '',
      role_ids: enabledRoles.map((r) => r.id),
      location: 'India',
      eligibility: [],
      india_eligible_only: true,
      browse_all_remote: false,
      strict_filters: false,
      work_mode: 'all',
      seniority: 'all',
      employment_type: 'all',
      date_preset: '',
      date_from: '',
      date_to: '',
      experience_min: '',
      experience_max: '',
      salary_min_inr: '',
      openings_min: '',
      openings_max: '',
      exact_openings_only: false,
      unknown_openings_only: false,
      active_only: true,
      unapplied_only: false,
      direct_apply_only: false,
      contact_available: false,
      application_status: 'all',
      source_id: '',
      match_min: '',
      required_keyword: '',
      preferred_keyword: '',
      sort_by: 'posted_at',
      sort_dir: 'desc',
    });
  };

  const activeFilterChips = useMemo(() => {
    const chips: Array<{ label: string; onClear: () => void }> = [];
    if (filters.q) chips.push({ label: `Query: ${filters.q}`, onClear: () => onChangeFilters({ ...filters, q: '' }) });
    if (filters.location && filters.location !== 'India')
      chips.push({ label: `Location: ${filters.location}`, onClear: () => onChangeFilters({ ...filters, location: 'India' }) });
    if (filters.browse_all_remote)
      chips.push({ label: 'All remote', onClear: () => onChangeFilters({ ...filters, browse_all_remote: false }) });
    for (const el of filters.eligibility) {
      chips.push({ label: el.replace('_', ' '), onClear: () => toggleEligibility(el) });
    }
    if (filters.date_preset)
      chips.push({ label: `Posted: ${filters.date_preset}`, onClear: () => onChangeFilters({ ...filters, date_preset: '' }) });
    if (filters.required_keyword)
      chips.push({ label: `Required: ${filters.required_keyword}`, onClear: () => onChangeFilters({ ...filters, required_keyword: '' }) });
    if (filters.preferred_keyword)
      chips.push({ label: `Preferred: ${filters.preferred_keyword}`, onClear: () => onChangeFilters({ ...filters, preferred_keyword: '' }) });
    if (filters.strict_filters)
      chips.push({ label: 'Strict mode', onClear: () => onChangeFilters({ ...filters, strict_filters: false }) });
    return chips;
  }, [filters]);

  const handleExport = async (format: 'csv' | 'xlsx') => {
    await apiDownloadBlob('POST', '/api/jobs/export', `jobhunter_jobs.${format}`, {
      format,
      filters,
    });
  };

  const handleSuggestedAction = async (action: 'save' | 'dismiss', onlySelected = false) => {
    const list = onlySelected
      ? suggestedCandidates.filter((c) => selectedForShortlist[c.id])
      : suggestedCandidates;
    if (list.length === 0) return;
    await apiSend('POST', '/api/shortlist/suggested', {
      action,
      items: list.map((c) => ({
        vacancy_id: c.id,
        bucket: c.score.bucket === 'profile_needed' ? 'review' : c.score.bucket,
        score: c.score.score ?? 0,
      })),
    });
    if (action === 'dismiss') setSuggestedDismissed(true);
    onShortlisted();
  };

  return (
    <div className="space-y-4">
      {/* Live Refresh / Stale / New Batch Notice */}
      {(scheduler.active || scheduler.stale || pendingBatchNotice) && (
        <div className="px-4 py-2.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-3 min-w-0">
            {scheduler.active && (
              <>
                <span className="inline-flex items-center gap-2 text-blue-600 dark:text-blue-400 font-medium">
                  <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse shrink-0" />
                  <span>
                    Scanning sources ({scheduler.completed_sources}/{scheduler.total_sources || '?'})
                    {scheduler.current_source ? ` · ${scheduler.current_source}` : ''}
                    {` · +${scheduler.added} new, ~${scheduler.changed} updated`}
                  </span>
                </span>
                {scheduler.recent_discoveries && scheduler.recent_discoveries.length > 0 && (
                  <span className="text-slate-500 dark:text-slate-400 truncate max-w-md font-mono text-[11px]">
                    Latest: {scheduler.recent_discoveries[0].title} ({scheduler.recent_discoveries[0].employer})
                  </span>
                )}
              </>
            )}
            {scheduler.stale && !scheduler.active && (
              <span className="inline-flex items-center gap-1.5 text-amber-600 dark:text-amber-400 font-medium">
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>Last refresh encountered source errors or offline state. Showing latest saved records.</span>
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {onOpenLiveSearch && (
              <button
                type="button"
                onClick={onOpenLiveSearch}
                className="px-2.5 py-1 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-200 font-medium whitespace-nowrap"
              >
                View live progress
              </button>
            )}
            <a
              href="?tab=live-search"
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-200 font-medium whitespace-nowrap"
            >
              <ExternalLink className="w-3 h-3" />
              <span>Separate tab</span>
            </a>
            {pendingBatchNotice && (
              <button
                type="button"
                onClick={onApplyBatchUpdates}
                className="px-3 py-1 rounded-md bg-blue-600 hover:bg-blue-700 text-white font-medium shrink-0"
              >
                Dashboard updated · Jump to top
              </button>
            )}
          </div>
        </div>
      )}

      {/* Search & Role Bar */}
      <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[260px]">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={filters.q}
              onChange={(e) => onChangeFilters({ ...filters, q: e.target.value })}
              placeholder='Search title:"cloud network" tools:terraform OR ansible skills:"vpn" -internship'
              aria-label="Search vacancies"
              className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <input
            type="text"
            value={filters.location}
            onChange={(e) => onChangeFilters({ ...filters, location: e.target.value })}
            placeholder="Location (India)"
            aria-label="Location filter"
            className="w-40 px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
          />

          <button
            type="button"
            onClick={() => onOpenAddRole('add')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium rounded-lg border border-blue-500/40 bg-blue-500/10 text-blue-700 dark:text-blue-300 hover:bg-blue-500/20 whitespace-nowrap shrink-0"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add role</span>
          </button>

          <button
            type="button"
            onClick={() => setShowFilters((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 whitespace-nowrap shrink-0"
          >
            <SlidersHorizontal className="w-3.5 h-3.5" />
            <span>Filters</span>
          </button>
        </div>

        {/* Selected Roles Summary & Multi-Select Chips */}
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setRolesExpanded((v) => !v)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <span>
                  {allEnabledSelected
                    ? `All enabled roles (${enabledRoles.length})`
                    : `${filters.role_ids.length} of ${enabledRoles.length} roles selected`}
                </span>
                {rolesExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
              </button>

              <button
                type="button"
                onClick={onSearchSelected}
                className="px-2.5 py-1.5 text-xs font-medium rounded-md text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Search selected
              </button>
              <button
                type="button"
                onClick={onSearchAllEnabled}
                className="px-2.5 py-1.5 text-xs font-medium rounded-md text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Search all enabled
              </button>
              <button
                type="button"
                onClick={() => setRolesExpanded(true)}
                className="px-2.5 py-1.5 text-xs font-medium rounded-md text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Custom search
              </button>
              <button
                type="button"
                onClick={() => onOpenAddRole('manage')}
                className="px-2.5 py-1.5 text-xs font-medium rounded-md text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Manage roles
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              {['India', 'Chennai', 'Remote India', 'Anywhere'].map((locPreset) => (
                <button
                  key={locPreset}
                  type="button"
                  onClick={() =>
                    onChangeFilters({
                      ...filters,
                      location: locPreset,
                      india_eligible_only: locPreset !== 'Anywhere',
                      browse_all_remote: false,
                    })
                  }
                  className={`px-2 py-1 rounded-md border ${
                    filters.location === locPreset
                      ? 'border-blue-500/50 bg-blue-500/10 text-blue-700 dark:text-blue-300 font-medium'
                      : 'border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                  }`}
                >
                  {locPreset}
                </button>
              ))}
            </div>
          </div>

          {/* Selected Role Chips Bar (always visible compact horizontal chips) */}
          <div className="flex flex-wrap gap-1.5">
            {roles
              .filter((r) => selectedRoleSet.has(r.id))
              .map((r) => {
                const cnt = rolePostingCounts[r.id] || 0;
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => toggleRoleId(r.id)}
                    title="Click to deselect role"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-800 dark:text-slate-200 hover:border-red-400/60"
                  >
                    <span>{r.name}</span>
                    <span className="font-mono text-slate-500 dark:text-slate-400 tabular-nums">({cnt})</span>
                    <X className="w-3 h-3 text-slate-400" />
                  </button>
                );
              })}
          </div>

          {/* Expandable Grouped Role Multi-Select */}
          {rolesExpanded && (
            <div className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/70 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <input
                  type="text"
                  value={roleSearch}
                  onChange={(e) => setRoleSearch(e.target.value)}
                  placeholder="Filter roles or aliases..."
                  className="px-2.5 py-1.5 text-xs rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 w-64"
                />
                <div className="flex items-center gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => onChangeFilters({ ...filters, role_ids: enabledRoles.map((r) => r.id) })}
                    className="text-blue-600 dark:text-blue-400 hover:underline"
                  >
                    Select all enabled
                  </button>
                  <button
                    type="button"
                    onClick={() => onChangeFilters({ ...filters, role_ids: [] })}
                    className="text-slate-500 hover:underline"
                  >
                    Clear selection
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                {categories.map((cat) => {
                  const catRoles = filteredRolesForPicker.filter((r) => r.category === cat);
                  if (catRoles.length === 0) return null;
                  return (
                    <div key={cat} className="space-y-1.5">
                      <div className="text-xs font-semibold text-slate-700 dark:text-slate-300">{cat}</div>
                      <div className="space-y-1">
                        {catRoles.map((r) => {
                          const checked = selectedRoleSet.has(r.id);
                          return (
                            <label key={r.id} className="flex items-center justify-between gap-2 text-xs cursor-pointer py-0.5">
                              <span className="flex items-center gap-2 min-w-0">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() => toggleRoleId(r.id)}
                                  className="rounded border-slate-400"
                                />
                                <span className={`truncate ${r.state === 'paused' ? 'text-slate-400 line-through' : 'text-slate-800 dark:text-slate-200'}`}>
                                  {r.name}
                                </span>
                              </span>
                              <span className="font-mono text-slate-500 text-[11px] tabular-nums">
                                {r.state === 'paused' ? 'paused' : rolePostingCounts[r.id] || 0}
                              </span>
                            </label>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Advanced Filter Panel */}
        {showFilters && (
          <div className="pt-3 border-t border-slate-200 dark:border-slate-800 space-y-3 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-slate-500 dark:text-slate-400 mr-1">India &amp; Remote Eligibility:</span>
              {ELIGIBILITY_OPTIONS.map((opt) => {
                const active = filters.eligibility.includes(opt.id);
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => toggleEligibility(opt.id)}
                    className={`px-2.5 py-1 rounded-md border ${
                      active
                        ? 'border-blue-500 bg-blue-600 text-white'
                        : 'border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300'
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
              <button
                type="button"
                onClick={() => onChangeFilters({ ...filters, browse_all_remote: !filters.browse_all_remote, eligibility: [] })}
                className={`px-2.5 py-1 rounded-md border ${
                  filters.browse_all_remote
                    ? 'border-blue-500 bg-blue-600 text-white'
                    : 'border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300'
                }`}
              >
                All remote (incl. uncertain)
              </button>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2.5">
              <select
                value={filters.date_preset}
                onChange={(e) => onChangeFilters({ ...filters, date_preset: e.target.value })}
                aria-label="Date posted preset"
                className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              >
                <option value="">Any date</option>
                <option value="24h">Last 24 hours</option>
                <option value="3d">Last 3 days</option>
                <option value="7d">Last 7 days</option>
                <option value="14d">Last 14 days</option>
                <option value="30d">Last 30 days</option>
              </select>

              <select
                value={filters.work_mode}
                onChange={(e) => onChangeFilters({ ...filters, work_mode: e.target.value })}
                aria-label="Work mode"
                className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              >
                <option value="all">Work mode: Any</option>
                <option value="remote">Remote</option>
                <option value="hybrid">Hybrid</option>
                <option value="onsite">Onsite</option>
              </select>

              <select
                value={filters.seniority}
                onChange={(e) => onChangeFilters({ ...filters, seniority: e.target.value })}
                aria-label="Seniority"
                className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              >
                <option value="all">Seniority: Any</option>
                <option value="junior">Junior</option>
                <option value="mid-level">Mid-Level</option>
                <option value="senior">Senior</option>
                <option value="lead">Lead</option>
                <option value="principal / architect">Principal / Architect</option>
              </select>

              <input
                type="number"
                min={0}
                value={filters.experience_max}
                onChange={(e) => onChangeFilters({ ...filters, experience_max: e.target.value })}
                placeholder="Max exp (yrs)"
                className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              />

              <input
                type="number"
                min={0}
                value={filters.openings_min}
                onChange={(e) => onChangeFilters({ ...filters, openings_min: e.target.value })}
                placeholder="Min openings"
                className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              />

              <input
                type="number"
                min={0}
                max={100}
                value={filters.match_min}
                onChange={(e) => onChangeFilters({ ...filters, match_min: e.target.value })}
                placeholder="Min score (0-100)"
                className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
              <input
                type="text"
                value={filters.required_keyword}
                onChange={(e) => onChangeFilters({ ...filters, required_keyword: e.target.value })}
                placeholder="Required keywords (comma-separated)"
                className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              />
              <input
                type="text"
                value={filters.preferred_keyword}
                onChange={(e) => onChangeFilters({ ...filters, preferred_keyword: e.target.value })}
                placeholder="Preferred keywords (comma-separated)"
                className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              />
              <input
                type="date"
                value={filters.date_from}
                onChange={(e) => onChangeFilters({ ...filters, date_from: e.target.value })}
                aria-label="Custom date from"
                className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              />
              <input
                type="date"
                value={filters.date_to}
                onChange={(e) => onChangeFilters({ ...filters, date_to: e.target.value })}
                aria-label="Custom date to"
                className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              />
            </div>

            <div className="flex flex-wrap items-center gap-4 pt-1">
              {[
                { key: 'strict_filters', label: 'Strict filter (exclude unknowns)' },
                { key: 'exact_openings_only', label: 'Exact openings only' },
                { key: 'unknown_openings_only', label: 'Unknown openings only' },
                { key: 'active_only', label: 'Active postings only' },
                { key: 'unapplied_only', label: 'Unapplied only' },
                { key: 'direct_apply_only', label: 'Direct apply available' },
                { key: 'contact_available', label: 'Has recruitment contact' },
              ].map((chk) => (
                <label key={chk.key} className="inline-flex items-center gap-1.5 cursor-pointer text-slate-700 dark:text-slate-300">
                  <input
                    type="checkbox"
                    checked={Boolean((filters as unknown as Record<string, unknown>)[chk.key])}
                    onChange={(e) => onChangeFilters({ ...filters, [chk.key]: e.target.checked })}
                  />
                  <span>{chk.label}</span>
                </label>
              ))}
            </div>
          </div>
        )}

        {/* Active Chips + Saved Views + Sort + Export */}
        <div className="pt-2 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            {activeFilterChips.map((chip) => (
              <button
                key={chip.label}
                type="button"
                onClick={chip.onClear}
                className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:border-red-400"
              >
                <span>{chip.label}</span>
                <X className="w-3 h-3" />
              </button>
            ))}
            {activeFilterChips.length > 0 && (
              <button type="button" onClick={clearAllFilters} className="px-2 py-1 text-blue-600 dark:text-blue-400 hover:underline">
                Clear all
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Saved views"
              onChange={(e) => {
                const found = savedViews.find((v) => v.id === e.target.value);
                if (found) onApplyView(found);
              }}
              className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
              defaultValue=""
            >
              <option value="" disabled>Saved views ({savedViews.length})</option>
              {savedViews.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} {v.is_all_enabled ? '(Dynamic All Enabled)' : ''}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => setShowSaveView((v) => !v)}
              className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              Save view
            </button>

            <select
              value={filters.sort_by}
              onChange={(e) => onChangeFilters({ ...filters, sort_by: e.target.value })}
              aria-label="Sort field"
              className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
            >
              <option value="posted_at">Sort: Posted date</option>
              <option value="first_seen">Sort: First seen</option>
              <option value="openings">Sort: Confirmed openings</option>
              <option value="match_score">Sort: Profile match</option>
              <option value="required_coverage">Sort: Required keyword coverage</option>
              <option value="salary">Sort: Salary</option>
              <option value="experience">Sort: Min experience</option>
              <option value="deadline">Sort: Deadline</option>
              <option value="company">Sort: Company</option>
            </select>

            <button
              type="button"
              onClick={() => onChangeFilters({ ...filters, sort_dir: filters.sort_dir === 'desc' ? 'asc' : 'desc' })}
              className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300"
            >
              {filters.sort_dir === 'desc' ? 'Desc ↓' : 'Asc ↑'}
            </button>

            <button
              type="button"
              onClick={() => handleExport('csv')}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <Download className="w-3.5 h-3.5" />
              <span>CSV</span>
            </button>
            <button
              type="button"
              onClick={() => handleExport('xlsx')}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <Download className="w-3.5 h-3.5" />
              <span>XLSX</span>
            </button>
          </div>
        </div>

        {showSaveView && (
          <div className="pt-2 flex items-center gap-2 text-xs">
            <input
              type="text"
              value={saveViewName}
              onChange={(e) => setSaveViewName(e.target.value)}
              placeholder="View name (e.g. Chennai Cloud Security)"
              className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 w-64"
            />
            <button
              type="button"
              onClick={() => {
                if (saveViewName.trim()) {
                  onSaveView(saveViewName.trim(), allEnabledSelected);
                  setSaveViewName('');
                  setShowSaveView(false);
                }
              }}
              className="px-3 py-1.5 rounded-md bg-blue-600 text-white font-medium"
            >
              Save
            </button>
          </div>
        )}
      </section>

      {/* Deduplicated Group Totals & Breakdowns */}
      <section className="px-4 py-2.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="font-mono tabular-nums text-slate-700 dark:text-slate-300">
          <strong className="text-slate-950 dark:text-white">{totalPostings}</strong> distinct active postings ·{' '}
          <strong className="text-slate-950 dark:text-white">{confirmedOpenings}</strong> confirmed openings ·{' '}
          <strong className="text-slate-950 dark:text-white">{unknownOpenings}</strong> postings with undisclosed count
        </div>
        <div className="flex items-center gap-2">
          {(['by_role', 'by_company', 'by_location'] as const).map((gt) => (
            <button
              key={gt}
              type="button"
              onClick={() => setGroupTab(groupTab === gt ? 'none' : gt)}
              className={`px-2.5 py-1 rounded border ${
                groupTab === gt
                  ? 'border-blue-500 bg-blue-500/10 text-blue-700 dark:text-blue-300'
                  : 'border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400'
              }`}
            >
              {gt === 'by_role' ? 'Group by role' : gt === 'by_company' ? 'Group by company' : 'Group by location'}
            </button>
          ))}
        </div>
      </section>

      {groupTab !== 'none' && (
        <section className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 text-xs">
          {groups[groupTab].map((g) => (
            <div key={g.name} className="flex items-center justify-between px-3 py-1.5 rounded border border-slate-100 dark:border-slate-800">
              <span className="truncate font-medium text-slate-800 dark:text-slate-200">{g.name}</span>
              <span className="font-mono tabular-nums text-slate-500 dark:text-slate-400 shrink-0 ml-2">
                {g.postings} jobs · {g.confirmed_openings} openings ({g.unknown_openings} unk)
              </span>
            </div>
          ))}
        </section>
      )}

      {/* Suggested Shortlist Strip */}
      {!suggestedDismissed && suggestedCandidates.length > 0 && (
        <section className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              Suggested Shortlist ({suggestedCandidates.length})
            </div>
            <div className="flex items-center gap-2 text-xs">
              <button
                type="button"
                onClick={() => handleSuggestedAction('save', true)}
                className="px-2.5 py-1 rounded border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Shortlist selected
              </button>
              <button
                type="button"
                onClick={() => handleSuggestedAction('save', false)}
                className="px-2.5 py-1 rounded bg-blue-600 hover:bg-blue-700 text-white font-medium"
              >
                Save suggested shortlist
              </button>
              <button
                type="button"
                onClick={() => handleSuggestedAction('dismiss', false)}
                className="px-2.5 py-1 rounded text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
              >
                Dismiss
              </button>
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
            {suggestedCandidates.map((c) => (
              <label key={c.id} className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-800 text-xs cursor-pointer">
                <span className="flex items-center gap-2 min-w-0">
                  <input
                    type="checkbox"
                    checked={!!selectedForShortlist[c.id]}
                    onChange={(e) => setSelectedForShortlist({ ...selectedForShortlist, [c.id]: e.target.checked })}
                  />
                  <span className="truncate font-medium text-slate-900 dark:text-slate-100">{c.title} · {c.employer}</span>
                </span>
                <span className="font-mono text-slate-500 shrink-0">
                  {c.score.profile_needed ? 'Profile needed' : `${c.score.score}/100`}
                </span>
              </label>
            ))}
          </div>
        </section>
      )}

      {/* High-Density Jobs Table + Desktop Resizable Side-by-Side Split Detail Pane */}
      {(() => {
        const showSplit = Boolean(isDesktopSplit && selectedVacancyId);
        const tableSection = (
          <section
            className={`rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] overflow-hidden ${
              showSplit ? 'h-full flex flex-col' : ''
            }`}
          >
            <div className={showSplit ? 'flex-1 overflow-auto' : 'overflow-x-auto'}>
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/70 text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                    <th className="py-2.5 px-3">Title &amp; Employer</th>
                    <th className="py-2.5 px-3">Place &amp; Mode</th>
                    <th className="py-2.5 px-3">Age (IST)</th>
                    <th className="py-2.5 px-3">Eligibility</th>
                    <th className="py-2.5 px-3 text-right">Openings</th>
                    <th className="py-2.5 px-3">Salary</th>
                    <th className="py-2.5 px-3 text-right">Match</th>
                    <th className="py-2.5 px-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200/80 dark:divide-slate-800/80 text-xs">
                  {loading && results.length === 0 ? (
                    Array.from({ length: 6 }).map((_, idx) => (
                      <tr key={idx} className="animate-pulse">
                        <td colSpan={8} className="py-3.5 px-3">
                          <div className="h-4 bg-slate-200 dark:bg-slate-800 rounded w-3/4" />
                        </td>
                      </tr>
                    ))
                  ) : results.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="py-12 px-4 text-center space-y-2">
                        <div className="text-sm font-medium text-slate-700 dark:text-slate-300">
                          {scheduler.active ? 'Searching enabled sources...' : 'No stored jobs match your current filters.'}
                        </div>
                        <p className="text-xs text-slate-500 dark:text-slate-400">
                          {scheduler.active
                            ? 'Results will appear automatically as sources finish.'
                            : 'Try clearing restrictive filters, enabling additional sources, or clicking Refresh now.'}
                        </p>
                      </td>
                    </tr>
                  ) : (
                    results.map((job) => {
                      const directUrl = job.apply_url && job.apply_url !== job.original_listing_url ? job.apply_url : null;
                      const targetUrl = directUrl || (job.original_listing_url !== 'Not published' ? job.original_listing_url : null);
                      const isFresh = Boolean(newlyArrivedIds[job.id]);
                      const isSelected = selectedVacancyId === job.id;
                      return (
                        <tr
                          key={job.id}
                          onClick={() => onSelectVacancy(job.id)}
                          className={`hover:bg-slate-50 dark:hover:bg-slate-800/50 cursor-pointer transition-colors ${
                            isSelected
                              ? 'bg-blue-50/80 dark:bg-blue-950/35'
                              : isFresh
                              ? 'bg-emerald-50/70 dark:bg-emerald-950/25'
                              : ''
                          }`}
                        >
                          <td className="py-2.5 px-3 max-w-[300px]">
                            <div className="flex items-center gap-1.5 min-w-0">
                              <span className="font-semibold text-slate-900 dark:text-slate-100 truncate">{job.title}</span>
                              {isFresh && (
                                <span className="shrink-0 text-[10px] font-semibold uppercase tracking-wide text-emerald-700 dark:text-emerald-300">
                                  New
                                </span>
                              )}
                            </div>
                        <div className="text-slate-500 dark:text-slate-400 truncate mt-0.5">
                          <span>{job.employer}</span>
                          {job.matched_roles.length > 0 && (
                            <>
                              <span aria-hidden="true"> · </span>
                              <span className="text-blue-600 dark:text-blue-400">
                                {job.matched_roles.map((r) => r.role_name).slice(0, 2).join(', ')}
                              </span>
                            </>
                          )}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 text-slate-700 dark:text-slate-300 whitespace-nowrap">
                        <div>{job.city || job.location_display}</div>
                        <div className="text-slate-500 dark:text-slate-400">{job.work_mode}</div>
                      </td>
                      <td className="py-2.5 px-3 font-mono tabular-nums text-slate-600 dark:text-slate-300 whitespace-nowrap">
                        <div>{job.age_ist}</div>
                        <div className="text-[11px] text-slate-400">{job.date_quality}</div>
                      </td>
                      <td className="py-2.5 px-3 max-w-[180px]">
                        <div className="text-slate-800 dark:text-slate-200 truncate">{job.india_eligibility.replace('_', ' ')}</div>
                        <div className="text-slate-500 dark:text-slate-400 truncate">{job.eligibility_wording}</div>
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono tabular-nums text-slate-800 dark:text-slate-200 whitespace-nowrap">
                        {job.openings_count !== null ? job.openings_count : job.openings_wording}
                      </td>
                      <td className="py-2.5 px-3 font-mono tabular-nums text-slate-700 dark:text-slate-300 whitespace-nowrap">
                        {job.salary_text}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono tabular-nums whitespace-nowrap">
                        {job.score.profile_needed ? (
                          <span className="text-amber-600 dark:text-amber-400">Profile needed</span>
                        ) : (
                          <span
                            className={
                              job.score.bucket === 'apply_now'
                                ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                                : job.score.bucket === 'review'
                                ? 'text-amber-600 dark:text-amber-400 font-medium'
                                : 'text-slate-500 dark:text-slate-400'
                            }
                          >
                            {job.score.score} · {job.score.bucket.replace('_', ' ')}
                          </span>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => onOpenPrompt(job.id, 'prompt')}
                            title="Copy ATS prompt"
                            className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
                          >
                            <Copy className="w-3 h-3" />
                            <span>Copy ATS prompt</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => onOpenPrompt(job.id, 'keywords')}
                            title="Edit keywords"
                            className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
                          >
                            Edit keywords
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              await apiSend('POST', '/api/shortlist', {
                                vacancy_id: job.id,
                                bucket: job.score.bucket === 'profile_needed' ? 'review' : job.score.bucket,
                                score: job.score.score ?? 0,
                              });
                              onShortlisted();
                            }}
                            title="Shortlist job"
                            className="p-1.5 rounded border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
                          >
                            {job.shortlist_stage ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" /> : <BookmarkPlus className="w-3.5 h-3.5" />}
                          </button>
                          {targetUrl && (
                            <a
                              href={targetUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              title={directUrl ? 'Apply directly' : 'View listing'}
                              className="p-1.5 rounded border border-slate-200 dark:border-slate-700 text-blue-600 dark:text-blue-400 hover:bg-slate-100 dark:hover:bg-slate-800"
                            >
                              <ExternalLink className="w-3.5 h-3.5" />
                            </a>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
        );

        if (!showSplit || !selectedVacancyId) {
          return tableSection;
        }

        return (
          <div ref={splitContainerRef} className="flex items-stretch gap-0 h-[calc(100vh-17rem)] min-h-[460px]">
            <div style={{ width: `${splitPct}%` }} className="min-w-[340px] h-full">
              {tableSection}
            </div>
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize job list and detail pane"
              tabIndex={0}
              onPointerDown={startSplitResize}
              onKeyDown={(e) => {
                if (e.key === 'ArrowLeft') setSplitPct((p) => Math.max(38, p - 3));
                else if (e.key === 'ArrowRight') setSplitPct((p) => Math.min(72, p + 3));
              }}
              className="w-3 shrink-0 cursor-col-resize flex items-center justify-center group focus-visible:outline-none"
            >
              <div className="w-0.5 h-12 rounded-full bg-slate-300 dark:bg-slate-700 group-hover:bg-blue-500 transition-colors" />
            </div>
            <div style={{ width: `${100 - splitPct}%` }} className="min-w-[360px] h-full">
              <JobDrawer
                inline
                vacancyId={selectedVacancyId}
                onClose={onCloseDrawer || (() => {})}
                onOpenPrompt={onOpenPrompt}
                onOpenTailor={onOpenTailor || (() => {})}
                onShortlisted={onShortlisted}
              />
            </div>
          </div>
        );
      })()}
    </div>
  );
};
