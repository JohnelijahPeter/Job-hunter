export type ThemeMode = 'dark' | 'light' | 'system';

export type NavTab =
  | 'jobs'
  | 'live-search'
  | 'insights'
  | 'shortlist'
  | 'applications'
  | 'resume'
  | 'sources'
  | 'settings';

export interface RoleItem {
  id: string;
  name: string;
  category: string;
  aliases: string[];
  required_cues: string[];
  excluded_cues: string[];
  require_ai_evidence: boolean;
  state: 'enabled' | 'paused' | 'archived';
  is_starter: boolean;
  sort_order: number;
}

export interface SavedView {
  id: string;
  name: string;
  is_all_enabled: number;
  role_ids_json: string;
  filters_json: string;
  sort_by: string;
  sort_dir: string;
}

export interface SourceProgressItem {
  id: string;
  name: string;
  adapter_type: string;
  base_url: string;
  status: string;
  current_detail: string;
  step_done: number;
  step_total: number;
  added: number;
  changed: number;
  duplicate: number;
  found: number;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface ActivityLogEntry {
  ts: string;
  source: string;
  message: string;
  kind: string;
}

export interface SchedulerStatus {
  active: boolean;
  run_id: string | null;
  trigger_type?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  current_source: string | null;
  completed_sources: number;
  total_sources: number;
  added: number;
  changed: number;
  errors: number;
  stale: boolean;
  paused: boolean;
  batch_version: number;
  active_roles?: string[];
  search_keywords?: string[];
  source_progress?: SourceProgressItem[];
  activity_log?: ActivityLogEntry[];
  recent_discoveries?: Array<{
    id?: string | null;
    title: string;
    employer: string;
    source?: string;
  }>;
}

export interface ScoreBreakdownItem {
  score: number | null;
  weight: number;
  detail: string;
}

export interface VacancyScore {
  profile_needed: boolean;
  score: number | null;
  bucket: 'apply_now' | 'review' | 'stretch' | 'profile_needed';
  confidence: string;
  evidence_coverage_pct: number;
  best_role_id: string | null;
  best_role_name: string | null;
  breakdown: Record<string, ScoreBreakdownItem>;
  matched_required: string[];
  matched_preferred: string[];
  lab_credits: string[];
  critical_gaps: string[];
  missing_listing_data: string[];
}

export interface MatchedRoleTag {
  role_id: string;
  role_name: string;
  category?: string;
  match_type: string;
  explanation_excerpt: string;
  confidence: number;
}

export interface VacancyListItem {
  id: string;
  title: string;
  employer: string;
  company_site: string;
  industry: string;
  department: string;
  requisition_id: string;
  seniority: string;
  employment_type: string;
  location_display: string;
  city: string | null;
  country: string | null;
  work_mode: string;
  india_eligibility: string;
  eligibility_wording: string;
  salary_text: string;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_period: string | null;
  inr_annual_min: number | null;
  inr_annual_max: number | null;
  openings_count: number | null;
  openings_wording: string;
  openings_status: string;
  openings_conflict: boolean;
  experience_min: number | null;
  experience_text: string;
  apply_url: string | null;
  direct_apply_available: boolean;
  original_listing_url: string;
  deadline_at: string | null;
  posted_at: string | null;
  posted_ist: string;
  age_ist: string;
  date_quality: string;
  first_seen_at: string;
  first_seen_ist: string;
  last_seen_at: string;
  status: string;
  is_partial: boolean;
  role_summary: string;
  matched_roles: MatchedRoleTag[];
  sources: Array<{ source_id: string; source_url: string; apply_url: string | null; source_name: string | null }>;
  contacts_count: number;
  contacts: Array<{ name: string | null; designation: string | null; email: string | null; phone: string | null; contact_url: string | null; source_url: string }>;
  score: VacancyScore;
  required_coverage: number | null;
  shortlist_stage: string | null;
  shortlist_bucket: string | null;
  shortlist_notes: string;
}

export interface SearchFilters {
  q: string;
  role_ids: string[];
  location: string;
  eligibility: string[];
  india_eligible_only: boolean;
  browse_all_remote: boolean;
  strict_filters: boolean;
  work_mode: string;
  seniority: string;
  employment_type: string;
  date_preset: string;
  date_from: string;
  date_to: string;
  experience_min: string;
  experience_max: string;
  salary_min_inr: string;
  openings_min: string;
  openings_max: string;
  exact_openings_only: boolean;
  unknown_openings_only: boolean;
  active_only: boolean;
  unapplied_only: boolean;
  direct_apply_only: boolean;
  contact_available: boolean;
  application_status: string;
  source_id: string;
  match_min: string;
  required_keyword: string;
  preferred_keyword: string;
  sort_by: string;
  sort_dir: 'asc' | 'desc';
}

export interface CandidateProfile {
  confirmed: boolean;
  full_name: string;
  headline: string;
  email: string;
  phone: string;
  location: string;
  work_preferences: {
    preferred_locations: string[];
    preferred_work_modes: string[];
    min_salary_inr: number;
    notice_period_days: number;
  };
  professional_experience: Array<{
    id: string;
    title: string;
    employer: string;
    dates: string;
    status: string;
    bullets: string[];
  }>;
  lab_projects: Array<{
    id: string;
    title: string;
    status: string;
    bullets: string[];
  }>;
  skills_verified: Array<{ name: string; category: string; status?: string }>;
  skills_suggested: Array<{ name: string; category: string; source?: string; status?: string }>;
  skills_in_progress: Array<{ name: string; category: string }>;
  certifications: Array<{ name: string; status?: string }>;
  role_priorities: Record<string, 'high' | 'medium' | 'stretch'>;
  scoring_weights: Record<string, number>;
  scoring_thresholds: { apply_now_min: number; review_min: number };
}

export interface SourceRecord {
  id: string;
  name: string;
  adapter_type: string;
  base_url: string;
  enabled: number;
  is_fixture: number;
  cadence_minutes: number;
  robots_status: string;
  last_attempt_at: string | null;
  last_success_at: string | null;
  next_check_at: string | null;
  last_error: string | null;
  added_count: number;
  changed_count: number;
  closed_count: number;
  duplicate_count: number;
  error_count: number;
  parser_warning: string | null;
}

export interface SourceProbeResult {
  id: string;
  name: string;
  probe_url: string;
  dns_ok: boolean;
  http_status: number;
  latency_ms: number;
  ok: boolean;
  error: string | null;
}

export interface DiagnosticsReport {
  checked_at: string;
  runtime: {
    platform: string;
    is_windows: boolean;
    python_version: string;
    host_mode: string;
    webview_detail: string;
    app_dir: string;
    certifi_available: boolean;
    proxy_detected: boolean;
    proxy_schemes: string[];
  };
  web_bundle: {
    path: string;
    index_html: boolean;
    js_assets: number;
    css_assets: number;
    healthy: boolean;
  };
  database: {
    path: string;
    exists: boolean;
    writable: boolean;
    vacancies_count: number;
    sources_enabled: number;
  };
  recent_runs: Array<{
    id: string;
    trigger_type: string;
    status: string;
    started_at: string;
    finished_at: string | null;
    completed_queries: number;
    total_queries: number;
    new_vacancies: number;
    updated_vacancies: number;
  }>;
  startup_log_tail: string[];
}
