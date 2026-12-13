import React, { useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, FolderOpen, RefreshCw, ShieldCheck, X } from 'lucide-react';
import { apiGet, apiSend } from '../api';
import type { DiagnosticsReport, SourceProbeResult } from '../types';

interface DiagnosticsPanelProps {
  onClose?: () => void;
}

export const DiagnosticsPanel: React.FC<DiagnosticsPanelProps> = ({ onClose }) => {
  const [report, setReport] = useState<DiagnosticsReport | null>(null);
  const [probes, setProbes] = useState<SourceProbeResult[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [probing, setProbing] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadDiagnostics = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<DiagnosticsReport>('/api/diagnostics');
      setReport(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reach local diagnostics service.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDiagnostics();
  }, []);

  const handleRunProbe = async () => {
    setProbing(true);
    setError(null);
    try {
      const res = await apiSend<{ diagnostics: DiagnosticsReport; probes: SourceProbeResult[] }>(
        'POST',
        '/api/diagnostics/probe',
        {},
      );
      setReport(res.diagnostics);
      setProbes(res.probes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Connectivity probe failed.');
    } finally {
      setProbing(false);
    }
  };

  return (
    <div className="space-y-4 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-blue-600 dark:text-blue-400" />
          <div>
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Windows Runtime &amp; Network Diagnostics
            </h2>
            <p className="text-slate-500 dark:text-slate-400">
              Verify desktop window host, bundled UI files, SQLite storage, TLS certificates, and outbound reachability.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleRunProbe}
            disabled={probing}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-medium whitespace-nowrap"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${probing ? 'animate-spin' : ''}`} />
            <span>{probing ? 'Testing sources...' : 'Test job board connectivity'}</span>
          </button>
          <button
            type="button"
            onClick={async () => {
              const res = await apiSend<{ path: string }>('POST', '/api/system/open-logs', {});
              setActionMsg(`Logs folder: ${res.path}`);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 whitespace-nowrap"
          >
            <FolderOpen className="w-3.5 h-3.5" />
            <span>Open logs</span>
          </button>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label="Close diagnostics"
              className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {actionMsg && (
        <div className="px-3 py-2 rounded-lg border border-blue-500/30 bg-blue-500/10 text-blue-700 dark:text-blue-300 font-mono">
          {actionMsg}
        </div>
      )}

      {error && (
        <div className="px-3 py-2 rounded-lg border border-red-500/40 bg-red-500/10 text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {loading || !report ? (
        <div className="py-8 text-center text-slate-500">Collecting system diagnostics...</div>
      ) : (
        <>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/50 space-y-1">
              <div className="font-semibold text-slate-900 dark:text-slate-100 flex items-center justify-between">
                <span>Desktop Host &amp; TLS</span>
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
              </div>
              <div className="text-slate-600 dark:text-slate-300">Host: {report.runtime.webview_detail}</div>
              <div className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
                Python {report.runtime.python_version} · {report.runtime.certifi_available ? 'CA fallback ready' : 'System CA store'}
              </div>
              <div className="text-slate-500 dark:text-slate-400">
                Proxy: {report.runtime.proxy_detected ? report.runtime.proxy_schemes.join(', ') : 'Direct connection'}
              </div>
            </div>

            <div className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/50 space-y-1">
              <div className="font-semibold text-slate-900 dark:text-slate-100 flex items-center justify-between">
                <span>UI Asset Bundle</span>
                {report.web_bundle.healthy ? (
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                ) : (
                  <AlertCircle className="w-3.5 h-3.5 text-red-500" />
                )}
              </div>
              <div className="font-mono tabular-nums text-slate-600 dark:text-slate-300">
                {report.web_bundle.js_assets} JS · {report.web_bundle.css_assets} CSS · index {report.web_bundle.index_html ? 'OK' : 'Missing'}
              </div>
              <div className="font-mono text-[11px] text-slate-500 dark:text-slate-400 truncate" title={report.web_bundle.path}>
                {report.web_bundle.path}
              </div>
            </div>

            <div className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/50 space-y-1">
              <div className="font-semibold text-slate-900 dark:text-slate-100 flex items-center justify-between">
                <span>Local SQLite Database</span>
                {report.database.writable ? (
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                ) : (
                  <AlertCircle className="w-3.5 h-3.5 text-red-500" />
                )}
              </div>
              <div className="font-mono tabular-nums text-slate-600 dark:text-slate-300">
                {report.database.vacancies_count} jobs · {report.database.sources_enabled} sources enabled
              </div>
              <div className="font-mono text-[11px] text-slate-500 dark:text-slate-400 truncate" title={report.database.path}>
                {report.database.path}
              </div>
            </div>
          </div>

          {probes && (
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 overflow-hidden">
              <div className="px-3 py-2 bg-slate-50 dark:bg-slate-900/70 border-b border-slate-200 dark:border-slate-800 font-semibold text-slate-900 dark:text-slate-100">
                Live Outbound Source Connectivity ({probes.filter((p) => p.ok).length}/{probes.length} reachable)
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400">
                      <th className="py-1.5 px-3">Source</th>
                      <th className="py-1.5 px-3">DNS</th>
                      <th className="py-1.5 px-3">HTTP</th>
                      <th className="py-1.5 px-3 text-right">Latency</th>
                      <th className="py-1.5 px-3">Result</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200/70 dark:divide-slate-800/70 font-mono text-[11px] tabular-nums">
                    {probes.map((p) => (
                      <tr key={p.id}>
                        <td className="py-1.5 px-3 font-sans font-medium text-slate-800 dark:text-slate-200">{p.name}</td>
                        <td className="py-1.5 px-3">{p.dns_ok ? 'OK' : 'FAIL'}</td>
                        <td className="py-1.5 px-3">{p.http_status || '—'}</td>
                        <td className="py-1.5 px-3 text-right">{p.latency_ms}ms</td>
                        <td className={`py-1.5 px-3 font-sans ${p.ok ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-600 dark:text-red-400'}`}>
                          {p.ok ? p.error || 'Reachable' : p.error || 'Blocked / Unreachable'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {report.startup_log_tail.length > 0 && (
            <div className="space-y-1">
              <div className="font-semibold text-slate-900 dark:text-slate-100">Recent Startup Log</div>
              <pre className="p-2.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 font-mono text-[11px] text-slate-600 dark:text-slate-300 max-h-36 overflow-y-auto whitespace-pre-wrap">
                {report.startup_log_tail.join('\n')}
              </pre>
            </div>
          )}
        </>
      )}
    </div>
  );
};
