import React, { useEffect, useState } from 'react';
import { BookmarkPlus, ExternalLink, FileEdit, Copy, X, AlertCircle, CheckCircle2 } from 'lucide-react';
import { apiGet, apiSend } from '../api';
import type { VacancyScore } from '../types';

interface JobDrawerProps {
  vacancyId: string;
  inline?: boolean;
  onClose: () => void;
  onOpenPrompt: (vacancyId: string, mode: 'prompt' | 'keywords') => void;
  onOpenTailor: (vacancyId: string) => void;
  onShortlisted: () => void;
}

interface VacancyDetailResponse {
  vacancy: Record<string, any>;
  matched_roles: Array<{ role_id: string; role_name: string; category: string; match_type: string; explanation_excerpt: string; confidence: number }>;
  terms: Array<{ id: number; term: string; canonical_term: string; term_kind: string; requirement_level: string; source_sentence: string }>;
  sources: Array<{ source_id: string; source_name: string | null; source_url: string; apply_url: string | null }>;
  contacts: Array<{ name: string | null; designation: string | null; email: string | null; phone: string | null; contact_url: string | null; source_url: string }>;
  revisions: Array<{ revision_hash: string; observed_at: string; source_name: string | null }>;
  prompt_versions: Array<{ id: string; prompt_type: string; coverage_numerator: number; coverage_denominator: number; copied_at: string }>;
  shortlist: { stage: string; notes: string; bucket: string } | null;
  score: VacancyScore;
}

const np = (val: unknown): string => {
  if (val === null || val === undefined || val === '') return 'Not published';
  return String(val);
};

