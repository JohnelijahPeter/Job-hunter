import { useCallback, useEffect, useRef, useState } from 'react';
import { apiGet, apiSend, setCsrfToken } from './api';
import { AddRoleModal } from './components/AddRoleModal';
import { ApplicationsView } from './components/ApplicationsView';
import { DiagnosticsPanel } from './components/DiagnosticsPanel';
import { InsightsView } from './components/InsightsView';
import { JobDrawer } from './components/JobDrawer';
import { JobsView } from './components/JobsView';
import { LiveSearchView } from './components/LiveSearchView';
import { LiveStatusBar } from './components/LiveStatusBar';
import { PromptModal } from './components/PromptModal';
import { ResumeProfileView } from './components/ResumeProfileView';
import { SettingsView } from './components/SettingsView';
import { ShortlistView } from './components/ShortlistView';
import { SidebarNav } from './components/SidebarNav';
import { SourcesView } from './components/SourcesView';
import { TopBar } from './components/TopBar';
import type {
  CandidateProfile,
  NavTab,
  RoleItem,
  SavedView,
  SchedulerStatus,
  SearchFilters,
  ThemeMode,
  VacancyListItem,
} from './types';

const DEFAULT_FILTERS: SearchFilters = {
  q: '',
  role_ids: [],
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
};

function applyDocumentTheme(mode: ThemeMode): void {
  try {
    localStorage.setItem('jobhunter_theme', mode);
  } catch {
    // Ignore storage errors
  }
  const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  const isDark = mode === 'dark' || (mode === 'system' && prefersDark);
  const root = document.documentElement;
  if (isDark) {
    root.classList.add('dark');
  } else {
    root.classList.remove('dark');
  }
  root.dataset.themePreference = mode;
}

const VALID_TABS: NavTab[] = [
  'jobs',
  'live-search',
  'insights',
  'shortlist',
  'applications',
  'resume',
  'sources',
  'settings',
];

function getInitialTabFromUrl(): NavTab {
  try {
    const raw = new URLSearchParams(window.location.search).get('tab');
    if (raw && VALID_TABS.includes(raw as NavTab)) {
      return raw as NavTab;
    }
  } catch {
    // Ignore URL parsing errors
  }
  return 'jobs';
}

