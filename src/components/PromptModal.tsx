import React, { useEffect, useState } from 'react';
import { AlertTriangle, Check, Copy, X } from 'lucide-react';
import { apiSend } from '../api';

interface TermItem {
  key: string;
  employer_phrase: string;
  canonical_term: string;
  term_kind: string;
  requirement_level: string;
  source_sentence: string;
  matched_filters: string[];
  evidence_status: string;
  selected: boolean;
}

interface KeywordPromptResponse {
  vacancy_id: string;
  revision_hash: string;
  job_title: string;
  company: string;
  is_partial: boolean;
  requirements_changed: boolean;
  terms: TermItem[];
  filter_tokens: string[];
  coverage_numerator: number;
  coverage_denominator: number;
  prompt_text: string;
  cover_letter_prompt: string;
  application_question_prompt: string;
}

interface PromptModalProps {
  vacancyId: string;
  activeQuery: string;
  requiredKw: string;
  preferredKw: string;
  initialView?: 'prompt' | 'keywords';
  onClose: () => void;
}

export const PromptModal: React.FC<PromptModalProps> = ({
  vacancyId,
  activeQuery,
  requiredKw,
  preferredKw,
  initialView = 'prompt',
  onClose,
}) => {
  const [data, setData] = useState<KeywordPromptResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [includeResume, setIncludeResume] = useState(true);
  const [promptTab, setPromptTab] = useState<'ats' | 'cover' | 'questions'>('ats');
  const [copied, setCopied] = useState(false);
  const [selectedMap, setSelectedMap] = useState<Record<string, boolean>>({});
  const [statusMap, setStatusMap] = useState<Record<string, string>>({});
  const [viewMode, setViewMode] = useState<'prompt' | 'keywords'>(initialView);

  const loadAnalysis = async (
    nextSel?: Record<string, boolean>,
    nextStatus?: Record<string, string>,
    saveSelections = false,
    incResume = includeResume,
  ) => {
    setLoading(true);
    try {
      const payload: Record<string, unknown> = {
        active_query: activeQuery,
        required_kw: requiredKw,
        preferred_kw: preferredKw,
        include_approved_resume: incResume,
        save_selections: saveSelections,
      };
      if (nextSel) payload.selected = nextSel;
      if (nextStatus) payload.evidence_status = nextStatus;

      const res = await apiSend<KeywordPromptResponse>('POST', `/api/jobs/${vacancyId}/keywords`, payload);
      setData(res);
      const sm: Record<string, boolean> = {};
      const st: Record<string, string> = {};
      for (const t of res.terms) {
        sm[t.key] = t.selected;
        st[t.key] = t.evidence_status;
      }
      setSelectedMap(sm);
      setStatusMap(st);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAnalysis();
  }, [vacancyId, activeQuery, requiredKw, preferredKw]);

  const toggleTerm = (key: string) => {
    const next = { ...selectedMap, [key]: !selectedMap[key] };
    setSelectedMap(next);
    void loadAnalysis(next, statusMap, true);
  };

  const changeEvidenceStatus = (key: string, val: string) => {
    const next = { ...statusMap, [key]: val };
    setStatusMap(next);
    void loadAnalysis(selectedMap, next, true);
  };

  const activePromptText = data
    ? promptTab === 'ats'
      ? data.prompt_text
      : promptTab === 'cover'
      ? data.cover_letter_prompt
      : data.application_question_prompt
    : '';

  const handleCopy = async () => {
    if (!data) return;
    try {
      await navigator.clipboard.writeText(activePromptText);
    } catch {
      // Fallback copy via textarea if clipboard permission is restricted
      const ta = document.createElement('textarea');
      ta.value = activePromptText;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    await apiSend('POST', `/api/jobs/${vacancyId}/prompts`, {
      prompt_type: promptTab,
      prompt_text: activePromptText,
      filter_context: { activeQuery, requiredKw, preferredKw },
      coverage_numerator: data.coverage_numerator,
      coverage_denominator: data.coverage_denominator,
    });
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/65 backdrop-blur-xs p-4" role="dialog" aria-modal="true" aria-label="ATS Resume Prompt and Keywords">
      <div className="w-full max-w-4xl rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] shadow-2xl flex flex-col max-h-[90vh] overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-4">
          <div className="min-w-0">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100 truncate">
              {data ? `${data.job_title} · ${data.company}` : 'Loading keyword analysis...'}
            </h2>
            {data && (
              <p className="text-xs text-slate-500 dark:text-slate-400 font-mono tabular-nums">
                Revision {data.revision_hash.slice(0, 10)} · Evidence-backed coverage: {data.coverage_numerator}/{data.coverage_denominator}
              </p>
            )}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => setViewMode('keywords')}
              className={`px-3 py-1.5 text-xs font-medium rounded-md ${viewMode === 'keywords' ? 'bg-blue-600 text-white' : 'border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300'}`}
            >
              Edit keywords
            </button>
            <button
              type="button"
              onClick={() => setViewMode('prompt')}
              className={`px-3 py-1.5 text-xs font-medium rounded-md ${viewMode === 'prompt' ? 'bg-blue-600 text-white' : 'border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300'}`}
            >
              Prompt preview
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close prompt dialog"
              className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {data?.is_partial && (
          <div className="mx-5 mt-3 px-3 py-2 rounded-lg border border-amber-500/40 bg-amber-500/10 flex items-center gap-2 text-xs text-amber-800 dark:text-amber-200">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>Partial description captured. Review the source link before finalizing résumé claims.</span>
          </div>
        )}

        {data?.requirements_changed && (
          <div className="mx-5 mt-3 px-3 py-2 rounded-lg border border-blue-500/40 bg-blue-500/10 text-xs text-blue-700 dark:text-blue-300">
            Employer requirements changed in a newer refresh since your previous keyword selection.
          </div>
        )}

        <div className="flex-1 overflow-y-auto p-5">
          {loading && !data ? (
            <div className="py-12 text-center text-sm text-slate-500">Extracting employer phrases...</div>
          ) : data && viewMode === 'keywords' ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
                <span>
                  Select exact employer phrases to include. Matched active filters:{' '}
                  {data.filter_tokens.length ? data.filter_tokens.join(', ') : 'None'}
                </span>
              </div>
              <div className="divide-y divide-slate-200 dark:divide-slate-800 border border-slate-200 dark:border-slate-800 rounded-lg">
                {data.terms.length === 0 ? (
                  <div className="p-4 text-xs text-slate-500">No structured technical phrases extracted for this revision.</div>
                ) : (
                  data.terms.map((t) => (
                    <div key={t.key} className="p-3 flex items-start justify-between gap-4">
                      <label className="flex items-start gap-2.5 cursor-pointer min-w-0">
                        <input
                          type="checkbox"
                          checked={!!selectedMap[t.key]}
                          onChange={() => toggleTerm(t.key)}
                          className="mt-1 rounded border-slate-400"
                        />
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2 text-xs">
                            <span className="font-semibold text-slate-900 dark:text-slate-100">{t.employer_phrase}</span>
                            <span className="text-slate-500 dark:text-slate-400">
                              · {t.term_kind} · {t.requirement_level}
                            </span>
                            {t.matched_filters.length > 0 && (
                              <span className="text-blue-600 dark:text-blue-400 font-medium">
                                · Matched filter: {t.matched_filters.join(', ')}
                              </span>
                            )}
                          </div>
                          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 line-clamp-2">
                            {t.source_sentence}
                          </p>
                        </div>
                      </label>
                      <select
                        value={statusMap[t.key] || t.evidence_status}
                        onChange={(e) => changeEvidenceStatus(t.key, e.target.value)}
                        aria-label={`Evidence status for ${t.employer_phrase}`}
                        className="text-xs px-2 py-1 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 shrink-0"
                      >
                        <option value="verified">verified</option>
                        <option value="verified (lab/portfolio)">verified (lab)</option>
                        <option value="needs confirmation">needs confirmation</option>
                        <option value="missing">missing</option>
                      </select>
                    </div>
                  ))
                )}
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
                  <button
                    type="button"
                    onClick={() => setPromptTab('ats')}
                    className={`px-2.5 py-1 text-xs font-medium rounded ${promptTab === 'ats' ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white' : 'text-slate-600 dark:text-slate-400'}`}
                  >
                    ATS Résumé Prompt
                  </button>
                  <button
                    type="button"
                    onClick={() => setPromptTab('cover')}
                    className={`px-2.5 py-1 text-xs font-medium rounded ${promptTab === 'cover' ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white' : 'text-slate-600 dark:text-slate-400'}`}
                  >
                    Cover Letter Prompt
                  </button>
                  <button
                    type="button"
                    onClick={() => setPromptTab('questions')}
                    className={`px-2.5 py-1 text-xs font-medium rounded ${promptTab === 'questions' ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white' : 'text-slate-600 dark:text-slate-400'}`}
                  >
                    Application Questions
                  </button>
                </div>

                <label className="inline-flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={includeResume}
                    onChange={(e) => {
                      const val = e.target.checked;
                      setIncludeResume(val);
                      void loadAnalysis(selectedMap, statusMap, false, val);
                    }}
                  />
                  <span>Include approved résumé evidence (contact details omitted)</span>
                </label>
              </div>

              <pre className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 text-xs font-mono text-slate-800 dark:text-slate-200 whitespace-pre-wrap leading-relaxed select-all">
                {activePromptText}
              </pre>
            </div>
          )}
        </div>

        <div className="px-5 py-3.5 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between gap-4">
          <span className="text-xs text-slate-500 dark:text-slate-400">
            Local deterministic template · Never promises ATS pass or interview
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300"
            >
              Close
            </button>
            <button
              type="button"
              onClick={handleCopy}
              disabled={!data}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium rounded-lg bg-blue-600 hover:bg-blue-700 text-white disabled:opacity-50"
            >
              {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copied ? 'Copied & saved to job history' : 'Copy prompt'}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
