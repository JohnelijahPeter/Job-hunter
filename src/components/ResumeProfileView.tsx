import React, { useEffect, useState } from 'react';
import { CheckCircle2, Download, FileUp, Plus, Save, AlertTriangle } from 'lucide-react';
import { apiDownloadBlob, apiGet, apiSend } from '../api';
import type { CandidateProfile, RoleItem, VacancyListItem } from '../types';

interface ResumeProfileViewProps {
  roles: RoleItem[];
  vacancies: VacancyListItem[];
  initialVacancyId?: string | null;
  onProfileUpdated: (profile: CandidateProfile) => void;
}

export const ResumeProfileView: React.FC<ResumeProfileViewProps> = ({
  roles,
  vacancies,
  initialVacancyId,
  onProfileUpdated,
}) => {
  const [profile, setProfile] = useState<CandidateProfile | null>(null);
  const [pasteText, setPasteText] = useState('');
  const [newVerifiedSkill, setNewVerifiedSkill] = useState('');
  const [newInProgress, setNewInProgress] = useState('');
  const [selectedVacId, setSelectedVacId] = useState<string>(initialVacancyId || '');
  const [tailorDraft, setTailorDraft] = useState<any>(null);
  const [savingMsg, setSavingMsg] = useState<string | null>(null);

  useEffect(() => {
    apiGet<{ profile: CandidateProfile }>('/api/profile').then((res) => setProfile(res.profile));
  }, []);

  useEffect(() => {
    if (initialVacancyId) {
      setSelectedVacId(initialVacancyId);
      void loadTailorDraft(initialVacancyId);
    } else if (!selectedVacId && vacancies.length > 0) {
      setSelectedVacId(vacancies[0].id);
    }
  }, [initialVacancyId, vacancies]);

  const loadTailorDraft = async (vid: string) => {
    if (!vid) return;
    const draft = await apiSend<any>('POST', `/api/jobs/${vid}/tailor`, {});
    setTailorDraft(draft);
  };

  const saveProfile = async (nextProf: CandidateProfile, confirmNow = nextProf.confirmed) => {
    const payload = { ...nextProf, confirmed: confirmNow };
    const res = await apiSend<{ profile: CandidateProfile }>('PUT', '/api/profile', payload);
    setProfile(res.profile);
    onProfileUpdated(res.profile);
    setSavingMsg(confirmNow ? 'Profile confirmed and scoring updated.' : 'Draft profile saved.');
    setTimeout(() => setSavingMsg(null), 3000);
  };

  const confirmSuggestedEvidence = async () => {
    if (!profile) return;
    const promotedSkills = [
      ...profile.skills_verified,
      ...profile.skills_suggested
        .filter((s) => !profile.skills_verified.some((v) => v.name.toLowerCase() === s.name.toLowerCase()))
        .map((s) => ({ name: s.name, category: s.category, status: 'verified' })),
    ];
    const promotedExp = profile.professional_experience.map((e) => ({ ...e, status: 'verified' }));
    const promotedLabs = profile.lab_projects.map((l) => ({ ...l, status: 'verified' }));
    await saveProfile(
      {
        ...profile,
        skills_verified: promotedSkills,
        skills_suggested: [],
        professional_experience: promotedExp,
        lab_projects: promotedLabs,
      },
      true,
    );
  };

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !profile) return;
    const ext = file.name.toLowerCase().endsWith('.docx') ? 'docx' : file.name.toLowerCase().endsWith('.pdf') ? 'pdf' : 'text';
    const buf = await file.arrayBuffer();
    const bytes = new Uint8Array(buf);
    let bin = '';
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    const b64 = btoa(bin);
    const res = await apiSend<{ original_text: string; parsed: any }>('POST', '/api/resume/import', {
      format: ext,
      filename: file.name,
      data_base64: ext === 'text' ? undefined : b64,
      text: ext === 'text' ? new TextDecoder().decode(bytes) : undefined,
    });
    setPasteText(res.original_text);
    const p = res.parsed;
    setProfile({
      ...profile,
      full_name: p.full_name || profile.full_name,
      headline: p.headline || profile.headline,
      email: p.email || profile.email,
      phone: p.phone || profile.phone,
      skills_verified: p.skills_verified?.length ? p.skills_verified : profile.skills_verified,
      professional_experience: p.professional_experience?.length ? p.professional_experience : profile.professional_experience,
      lab_projects: p.lab_projects?.length ? p.lab_projects : profile.lab_projects,
      certifications: p.certifications?.length ? p.certifications : profile.certifications,
    });
    setSavingMsg('Master résumé imported locally. Review extracted facts and confirm below.');
  };

  const handleParsePasted = async () => {
    if (!pasteText.trim() || !profile) return;
    const res = await apiSend<{ parsed: any }>('POST', '/api/resume/import', {
      format: 'text',
      filename: 'pasted_resume.txt',
      text: pasteText,
    });
    const p = res.parsed;
    setProfile({
      ...profile,
      full_name: p.full_name || profile.full_name,
      headline: p.headline || profile.headline,
      email: p.email || profile.email,
      phone: p.phone || profile.phone,
      skills_verified: p.skills_verified?.length ? p.skills_verified : profile.skills_verified,
      professional_experience: p.professional_experience?.length ? p.professional_experience : profile.professional_experience,
      lab_projects: p.lab_projects?.length ? p.lab_projects : profile.lab_projects,
      certifications: p.certifications?.length ? p.certifications : profile.certifications,
    });
    setSavingMsg('Parsed pasted résumé text locally. Review and confirm.');
  };

  if (!profile) return <div className="py-12 text-center text-sm text-slate-500">Loading profile &amp; résumé workspace...</div>;

  return (
    <div className="space-y-5">
      {!profile.confirmed && (
        <div className="p-4 rounded-xl border border-amber-500/40 bg-amber-500/10 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold text-amber-900 dark:text-amber-200">
                Profile confirmation needed before match scoring
              </div>
              <p className="text-slate-700 dark:text-slate-300 mt-0.5">
                Starter evidence (Cisco Meraki, WAN/VPN, network security, firewall governance, Jira Service Management, IT service delivery) is staged below. Confirm or edit it to enable 0–100 scoring.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={confirmSuggestedEvidence}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-amber-600 hover:bg-amber-700 text-white font-medium"
          >
            <CheckCircle2 className="w-4 h-4" />
            <span>Confirm starter evidence &amp; enable scoring</span>
          </button>
        </div>
      )}

      {savingMsg && (
        <div className="px-4 py-2 rounded-lg border border-emerald-500/40 bg-emerald-500/10 text-xs text-emerald-700 dark:text-emerald-300">
          {savingMsg}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Left: Candidate Profile Editor & Importer */}
        <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Candidate Evidence &amp; Master Résumé</h2>
            <label className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800">
              <FileUp className="w-3.5 h-3.5" />
              <span>Import DOCX / PDF</span>
              <input type="file" accept=".docx,.pdf,.txt" onChange={handleImportFile} className="hidden" />
            </label>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <input
              type="text"
              value={profile.full_name}
              onChange={(e) => setProfile({ ...profile, full_name: e.target.value })}
              placeholder="Full name (restored on local DOCX/PDF export)"
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
            />
            <input
              type="text"
              value={profile.headline}
              onChange={(e) => setProfile({ ...profile, headline: e.target.value })}
              placeholder="Headline"
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
            />
            <input
              type="email"
              value={profile.email}
              onChange={(e) => setProfile({ ...profile, email: e.target.value })}
              placeholder="Email (kept local, omitted from copied prompts)"
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
            />
            <input
              type="text"
              value={profile.location}
              onChange={(e) => setProfile({ ...profile, location: e.target.value })}
              placeholder="Location (e.g. Chennai, India)"
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
            />
          </div>

          {/* Paste Resume Box */}
          <div className="space-y-1.5 text-xs">
            <textarea
              rows={3}
              value={pasteText}
              onChange={(e) => setPasteText(e.target.value)}
              placeholder="Or paste master résumé plain text here to parse locally..."
              className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
            />
            <button
              type="button"
              onClick={handleParsePasted}
              className="px-3 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              Parse pasted text
            </button>
          </div>

          {/* Verified vs Suggested vs In Progress Skills */}
          <div className="space-y-3 text-xs">
            <div>
              <div className="font-semibold text-slate-800 dark:text-slate-200 mb-1">
                Verified Skills ({profile.skills_verified.length})
              </div>
              <div className="flex flex-wrap gap-1.5 mb-2">
                {profile.skills_verified.map((s) => (
                  <button
                    key={s.name}
                    type="button"
                    onClick={() => setProfile({ ...profile, skills_verified: profile.skills_verified.filter((x) => x.name !== s.name) })}
                    className="px-2 py-1 rounded border border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                  >
                    {s.name} ×
                  </button>
                ))}
              </div>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={newVerifiedSkill}
                  onChange={(e) => setNewVerifiedSkill(e.target.value)}
                  placeholder="Add verified skill..."
                  className="flex-1 px-2.5 py-1.5 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
                />
                <button
                  type="button"
                  onClick={() => {
                    if (!newVerifiedSkill.trim()) return;
                    setProfile({
                      ...profile,
                      skills_verified: [...profile.skills_verified, { name: newVerifiedSkill.trim(), category: 'skill', status: 'verified' }],
                    });
                    setNewVerifiedSkill('');
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border border-slate-300 dark:border-slate-700"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add</span>
                </button>
              </div>
            </div>

            {profile.skills_suggested.length > 0 && (
              <div>
                <div className="font-semibold text-amber-700 dark:text-amber-300 mb-1">
                  Suggested Starter Evidence (Needs Confirmation)
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {profile.skills_suggested.map((s) => (
                    <button
                      key={s.name}
                      type="button"
                      onClick={() =>
                        setProfile({
                          ...profile,
                          skills_verified: [...profile.skills_verified, { name: s.name, category: s.category, status: 'verified' }],
                          skills_suggested: profile.skills_suggested.filter((x) => x.name !== s.name),
                        })
                      }
                      className="px-2 py-1 rounded border border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-200"
                    >
                      + Confirm {s.name}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div>
              <div className="font-semibold text-slate-800 dark:text-slate-200 mb-1">
                Skills In Progress ({profile.skills_in_progress.length})
              </div>
              <div className="flex flex-wrap gap-1.5 mb-2">
                {profile.skills_in_progress.map((s) => (
                  <button
                    key={s.name}
                    type="button"
                    onClick={() => setProfile({ ...profile, skills_in_progress: profile.skills_in_progress.filter((x) => x.name !== s.name) })}
                    className="px-2 py-1 rounded border border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-300"
                  >
                    {s.name} ×
                  </button>
                ))}
              </div>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={newInProgress}
                  onChange={(e) => setNewInProgress(e.target.value)}
                  placeholder="Add learning / in-progress skill..."
                  className="flex-1 px-2.5 py-1.5 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
                />
                <button
                  type="button"
                  onClick={() => {
                    if (!newInProgress.trim()) return;
                    setProfile({
                      ...profile,
                      skills_in_progress: [...profile.skills_in_progress, { name: newInProgress.trim(), category: 'skill' }],
                    });
                    setNewInProgress('');
                  }}
                  className="px-2.5 py-1.5 rounded border border-slate-300 dark:border-slate-700"
                >
                  Add
                </button>
              </div>
            </div>
          </div>

          <div className="pt-2 border-t border-slate-200 dark:border-slate-800 flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => saveProfile(profile, true)}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium rounded-lg bg-blue-600 hover:bg-blue-700 text-white"
            >
              <Save className="w-3.5 h-3.5" />
              <span>Save &amp; confirm profile</span>
            </button>
          </div>
        </section>

        {/* Right: Per-Job Local Resume Tailor & Single-Column Export */}
        <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">In-App Résumé Tailor &amp; Export</h2>
            <div className="flex items-center gap-2 text-xs">
              <select
                value={selectedVacId}
                onChange={(e) => {
                  setSelectedVacId(e.target.value);
                  void loadTailorDraft(e.target.value);
                }}
                aria-label="Target job for tailoring"
                className="max-w-[220px] px-2.5 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
              >
                <option value="">Select a stored job...</option>
                {vacancies.map((v) => (
                  <option key={v.id} value={v.id}>{v.title} · {v.employer}</option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => selectedVacId && loadTailorDraft(selectedVacId)}
                disabled={!selectedVacId}
                className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-medium disabled:opacity-50"
              >
                Generate draft
              </button>
            </div>
          </div>

          {!tailorDraft ? (
            <div className="py-12 text-center text-xs text-slate-500">
              Select a vacancy and click Generate draft to rank verified bullets, review changes, and export single-column DOCX or selectable-text PDF.
            </div>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="p-2.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50 flex flex-wrap items-center justify-between gap-2">
                <span>Local keyword coverage: <strong className="font-mono">{tailorDraft.coverage_after}</strong></span>
                <span className="text-slate-500">Single-column layout · Verified facts only</span>
              </div>

              <div>
                <label className="block font-semibold mb-1">Tailored Summary</label>
                <textarea
                  rows={3}
                  value={tailorDraft.summary_text}
                  onChange={(e) => setTailorDraft({ ...tailorDraft, summary_text: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
                />
              </div>

              {tailorDraft.missing_mandatory?.length > 0 && (
                <div className="text-red-600 dark:text-red-400">
                  Missing mandatory requirements (kept out of résumé claims): {tailorDraft.missing_mandatory.join(', ')}
                </div>
              )}

              <div className="space-y-2">
                <div className="font-semibold">Change-by-Change Review</div>
                {tailorDraft.changes.map((chg: any, idx: number) => (
                  <div key={chg.id} className="p-2.5 rounded-lg border border-slate-200 dark:border-slate-800 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-medium">{chg.section}</span>
                      <div className="flex items-center gap-1.5">
                        {(['accepted', 'rejected'] as const).map((st) => (
                          <button
                            key={st}
                            type="button"
                            onClick={() => {
                              const next = [...tailorDraft.changes];
                              next[idx] = { ...chg, status: st };
                              setTailorDraft({ ...tailorDraft, changes: next });
                            }}
                            className={`px-2 py-0.5 rounded border ${
                              chg.status === st
                                ? st === 'accepted'
                                  ? 'border-emerald-500 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                                  : 'border-red-500 bg-red-500/10 text-red-700 dark:text-red-300'
                                : 'border-slate-300 dark:border-slate-700'
                            }`}
                          >
                            {st === 'accepted' ? 'Accept' : 'Reject'}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="text-slate-600 dark:text-slate-300">{chg.proposed}</div>
                  </div>
                ))}
              </div>

              <div className="pt-2 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={async () => {
                    await apiSend('POST', `/api/jobs/${selectedVacId}/tailor`, { draft: tailorDraft });
                    setSavingMsg('Tailored résumé version saved under vacancy ID.');
                  }}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 font-medium"
                >
                  Save version
                </button>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => apiDownloadBlob('GET', `/api/jobs/${selectedVacId}/tailor/export?format=docx`, `resume_${selectedVacId}.docx`)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-medium"
                  >
                    <Download className="w-3.5 h-3.5" />
                    <span>Export DOCX</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => apiDownloadBlob('GET', `/api/jobs/${selectedVacId}/tailor/export?format=pdf`, `resume_${selectedVacId}.pdf`)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 font-medium"
                  >
                    <Download className="w-3.5 h-3.5" />
                    <span>Export PDF</span>
                  </button>
                </div>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
};