export default function App() {
  const [bootstrapped, setBootstrapped] = useState(false);
  const [activeTab, setActiveTab] = useState<NavTab>(() => getInitialTabFromUrl());
  const [theme, setTheme] = useState<ThemeMode>(() => {
    try {
      const saved = localStorage.getItem('jobhunter_theme');
      if (saved === 'light' || saved === 'dark' || saved === 'system') return saved;
    } catch {
      // Ignore
    }
    return 'dark';
  });

  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [hostMode, setHostMode] = useState<string>('browser');
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);
  const [isDesktopSplit, setIsDesktopSplit] = useState<boolean>(() =>
    typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(min-width: 1024px)').matches : true,
  );

  const [roles, setRoles] = useState<RoleItem[]>([]);
  const [categories, setCategories] = useState<string[]>([
    'Network and Security',
    'Cloud',
    'Network Automation',
    'AI',
  ]);
  const [savedViews, setSavedViews] = useState<SavedView[]>([]);
  const [filters, setFilters] = useState<SearchFilters>(DEFAULT_FILTERS);
  const [results, setResults] = useState<VacancyListItem[]>([]);
  const [totalPostings, setTotalPostings] = useState(0);
  const [confirmedOpenings, setConfirmedOpenings] = useState(0);
  const [unknownOpenings, setUnknownOpenings] = useState(0);
  const [groups, setGroups] = useState<{
    by_role: Array<{ name: string; postings: number; confirmed_openings: number; unknown_openings: number }>;
    by_company: Array<{ name: string; postings: number; confirmed_openings: number; unknown_openings: number }>;
    by_location: Array<{ name: string; postings: number; confirmed_openings: number; unknown_openings: number }>;
  }>({ by_role: [], by_company: [], by_location: [] });

  const [loadingJobs, setLoadingJobs] = useState(true);
  const [scheduler, setScheduler] = useState<SchedulerStatus>({
    active: false,
    run_id: null,
    current_source: null,
    completed_sources: 0,
    total_sources: 0,
    added: 0,
    changed: 0,
    errors: 0,
    stale: false,
    paused: false,
    batch_version: 1,
  });
  const [pendingBatchNotice, setPendingBatchNotice] = useState(false);
  const [newlyArrivedIds, setNewlyArrivedIds] = useState<Record<string, number>>({});
  const lastBatchRef = useRef<number>(1);
  const lastRunIdRef = useRef<string | null>(null);
  const schedulerActiveRef = useRef<boolean>(false);
  const filtersRef = useRef<SearchFilters>(DEFAULT_FILTERS);
  const fetchReqIdRef = useRef<number>(0);
  const autoStartedRef = useRef<boolean>(false);
  const mainScrollRef = useRef<HTMLElement | null>(null);

  const [roleModalMode, setRoleModalMode] = useState<'add' | 'manage' | null>(null);
  const [selectedVacancyId, setSelectedVacancyId] = useState<string | null>(null);
  const [promptModalState, setPromptModalState] = useState<{ vid: string; mode: 'prompt' | 'keywords' } | null>(null);
  const [tailorVacancyId, setTailorVacancyId] = useState<string | null>(null);

  useEffect(() => {
    filtersRef.current = filters;
  }, [filters]);

  useEffect(() => {
    schedulerActiveRef.current = scheduler.active;
  }, [scheduler.active]);

  useEffect(() => {
    if (!window.matchMedia) return;
    const mq = window.matchMedia('(min-width: 1024px)');
    const onChange = () => setIsDesktopSplit(mq.matches);
    onChange();
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  // Sync System theme live when Windows appearance changes
  useEffect(() => {
    applyDocumentTheme(theme);
    if (theme !== 'system' || !window.matchMedia) return;
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const handler = () => applyDocumentTheme('system');
    mq.addEventListener('change', handler);
    return () => mq.removeEventListener('change', handler);
  }, [theme]);

  const handleThemeChange = async (next: ThemeMode) => {
    setTheme(next);
    applyDocumentTheme(next);
    try {
      await apiSend('PUT', '/api/settings', { theme: next });
    } catch {
      // Keep local theme applied
    }
  };

  // Initial bootstrap: load roles, theme, saved views, host mode, CSRF token, and scheduler status
  useEffect(() => {
    apiGet<any>('/api/bootstrap').then((boot) => {
      setCsrfToken(boot.csrf_token || '');
      if (boot.host_mode) setHostMode(boot.host_mode);
      const serverTheme = boot.settings?.theme;
      if (serverTheme === 'dark' || serverTheme === 'light' || serverTheme === 'system') {
        setTheme(serverTheme);
        applyDocumentTheme(serverTheme);
      }
      const loadedRoles: RoleItem[] = boot.roles || [];
      setRoles(loadedRoles);
      if (boot.role_categories) setCategories(boot.role_categories);
      setSavedViews(boot.saved_views || []);
      if (boot.scheduler) {
        setScheduler(boot.scheduler);
        lastBatchRef.current = boot.scheduler.batch_version || 1;
        lastRunIdRef.current = boot.scheduler.run_id || null;
        schedulerActiveRef.current = Boolean(boot.scheduler.active);
      }
      const enabledIds = loadedRoles.filter((r) => r.state === 'enabled').map((r) => r.id);
      setFilters((prev) => ({ ...prev, role_ids: enabledIds }));
      setBootstrapped(true);

      // Automatically trigger a fresh search when the main application opens (unless paused or already searching)
      const initialTab = getInitialTabFromUrl();
      if (
        !autoStartedRef.current &&
        initialTab !== 'live-search' &&
        boot.scheduler &&
        !boot.scheduler.active &&
        !boot.scheduler.paused
      ) {
        autoStartedRef.current = true;
        void apiSend<{ scheduler?: SchedulerStatus }>('POST', '/api/refresh', {
          role_ids: enabledIds,
        })
          .then((res) => {
            if (res.scheduler) {
              lastRunIdRef.current = res.scheduler.run_id || lastRunIdRef.current;
              schedulerActiveRef.current = Boolean(res.scheduler.active);
              setScheduler(res.scheduler);
            }
          })
          .catch(() => {
            // Ignore background auto-start errors
          });
      }
    });
  }, []);

  const fetchJobs = useCallback(async (f: SearchFilters, silent = false) => {
    const reqId = ++fetchReqIdRef.current;
    if (!silent) setLoadingJobs(true);
    try {
      const qs = new URLSearchParams();
      if (f.q) qs.set('q', f.q);
      for (const rid of f.role_ids) qs.append('role_ids', rid);
      if (f.location) qs.set('location', f.location);
      for (const el of f.eligibility) qs.append('eligibility', el);
      qs.set('india_eligible_only', String(f.india_eligible_only));
      qs.set('browse_all_remote', String(f.browse_all_remote));
      qs.set('strict_filters', String(f.strict_filters));
      if (f.work_mode !== 'all') qs.set('work_mode', f.work_mode);
      if (f.seniority !== 'all') qs.set('seniority', f.seniority);
      if (f.employment_type !== 'all') qs.set('employment_type', f.employment_type);
      if (f.date_preset) qs.set('date_preset', f.date_preset);
      if (f.date_from) qs.set('date_from', f.date_from);
      if (f.date_to) qs.set('date_to', f.date_to);
      if (f.experience_min) qs.set('experience_min', f.experience_min);
      if (f.experience_max) qs.set('experience_max', f.experience_max);
      if (f.salary_min_inr) qs.set('salary_min_inr', f.salary_min_inr);
      if (f.openings_min) qs.set('openings_min', f.openings_min);
      if (f.openings_max) qs.set('openings_max', f.openings_max);
      if (f.exact_openings_only) qs.set('exact_openings_only', 'true');
      if (f.unknown_openings_only) qs.set('unknown_openings_only', 'true');
      qs.set('active_only', String(f.active_only));
      if (f.unapplied_only) qs.set('unapplied_only', 'true');
      if (f.direct_apply_only) qs.set('direct_apply_only', 'true');
      if (f.contact_available) qs.set('contact_available', 'true');
      if (f.application_status !== 'all') qs.set('application_status', f.application_status);
      if (f.source_id) qs.set('source_id', f.source_id);
      if (f.match_min) qs.set('match_min', f.match_min);
      if (f.required_keyword) qs.set('required_keyword', f.required_keyword);
      if (f.preferred_keyword) qs.set('preferred_keyword', f.preferred_keyword);
      qs.set('sort_by', f.sort_by);
      qs.set('sort_dir', f.sort_dir);

      const res = await apiGet<any>(`/api/jobs?${qs.toString()}`);
      if (reqId !== fetchReqIdRef.current) return;
      setResults(res.items || []);
      setTotalPostings(res.total_postings || 0);
      setConfirmedOpenings(res.confirmed_openings || 0);
      setUnknownOpenings(res.unknown_openings_postings || 0);
      setGroups(res.groups || { by_role: [], by_company: [], by_location: [] });
      if (res.scheduler) setScheduler(res.scheduler);
      if (!silent) setPendingBatchNotice(false);
    } finally {
      if (!silent && reqId === fetchReqIdRef.current) setLoadingJobs(false);
    }
  }, []);

  useEffect(() => {
    if (!bootstrapped) return;
    const timer = setTimeout(() => {
      void fetchJobs(filters);
    }, 60);
    return () => clearTimeout(timer);
  }, [bootstrapped, filters, fetchJobs]);

  // Expire temporary "New" highlights cleanly after 15 seconds
  useEffect(() => {
    const id = setInterval(() => {
      const cutoff = Date.now() - 15000;
      setNewlyArrivedIds((prev) => {
        const keys = Object.keys(prev);
        if (keys.length === 0) return prev;
        let changed = false;
        const next: Record<string, number> = {};
        for (const k of keys) {
          if (prev[k] > cutoff) next[k] = prev[k];
          else changed = true;
        }
        return changed ? next : prev;
      });
    }, 3000);
    return () => clearInterval(id);
  }, []);

  // Real-time SSE stream + resilient polling fallback so live progress & results never freeze
  useEffect(() => {
    if (!bootstrapped) return;
    let syncTimer: ReturnType<typeof setTimeout> | null = null;
    let lastLiveMsgAt = Date.now();

    const scheduleImmediateSync = () => {
      if (syncTimer) return;
      syncTimer = setTimeout(() => {
        syncTimer = null;
        void fetchJobs(filtersRef.current, true);
        if ((mainScrollRef.current?.scrollTop ?? 0) > 240 || window.scrollY > 240) {
          setPendingBatchNotice(true);
        }
      }, 100);
    };

    const applySchedulerUpdate = (st: SchedulerStatus, newIds?: string[]) => {
      const prevRunId = lastRunIdRef.current;
      const runChanged = Boolean(st.run_id && st.run_id !== prevRunId);
      const versionReset = st.batch_version < lastBatchRef.current;
      const justFinished = schedulerActiveRef.current && !st.active;
      if (st.run_id) lastRunIdRef.current = st.run_id;

      setScheduler(st);

      if (versionReset || runChanged || st.batch_version > lastBatchRef.current || justFinished) {
        lastBatchRef.current = st.batch_version;
        if (Array.isArray(newIds) && newIds.length > 0) {
          const now = Date.now();
          setNewlyArrivedIds((prev) => {
            const next = { ...prev };
            for (const id of newIds) next[id] = now;
            return next;
          });
        }
        scheduleImmediateSync();
      }
    };

    const handleLivePayload = (rawData: string) => {
      try {
        lastLiveMsgAt = Date.now();
        const payload = JSON.parse(rawData);
        const st: SchedulerStatus | undefined = payload.scheduler;
        if (st) {
          const ids: string[] = Array.isArray(payload.new_vacancy_ids) ? payload.new_vacancy_ids : [];
          applySchedulerUpdate(st, ids);
        }
      } catch {
        // Ignore malformed SSE payload
      }
    };

    let es: EventSource | null = null;
    if (typeof EventSource !== 'undefined') {
      es = new EventSource('/api/stream');
      es.addEventListener('status', (ev) => handleLivePayload((ev as MessageEvent).data));
      es.addEventListener('batch', (ev) => handleLivePayload((ev as MessageEvent).data));
      es.addEventListener('completed', (ev) => handleLivePayload((ev as MessageEvent).data));
    }

    // Always poll /api/refresh/status if SSE is closed OR no SSE message arrived recently while active
    const fallbackId = setInterval(async () => {
      const sseOpen = Boolean(es && es.readyState === EventSource.OPEN);
      const sseSilentMs = Date.now() - lastLiveMsgAt;
      if (sseOpen && !schedulerActiveRef.current && sseSilentMs < 15000) return;
      if (sseOpen && schedulerActiveRef.current && sseSilentMs < 2500) return;
      try {
        const st = await apiGet<SchedulerStatus>('/api/refresh/status');
        lastLiveMsgAt = Date.now();
        applySchedulerUpdate(st);
      } catch {
        // Offline / server busy
      }
    }, 2500);

    return () => {
      if (syncTimer) clearTimeout(syncTimer);
      if (es) es.close();
      clearInterval(fallbackId);
    };
  }, [bootstrapped, fetchJobs]);

  const handleRefreshNow = async () => {
    const res = await apiSend<{ scheduler: SchedulerStatus }>('POST', '/api/refresh', {
      role_ids: filters.role_ids,
    });
    if (res.scheduler) setScheduler(res.scheduler);
  };

  const handleCancelRefresh = async () => {
    const res = await apiSend<{ scheduler: SchedulerStatus }>('POST', '/api/refresh/cancel', {});
    if (res.scheduler) setScheduler(res.scheduler);
  };

  const handleRolesUpdated = (nextRoles: RoleItem[], addedRoleId?: string) => {
    setRoles(nextRoles);
    const enabledIds = nextRoles.filter((r) => r.state === 'enabled').map((r) => r.id);
    if (addedRoleId) {
      const merged = Array.from(new Set([...filters.role_ids, addedRoleId])).filter((id) =>
        enabledIds.includes(id),
      );
      setFilters((prev) => ({ ...prev, role_ids: merged }));
    } else {
      setFilters((prev) => ({
        ...prev,
        role_ids: prev.role_ids.filter((id) => enabledIds.includes(id)),
      }));
    }
  };

  const handleSaveView = async (name: string, isAllEnabled: boolean) => {
    const res = await apiSend<{ views: SavedView[] }>('POST', '/api/views', {
      name,
      is_all_enabled: isAllEnabled,
      role_ids: isAllEnabled ? [] : filters.role_ids,
      filters,
      sort_by: filters.sort_by,
      sort_dir: filters.sort_dir,
    });
    setSavedViews(res.views);
  };

  const handleApplyView = (view: SavedView) => {
    const parsedFilters = JSON.parse(view.filters_json || '{}');
    const enabledIds = roles.filter((r) => r.state === 'enabled').map((r) => r.id);
    const viewRoleIds: string[] = view.is_all_enabled
      ? enabledIds
      : JSON.parse(view.role_ids_json || '[]');
    setFilters({
      ...DEFAULT_FILTERS,
      ...parsedFilters,
      role_ids: viewRoleIds,
      sort_by: view.sort_by || 'posted_at',
      sort_dir: (view.sort_dir as 'asc' | 'desc') || 'desc',
    });
  };

  const useInlineSplitDrawer = activeTab === 'jobs' && isDesktopSplit;

  return (
    <div className="h-screen overflow-hidden bg-[#F3F5F8] dark:bg-[#0B1120] text-slate-900 dark:text-slate-100 flex">
      {/* Persistent Left Windows Navigation Rail */}
      <SidebarNav
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
        scheduler={scheduler}
        totalPostings={totalPostings}
      />

      {/* Right Workspace Column: Command Header + Scrollable Canvas + Persistent Live Status Bar */}
      <div className="flex-1 min-w-0 flex flex-col overflow-hidden">
        <TopBar
          activeTab={activeTab}
          onOpenMobileNav={() => setMobileNavOpen(true)}
          theme={theme}
          onChangeTheme={handleThemeChange}
          scheduler={scheduler}
          onRefreshNow={handleRefreshNow}
          onCancelRefresh={handleCancelRefresh}
        />

        <main ref={mainScrollRef} className="flex-1 overflow-y-auto px-4 lg:px-6 py-4">
          <div className="w-full max-w-[1600px] mx-auto">
            {activeTab === 'jobs' && (
              <JobsView
                roles={roles}
                categories={categories}
                savedViews={savedViews}
                filters={filters}
                onChangeFilters={setFilters}
                results={results}
                totalPostings={totalPostings}
                confirmedOpenings={confirmedOpenings}
                unknownOpenings={unknownOpenings}
                groups={groups}
                loading={loadingJobs}
                scheduler={scheduler}
                pendingBatchNotice={pendingBatchNotice}
                newlyArrivedIds={newlyArrivedIds}
                selectedVacancyId={selectedVacancyId}
                isDesktopSplit={isDesktopSplit}
                onApplyBatchUpdates={() => {
                  setPendingBatchNotice(false);
                  mainScrollRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
                  void fetchJobs(filters, true);
                }}
                onOpenAddRole={(m) => setRoleModalMode(m)}
                onSelectVacancy={(vid) => setSelectedVacancyId(vid)}
                onCloseDrawer={() => setSelectedVacancyId(null)}
                onOpenPrompt={(vid, mode) => setPromptModalState({ vid, mode })}
                onOpenTailor={(vid) => {
                  setSelectedVacancyId(null);
                  setTailorVacancyId(vid);
                  setActiveTab('resume');
                }}
                onShortlisted={() => void fetchJobs(filters, true)}
                onSearchAllEnabled={() => {
                  const allIds = roles.filter((r) => r.state === 'enabled').map((r) => r.id);
                  setFilters((prev) => ({ ...prev, role_ids: allIds }));
                  void apiSend('POST', '/api/refresh', { role_ids: allIds }).then((r: any) => {
                    if (r.scheduler) setScheduler(r.scheduler);
                  });
                }}
                onSearchSelected={() => {
                  void apiSend('POST', '/api/refresh', { role_ids: filters.role_ids }).then((r: any) => {
                    if (r.scheduler) setScheduler(r.scheduler);
                  });
                }}
                onSaveView={handleSaveView}
                onApplyView={handleApplyView}
                onOpenLiveSearch={() => setActiveTab('live-search')}
              />
            )}

            {activeTab === 'live-search' && (
              <LiveSearchView
                scheduler={scheduler}
                roles={roles}
                totalPostings={totalPostings}
                onRefreshNow={handleRefreshNow}
                onCancelRefresh={handleCancelRefresh}
                onOpenJobs={(vid) => {
                  setActiveTab('jobs');
                  if (vid) setSelectedVacancyId(vid);
                }}
              />
            )}

            {activeTab === 'insights' && (
              <InsightsView
                selectedRoleIds={filters.role_ids}
                batchVersion={scheduler.batch_version}
                onDrillDownToJobs={({ role_id, query }) => {
                  setFilters((prev) => ({
                    ...prev,
                    role_ids: role_id ? [role_id] : prev.role_ids,
                    q: query !== undefined ? query : prev.q,
                  }));
                  setActiveTab('jobs');
                }}
              />
            )}

            {activeTab === 'shortlist' && (
              <ShortlistView
                batchVersion={scheduler.batch_version}
                onSelectVacancy={(vid) => setSelectedVacancyId(vid)}
                onOpenPrompt={(vid, mode) => setPromptModalState({ vid, mode })}
                onOpenTailor={(vid) => {
                  setTailorVacancyId(vid);
                  setActiveTab('resume');
                }}
              />
            )}

            {activeTab === 'applications' && (
              <ApplicationsView onSelectVacancy={(vid) => setSelectedVacancyId(vid)} />
            )}

            {activeTab === 'resume' && (
              <ResumeProfileView
                roles={roles}
                vacancies={results}
                initialVacancyId={tailorVacancyId}
                onProfileUpdated={(_prof: CandidateProfile) => {
                  void fetchJobs(filters, true);
                }}
              />
            )}

            {activeTab === 'sources' && <SourcesView batchVersion={scheduler.batch_version} />}

            {activeTab === 'settings' && (
              <SettingsView theme={theme} onChangeTheme={handleThemeChange} />
            )}
          </div>
        </main>

        <LiveStatusBar
          scheduler={scheduler}
          hostMode={hostMode}
          onOpenMonitor={() => setActiveTab('live-search')}
          onOpenDiagnostics={() => setDiagnosticsOpen(true)}
        />
      </div>

      {roleModalMode && (
        <AddRoleModal
          mode={roleModalMode}
          roles={roles}
          categories={categories}
          onClose={() => setRoleModalMode(null)}
          onRolesUpdated={handleRolesUpdated}
        />
      )}

      {selectedVacancyId && !useInlineSplitDrawer && (
        <JobDrawer
          vacancyId={selectedVacancyId}
          onClose={() => setSelectedVacancyId(null)}
          onOpenPrompt={(vid, mode) => setPromptModalState({ vid, mode })}
          onOpenTailor={(vid) => {
            setSelectedVacancyId(null);
            setTailorVacancyId(vid);
            setActiveTab('resume');
          }}
          onShortlisted={() => void fetchJobs(filters)}
        />
      )}

      {promptModalState && (
        <PromptModal
          vacancyId={promptModalState.vid}
          activeQuery={filters.q}
          requiredKw={filters.required_keyword}
          preferredKw={filters.preferred_keyword}
          initialView={promptModalState.mode}
          onClose={() => setPromptModalState(null)}
        />
      )}

      {diagnosticsOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 backdrop-blur-[1px] p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Windows Runtime and Network Diagnostics"
        >
          <div className="w-full max-w-3xl max-h-[85vh] overflow-y-auto rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] p-5 shadow-2xl">
            <DiagnosticsPanel onClose={() => setDiagnosticsOpen(false)} />
          </div>
        </div>
      )}
    </div>
  );
}