export const JobDrawer: React.FC<JobDrawerProps> = ({
  vacancyId,
  inline = false,
  onClose,
  onOpenPrompt,
  onOpenTailor,
  onShortlisted,
}) => {
  const [detail, setDetail] = useState<VacancyDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [savingShortlist, setSavingShortlist] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    apiGet<VacancyDetailResponse>(`/api/jobs/${vacancyId}`)
      .then((res) => {
        if (active) setDetail(res);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [vacancyId]);

  const handleShortlist = async () => {
    if (!detail) return;
    setSavingShortlist(true);
    try {
      await apiSend('POST', '/api/shortlist', {
        vacancy_id: vacancyId,
        bucket: detail.score.bucket === 'profile_needed' ? 'review' : detail.score.bucket,
        score: detail.score.score ?? 0,
        stage: 'shortlisted',
      });
      const updated = await apiGet<VacancyDetailResponse>(`/api/jobs/${vacancyId}`);
      setDetail(updated);
      onShortlisted();
    } finally {
      setSavingShortlist(false);
    }
  };

  const v = detail?.vacancy;
  const directUrl = v?.apply_url && v.apply_url !== v.original_listing_url ? v.apply_url : null;
  const fallbackUrl = v?.original_listing_url && v.original_listing_url !== 'Not published' ? v.original_listing_url : null;

  const panelBody = (
    <div
      className={
        inline
          ? 'w-full h-full bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 rounded-xl flex flex-col overflow-hidden'
          : 'w-full max-w-2xl h-full bg-white dark:bg-[#111827] border-l border-slate-200 dark:border-slate-800 shadow-2xl flex flex-col'
      }
    >
      <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-start justify-between gap-4 shrink-0">
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              {v ? v.title : 'Loading vacancy...'}
            </h2>
            {v && (
              <div className="text-xs text-slate-600 dark:text-slate-400 mt-1">
                <span>{v.employer}</span>
                <span aria-hidden="true"> · </span>
                <span>{v.location_display}</span>
                <span aria-hidden="true"> · </span>
                <span>{v.work_mode}</span>
                <span aria-hidden="true"> · </span>
                <span className="font-mono">{v.posted_ist}</span>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close detail drawer"
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Primary Action Strip */}
        {v && detail && (
          <div className="px-5 py-2.5 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/60 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleShortlist}
              disabled={savingShortlist}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-700"
            >
              {detail.shortlist ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" /> : <BookmarkPlus className="w-3.5 h-3.5" />}
              <span>{detail.shortlist ? `Shortlisted (${detail.shortlist.stage})` : 'Shortlist'}</span>
            </button>
            <button
              type="button"
              onClick={() => onOpenPrompt(vacancyId, 'prompt')}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-700"
            >
              <Copy className="w-3.5 h-3.5" />
              <span>Copy ATS prompt</span>
            </button>
            <button
              type="button"
              onClick={() => onOpenTailor(vacancyId)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-700"
            >
              <FileEdit className="w-3.5 h-3.5" />
              <span>Tailor résumé</span>
            </button>
            {fallbackUrl && (
              <a
                href={fallbackUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <ExternalLink className="w-3.5 h-3.5" />
                <span>View source</span>
              </a>
            )}
            {(directUrl || fallbackUrl) && (
              <a
                href={directUrl || fallbackUrl || '#'}
                target="_blank"
                rel="noopener noreferrer"
                className="ml-auto inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-medium rounded-lg bg-blue-600 hover:bg-blue-700 text-white"
              >
                <ExternalLink className="w-3.5 h-3.5" />
                <span>{directUrl ? 'Apply' : 'View listing'}</span>
              </a>
            )}
          </div>
        )}

        <div className="flex-1 overflow-y-auto p-5 space-y-6">
          {loading || !detail || !v ? (
            <div className="py-12 text-center text-sm text-slate-500">Loading stored vacancy record...</div>
          ) : (
            <>
              {/* Score & Rationale */}
              <section className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/50 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-900 dark:text-slate-100">Candidate Match Assessment</span>
                  {detail.score.profile_needed ? (
                    <span className="text-xs font-medium text-amber-600 dark:text-amber-400">Profile needed</span>
                  ) : (
                    <span className="text-sm font-mono font-semibold text-slate-900 dark:text-slate-100 tabular-nums">
                      {detail.score.score}/100 · {detail.score.bucket.replace('_', ' ')} ({detail.score.confidence} confidence, {detail.score.evidence_coverage_pct}% assessable)
                    </span>
                  )}
                </div>
                {!detail.score.profile_needed && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs pt-1">
                    {Object.entries(detail.score.breakdown).map(([k, val]) => (
                      <div key={k} className="flex items-center justify-between border-b border-slate-200/70 dark:border-slate-800 py-1">
                        <span className="text-slate-600 dark:text-slate-400">{k.replace(/_/g, ' ')}</span>
                        <span className="font-mono text-slate-900 dark:text-slate-100">{val.score !== null ? `${val.score}%` : 'Unknown'} · {val.detail}</span>
                      </div>
                    ))}
                  </div>
                )}
                {detail.score.critical_gaps.length > 0 && (
                  <div className="text-xs text-red-600 dark:text-red-400 pt-1">
                    Critical gaps: {detail.score.critical_gaps.join(', ')}
                  </div>
                )}
                {detail.score.lab_credits.length > 0 && (
                  <div className="text-xs text-blue-600 dark:text-blue-400">
                    Lab / portfolio partial credits: {detail.score.lab_credits.join(', ')}
                  </div>
                )}
              </section>

              {/* Matched Roles with Excerpts */}
              <section className="space-y-2">
                <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">Matched Roles &amp; Evidence Excerpts</h3>
                {detail.matched_roles.length === 0 ? (
                  <p className="text-xs text-slate-500">No active role rules matched this listing.</p>
                ) : (
                  <div className="space-y-2">
                    {detail.matched_roles.map((rm) => (
                      <div key={rm.role_id} className="p-2.5 rounded-lg border border-slate-200 dark:border-slate-800 text-xs">
                        <div className="font-medium text-slate-900 dark:text-slate-100">
                          {rm.role_name} · <span className="text-slate-500 font-normal">{rm.match_type}</span>
                        </div>
                        <p className="text-slate-600 dark:text-slate-400 mt-0.5">{rm.explanation_excerpt}</p>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              {/* Structured Field Groups */}
              <section className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
                <div className="space-y-1.5 p-3 rounded-lg border border-slate-200 dark:border-slate-800">
                  <div className="font-semibold text-slate-900 dark:text-slate-100 mb-1">Vacancy &amp; Application</div>
                  <div><span className="text-slate-500">Employer:</span> {np(v.employer)}</div>
                  <div><span className="text-slate-500">Requisition ID:</span> {np(v.requisition_id)}</div>
                  <div><span className="text-slate-500">Seniority:</span> {np(v.seniority)}</div>
                  <div><span className="text-slate-500">Employment Type:</span> {np(v.employment_type)}</div>
                  <div><span className="text-slate-500">Employer Status:</span> {np(v.status)}</div>
                  <div><span className="text-slate-500">Openings:</span> {v.openings_count !== null ? `${v.openings_count} (${v.openings_wording})` : v.openings_wording}
                    {v.openings_conflict ? <span className="text-amber-500 ml-1">(Conflict flagged)</span> : null}
                  </div>
                  <div><span className="text-slate-500">Deadline:</span> {v.deadline_at ? v.deadline_at : 'Not published'}</div>
                </div>

                <div className="space-y-1.5 p-3 rounded-lg border border-slate-200 dark:border-slate-800">
                  <div className="font-semibold text-slate-900 dark:text-slate-100 mb-1">Location &amp; Compensation</div>
                  <div><span className="text-slate-500">Location:</span> {np(v.location_display)}</div>
                  <div><span className="text-slate-500">India Eligibility:</span> {np(v.india_eligibility)} ({np(v.eligibility_wording)})</div>
                  <div><span className="text-slate-500">Time-zone Overlap:</span> {np(v.timezone_overlap)}</div>
                  <div><span className="text-slate-500">Original Salary:</span> {np(v.salary_text)}</div>
                  <div><span className="text-slate-500">INR Annual:</span> {v.inr_annual_min ? `₹${Math.round(v.inr_annual_min).toLocaleString('en-IN')} - ₹${Math.round(v.inr_annual_max || v.inr_annual_min).toLocaleString('en-IN')}` : 'Not published'}</div>
                  <div><span className="text-slate-500">Experience Required:</span> {np(v.experience_text)}</div>
                  <div><span className="text-slate-500">Education:</span> {np(v.education_text)}</div>
                </div>
              </section>

              {/* Technology & Duties */}
              <section className="space-y-2">
                <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">Extracted Requirements, Tools &amp; Duties</h3>
                <div className="grid grid-cols-1 gap-1.5 text-xs">
                  {detail.terms.length === 0 ? (
                    <span className="text-slate-500">Not published</span>
                  ) : (
                    detail.terms.slice(0, 24).map((t) => (
                      <div key={t.id} className="flex items-baseline justify-between gap-3 py-1 border-b border-slate-100 dark:border-slate-800/70">
                        <div>
                          <span className="font-medium text-slate-900 dark:text-slate-100">{t.canonical_term}</span>
                          {t.term.toLowerCase() !== t.canonical_term.toLowerCase() && (
                            <span className="text-slate-500 ml-1">({t.term})</span>
                          )}
                        </div>
                        <span className="text-slate-500 dark:text-slate-400 shrink-0">
                          {t.term_kind} · {t.requirement_level}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </section>

              {/* Recruitment Contacts */}
              <section className="space-y-2">
                <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">Recruitment Contact</h3>
                {detail.contacts.length === 0 ? (
                  <p className="text-xs text-slate-500">Not published</p>
                ) : (
                  detail.contacts.map((c, i) => (
                    <div key={i} className="text-xs text-slate-700 dark:text-slate-300">
                      {np(c.name)} · {np(c.designation)} · {np(c.email || c.phone || c.contact_url)}
                    </div>
                  ))
                )}
              </section>

              {/* Sources & Description */}
              <section className="space-y-2">
                <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                  Full Stored Description {v.is_partial ? '(Partial Snippet)' : ''}
                </h3>
                {v.is_partial ? (
                  <div className="flex items-center gap-1.5 text-xs text-amber-600 dark:text-amber-400">
                    <AlertCircle className="w-3.5 h-3.5" />
                    <span>Only a partial description snippet was published by the source.</span>
                  </div>
                ) : null}
                <pre className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 text-xs text-slate-700 dark:text-slate-300 whitespace-pre-wrap font-sans leading-relaxed">
                  {v.raw_text}
                </pre>
              </section>

              <section className="space-y-1 text-xs text-slate-500 dark:text-slate-400">
                <div>Sources merged ({detail.sources.length}): {detail.sources.map((s) => s.source_name || s.source_id).join(', ')}</div>
                <div>First seen: {v.first_seen_ist} · Last verified: {v.last_verified_ist} · Revisions: {detail.revisions.length} · Saved prompts: {detail.prompt_versions.length}</div>
              </section>
            </>
          )}
        </div>
      </div>
  );

  if (inline) {
    return (
      <aside aria-label="Vacancy Details" className="w-full h-full">
        {panelBody}
      </aside>
    );
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-950/50 backdrop-blur-[1px]" role="dialog" aria-modal="true" aria-label="Vacancy Details">
      {panelBody}
    </div>
  );
};
