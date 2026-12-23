import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Database,
  FileSpreadsheet,
  Trash2,
  Upload,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { apiRequest, formatBytes, formatNumber } from '../lib/api';
import type { DataQualityReport, DatasetVersion, UploadedFileSummary } from '../types';
import {
  AlertBanner,
  Badge,
  Button,
  SectionCard,
} from '../components/common/UI';

const CANONICAL_ORDER = [
  { key: 'transaction_datetime', label: 'Transaction Date / Time', required: true },
  { key: 'transaction_time', label: 'Transaction Time (if separate)', required: false },
  { key: 'product_name', label: 'Product Name / Description', required: true },
  { key: 'quantity', label: 'Quantity Sold', required: true },
  { key: 'unit_price', label: 'Unit Price', required: true },
  { key: 'transaction_id', label: 'Transaction / Invoice ID', required: false },
  { key: 'sku_id', label: 'SKU / Stock Code', required: false },
  { key: 'category', label: 'Category', required: false },
  { key: 'discount_amount', label: 'Discount Amount', required: false },
  { key: 'store_id', label: 'Store / Branch ID', required: false },
];

export const DataManagementPage: React.FC = () => {
  const { user } = useAuth();
  const isOwner = user?.role === 'OWNER';

  const [uploads, setUploads] = useState<UploadedFileSummary[]>([]);
  const [versions, setVersions] = useState<DatasetVersion[]>([]);
  const [activeReport, setActiveReport] = useState<DataQualityReport | null>(null);
  const [mappingDraft, setMappingDraft] = useState<Record<string, string>>({});
  const [deduplicate, setDeduplicate] = useState(true);
  const [dayfirst, setDayfirst] = useState<'auto' | 'true' | 'false'>('auto');
  const [importMode, setImportMode] = useState<'append' | 'replace'>('append');
  const [allowDup, setAllowDup] = useState(false);
  const [datasetCurrency, setDatasetCurrency] = useState('UNKNOWN');
  const [currencyConfirmed, setCurrencyConfirmed] = useState(false);

  const [busy, setBusy] = useState(false);
  const [confirmTarget, setConfirmTarget] = useState<{
    kind: 'upload' | 'version';
    id: number;
    label: string;
  } | null>(null);
  const [message, setMessage] = useState<{ type: 'success' | 'error' | 'info'; text: string } | null>(null);

  const refreshLists = async () => {
    const [u, v] = await Promise.all([
      apiRequest<UploadedFileSummary[]>('/data/uploads'),
      apiRequest<DatasetVersion[]>('/data/versions'),
    ]);
    setUploads(u);
    setVersions(v);
  };

  useEffect(() => {
    refreshLists();
  }, []);

  const populateMappingFromReport = (rep: DataQualityReport) => {
    const draft: Record<string, string> = {};
    for (const f of CANONICAL_ORDER) {
      const confirmed = rep.confirmed_mapping?.[f.key];
      const proposed = rep.proposed_mapping?.[f.key]?.source_column;
      draft[f.key] = (confirmed ?? proposed ?? '') || '';
    }
    setMappingDraft(draft);
    setAllowDup(false);
    const det = rep.uploaded_file.currency_code || rep.uploaded_file.detected_currency || 'UNKNOWN';
    setDatasetCurrency(det);
    setCurrencyConfirmed(Boolean(rep.uploaded_file.currency_confirmed));
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setMessage(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const rep = await apiRequest<DataQualityReport>('/data/upload', {
        method: 'POST',
        body: fd,
      });
      setActiveReport(rep);
      populateMappingFromReport(rep);
      await refreshLists();
      setMessage({ type: 'success', text: `Uploaded and inspected "${file.name}". Review header mapping below.` });
    } catch (err) {
      setMessage({ type: 'error', text: err instanceof Error ? err.message : 'Upload failed.' });
    } finally {
      setBusy(false);
      e.target.value = '';
    }
  };

  const handleImportUci = async () => {
    setBusy(true);
    setMessage(null);
    try {
      const rep = await apiRequest<DataQualityReport>('/data/demo/import-uci?max_rows=25000', {
        method: 'POST',
      });
      setActiveReport(rep);
      populateMappingFromReport(rep);
      await refreshLists();
      setMessage({ type: 'info', text: 'Staged real historical UCI Online Retail II sample (2009–2011). Confirm mapping to clean.' });
    } catch (err) {
      setMessage({ type: 'error', text: err instanceof Error ? err.message : 'UCI import unavailable.' });
    } finally {
      setBusy(false);
    }
  };

  const handleRunCleaning = async () => {
    if (!activeReport) return;
    setBusy(true);
    setMessage(null);
    try {
      const cleanedMap: Record<string, string | null> = {};
      for (const f of CANONICAL_ORDER) {
        cleanedMap[f.key] = mappingDraft[f.key] ? mappingDraft[f.key] : null;
      }
      const rep = await apiRequest<DataQualityReport>(
        `/data/uploads/${activeReport.uploaded_file.id}/mapping`,
        {
          method: 'POST',
          body: JSON.stringify({
            mapping: cleanedMap,
            dayfirst: dayfirst === 'auto' ? null : dayfirst === 'true',
            deduplicate_exact: deduplicate,
            currency_code: datasetCurrency,
            currency_confirmed: currencyConfirmed && datasetCurrency !== 'UNKNOWN',
          }),
        },
      );
      setActiveReport(rep);
      await refreshLists();
      setMessage({
        type: 'success',
        text: `Cleaning complete: ${formatNumber(rep.valid_rows)} valid rows ready for approval (${formatNumber(rep.rejected_rows)} rejected).`,
      });
    } catch (err) {
      setMessage({ type: 'error', text: err instanceof Error ? err.message : 'Cleaning failed.' });
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async () => {
    if (!activeReport) return;
    setBusy(true);
    setMessage(null);
    try {
      const ver = await apiRequest<DatasetVersion>(
        `/data/uploads/${activeReport.uploaded_file.id}/approve`,
        {
          method: 'POST',
          body: JSON.stringify({
            mode: importMode,
            allow_duplicate_import: allowDup,
            currency_code: datasetCurrency,
            currency_confirmed: currencyConfirmed && datasetCurrency !== 'UNKNOWN',
          }),
        },
      );
      await refreshLists();
      setActiveReport(null);
      setMessage({
        type: 'success',
        text: `Approved Dataset Version v${ver.version_number} (${formatNumber(ver.row_count)} rows). You can now view analytics and train forecasts.`,
      });
    } catch (err) {
      setMessage({ type: 'error', text: err instanceof Error ? err.message : 'Approval failed.' });
    } finally {
      setBusy(false);
    }
  };

  const handleOpenReport = async (uploadId: number) => {
    try {
      const rep = await apiRequest<DataQualityReport>(`/data/uploads/${uploadId}/report`);
      setActiveReport(rep);
      populateMappingFromReport(rep);
    } catch (err) {
      setMessage({ type: 'error', text: err instanceof Error ? err.message : 'Could not load report.' });
    }
  };

  const handleConfirmDelete = async () => {
    if (!confirmTarget) return;
    setBusy(true);
    setMessage(null);
    try {
      if (confirmTarget.kind === 'upload') {
        const res = await apiRequest<{ message: string }>(`/data/uploads/${confirmTarget.id}`, { method: 'DELETE' });
        if (activeReport?.uploaded_file.id === confirmTarget.id) setActiveReport(null);
        setMessage({ type: 'success', text: res.message || `Deleted "${confirmTarget.label}".` });
      } else {
        const res = await apiRequest<{ message: string }>(`/data/versions/${confirmTarget.id}`, { method: 'DELETE' });
        setMessage({ type: 'success', text: res.message || `Deleted "${confirmTarget.label}".` });
      }
      setConfirmTarget(null);
      await refreshLists();
    } catch (err) {
      setMessage({ type: 'error', text: err instanceof Error ? err.message : 'Delete failed.' });
    } finally {
      setBusy(false);
    }
  };

  const sourceColumns = activeReport ? Object.keys(activeReport.column_profile) : [];

  return (
    <div className="space-y-6">
      {!isOwner && (
        <AlertBanner variant="info" title="Read-Only Access">
          Only the store <strong>OWNER</strong> can upload, map, clean, approve, replace, or delete datasets.
        </AlertBanner>
      )}

      {message && (
        <AlertBanner variant={message.type === 'error' ? 'error' : message.type === 'success' ? 'success' : 'info'}>
          {message.text}
        </AlertBanner>
      )}

      {confirmTarget && isOwner && (
        <div className="rounded-xl border border-rose-300 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs text-rose-900 dark:text-rose-200">
            <p className="font-semibold">Confirm Permanent Deletion</p>
            <p className="mt-0.5">
              Delete <strong>{confirmTarget.label}</strong> and all linked sales/purchase records for this business?
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => setConfirmTarget(null)}>
              Cancel
            </Button>
            <Button
              size="sm"
              loading={busy}
              onClick={handleConfirmDelete}
              className="bg-rose-600 hover:bg-rose-700 text-white"
            >
              Confirm Delete
            </Button>
          </div>
        </div>
      )}

      {/* Upload Box */}
      {isOwner && (
        <SectionCard
          title="Step 1 — Upload Sales File"
          subtitle="Supports CSV, XLSX, and XLS (up to 50 MB). Original files are preserved unmodified with SHA-256 hashing."
          action={
            <Button size="sm" variant="secondary" loading={busy} onClick={handleImportUci}>
              <FileSpreadsheet className="h-4 w-4" />
              Stage UCI Historical Demo
            </Button>
          }
        >
          <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-800/40 px-6 py-10 text-center hover:border-indigo-400 transition">
            <Upload className="h-8 w-8 text-indigo-500" />
            <p className="mt-3 text-sm font-medium text-slate-900 dark:text-white">
              Click to select a sales file (CSV, XLSX, XLS)
            </p>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Inconsistent column names are automatically detected and proposed for confirmation.
            </p>
            <input
              type="file"
              accept=".csv,.xlsx,.xls"
              onChange={handleFileUpload}
              disabled={busy}
              className="hidden"
            />
          </label>
        </SectionCard>
      )}

      {/* Active Inspection / Mapping / Cleaning / Approval Workbench */}
      {activeReport && isOwner && (
        <SectionCard
          title={`Review & Clean: ${activeReport.uploaded_file.original_filename}`}
          subtitle={`${formatNumber(activeReport.total_rows)} rows · Status: ${activeReport.uploaded_file.status}`}
          action={
            <Badge variant={activeReport.uploaded_file.status === 'awaiting_approval' ? 'warning' : 'indigo'}>
              {activeReport.uploaded_file.status}
            </Badge>
          }
        >
          <div className="space-y-5">
            {/* Warnings */}
            {activeReport.warnings.map((w, i) => (
              <AlertBanner key={i} variant="warning">{w}</AlertBanner>
            ))}

            {/* Step 3: Column Mapping Table */}
            {activeReport.uploaded_file.status !== 'approved' && (
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-3">
                  Step 2 & 3 — Verify Automatic Header Mapping
                </h4>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                      <tr>
                        <th className="pb-2 pr-3">Canonical Field</th>
                        <th className="pb-2 pr-3">Mapped File Column</th>
                        <th className="pb-2 pr-3">Confidence</th>
                        <th className="pb-2">Reason / Notes</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                      {CANONICAL_ORDER.map((f) => {
                        const prop = activeReport.proposed_mapping[f.key];
                        const conf = prop ? Math.round(prop.confidence * 100) : 0;
                        return (
                          <tr key={f.key}>
                            <td className="py-2 pr-3 font-medium text-slate-900 dark:text-white">
                              {f.label}{' '}
                              {f.required && <span className="text-rose-500">*</span>}
                            </td>
                            <td className="py-2 pr-3">
                              <select
                                value={mappingDraft[f.key] || ''}
                                onChange={(e) =>
                                  setMappingDraft((prev) => ({ ...prev, [f.key]: e.target.value }))
                                }
                                className="w-56 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1 text-xs"
                              >
                                <option value="">— Not Mapped —</option>
                                {sourceColumns.map((col) => (
                                  <option key={col} value={col}>{col}</option>
                                ))}
                              </select>
                            </td>
                            <td className="py-2 pr-3">
                              <Badge variant={conf >= 80 ? 'success' : conf >= 50 ? 'warning' : 'default'}>
                                {conf}%
                              </Badge>
                            </td>
                            <td className="py-2 text-slate-500 dark:text-slate-400">
                              {prop?.reason || 'Optional'}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-4 text-xs">
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={deduplicate}
                      onChange={(e) => setDeduplicate(e.target.checked)}
                    />
                    Separate exact duplicate rows
                  </label>
                  <label className="flex items-center gap-2">
                    Date order:
                    <select
                      value={dayfirst}
                      onChange={(e) => setDayfirst(e.target.value as 'auto' | 'true' | 'false')}
                      className="rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2 py-1 text-xs"
                    >
                      <option value="auto">Auto-detect</option>
                      <option value="true">DD/MM/YYYY (UK/IN)</option>
                      <option value="false">MM/DD/YYYY (US)</option>
                    </select>
                  </label>
                  <label className="flex items-center gap-2">
                    Dataset Currency:
                    <select
                      value={datasetCurrency}
                      onChange={(e) => {
                        setDatasetCurrency(e.target.value);
                        setCurrencyConfirmed(e.target.value !== 'UNKNOWN');
                      }}
                      className="rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2 py-1 text-xs"
                    >
                      <option value="UNKNOWN">UNKNOWN (No symbol)</option>
                      <option value="INR">INR (₹)</option>
                      <option value="GBP">GBP (£)</option>
                      <option value="USD">USD ($)</option>
                      <option value="EUR">EUR (€)</option>
                      <option value="AED">AED</option>
                      <option value="SGD">SGD (S$)</option>
                    </select>
                  </label>
                  <label className="flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={currencyConfirmed}
                      disabled={datasetCurrency === 'UNKNOWN'}
                      onChange={(e) => setCurrencyConfirmed(e.target.checked)}
                    />
                    Confirm currency
                  </label>
                  <Button size="sm" loading={busy} onClick={handleRunCleaning}>
                    Run Cleaning & Validation
                  </Button>
                </div>
              </div>
            )}

            {/* Step 5: Data Quality Report Summary */}
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
              <div className="rounded-lg bg-slate-50 dark:bg-slate-800 p-3">
                <p className="text-slate-500">Total Rows</p>
                <p className="mt-1 text-base font-bold">{formatNumber(activeReport.total_rows)}</p>
              </div>
              <div className="rounded-lg bg-emerald-50 dark:bg-emerald-500/10 p-3">
                <p className="text-emerald-700 dark:text-emerald-300">Valid Rows</p>
                <p className="mt-1 text-base font-bold text-emerald-800 dark:text-emerald-200">{formatNumber(activeReport.valid_rows)}</p>
              </div>
              <div className="rounded-lg bg-rose-50 dark:bg-rose-500/10 p-3">
                <p className="text-rose-700 dark:text-rose-300">Rejected</p>
                <p className="mt-1 text-base font-bold text-rose-800 dark:text-rose-200">{formatNumber(activeReport.rejected_rows)}</p>
              </div>
              <div className="rounded-lg bg-amber-50 dark:bg-amber-500/10 p-3">
                <p className="text-amber-700 dark:text-amber-300">Duplicates</p>
                <p className="mt-1 text-base font-bold text-amber-800 dark:text-amber-200">{formatNumber(activeReport.duplicate_rows)}</p>
              </div>
              <div className="rounded-lg bg-slate-50 dark:bg-slate-800 p-3">
                <p className="text-slate-500">Returns Flagged</p>
                <p className="mt-1 text-base font-bold">{formatNumber(activeReport.return_rows)}</p>
              </div>
              <div className="rounded-lg bg-indigo-50 dark:bg-indigo-500/10 p-3">
                <p className="text-indigo-700 dark:text-indigo-300">Granularity</p>
                <p className="mt-1 text-base font-bold capitalize text-indigo-800 dark:text-indigo-200">{activeReport.available_granularity}</p>
              </div>
            </div>

            {/* Cleaning Logs */}
            {activeReport.cleaning_logs.length > 0 && (
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
                  Transformation & Cleaning Audit Log
                </h4>
                <div className="max-h-48 overflow-y-auto space-y-1.5 rounded-lg border border-slate-200 dark:border-slate-800 p-3 text-xs">
                  {activeReport.cleaning_logs.map((l) => (
                    <div key={l.id} className="flex items-start gap-2">
                      <Badge variant={l.severity === 'error' ? 'danger' : l.severity === 'warning' ? 'warning' : 'default'}>
                        {l.severity}
                      </Badge>
                      <span className="text-slate-700 dark:text-slate-300">{l.message}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Rejected Rows Preview */}
            {activeReport.sample_rejected_rows.length > 0 && (
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wide text-rose-600 mb-2">
                  Rejected Rows Sample (Quarantined — Never Silently Deleted)
                </h4>
                <div className="overflow-x-auto rounded-lg border border-rose-200 dark:border-rose-900">
                  <table className="w-full text-left text-[11px]">
                    <thead className="bg-rose-50 dark:bg-rose-500/10 text-rose-800 dark:text-rose-200">
                      <tr>
                        {Object.keys(activeReport.sample_rejected_rows[0]).slice(0, 7).map((k) => (
                          <th key={k} className="px-2.5 py-1.5 font-medium">{k}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-rose-100 dark:divide-rose-900/40">
                      {activeReport.sample_rejected_rows.slice(0, 8).map((row, idx) => (
                        <tr key={idx}>
                          {Object.keys(activeReport.sample_rejected_rows[0]).slice(0, 7).map((k) => (
                            <td key={k} className="px-2.5 py-1.5">{row[k]}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Step 6 & 7: Owner Approval */}
            {activeReport.uploaded_file.status === 'awaiting_approval' && (
              <div className="rounded-xl border border-indigo-200 dark:border-indigo-500/40 bg-indigo-50/50 dark:bg-indigo-500/10 p-4">
                <h4 className="text-sm font-semibold text-slate-900 dark:text-white flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-indigo-600" />
                  Owner Approval — Commit to Forecasting Database
                </h4>
                <div className="mt-3 flex flex-wrap items-center gap-4 text-xs">
                  <label className="flex items-center gap-1.5">
                    <input
                      type="radio"
                      name="importMode"
                      checked={importMode === 'append'}
                      onChange={() => setImportMode('append')}
                    />
                    Add new records (append)
                  </label>
                  <label className="flex items-center gap-1.5">
                    <input
                      type="radio"
                      name="importMode"
                      checked={importMode === 'replace'}
                      onChange={() => setImportMode('replace')}
                    />
                    Replace historical dataset
                  </label>
                  {activeReport.duplicate_import_detected && (
                    <label className="flex items-center gap-1.5 text-amber-800 dark:text-amber-200 font-medium">
                      <input
                        type="checkbox"
                        checked={allowDup}
                        onChange={(e) => setAllowDup(e.target.checked)}
                      />
                      I confirm importing this duplicate file hash
                    </label>
                  )}
                  <Button size="sm" loading={busy} onClick={handleApprove}>
                    Approve & Commit Dataset
                  </Button>
                </div>
              </div>
            )}
          </div>
        </SectionCard>
      )}

      {/* Upload History */}
      <SectionCard title="Uploaded Files History" subtitle="Original files preserved with audit trail">
        {uploads.length === 0 ? (
          <p className="text-xs text-slate-500">No files uploaded yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                <tr>
                  <th className="pb-2 pr-3">File</th>
                  <th className="pb-2 pr-3">Type</th>
                  <th className="pb-2 pr-3">Rows</th>
                  <th className="pb-2 pr-3">Size</th>
                  <th className="pb-2 pr-3">Status</th>
                  <th className="pb-2">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {uploads.map((u) => (
                  <tr key={u.id}>
                    <td className="py-2.5 pr-3 font-medium text-slate-900 dark:text-white">
                      {u.original_filename}{' '}
                      {u.is_demo && <Badge variant="warning">DEMO</Badge>}
                    </td>
                    <td className="py-2.5 pr-3 uppercase text-slate-500">{u.upload_type} ({u.file_type})</td>
                    <td className="py-2.5 pr-3">{formatNumber(u.row_count)}</td>
                    <td className="py-2.5 pr-3">{formatBytes(u.file_size_bytes)}</td>
                    <td className="py-2.5 pr-3">
                      <Badge variant={u.status === 'approved' ? 'success' : u.status === 'awaiting_approval' ? 'warning' : 'default'}>
                        {u.status}
                      </Badge>
                    </td>
                    <td className="py-2.5 flex items-center gap-3">
                      {isOwner && (
                        <>
                          {u.upload_type === 'sales' && (
                            <button
                              onClick={() => handleOpenReport(u.id)}
                              className="text-indigo-600 dark:text-indigo-400 hover:underline font-medium"
                            >
                              {u.status === 'approved' ? 'Report' : 'Review'}
                            </button>
                          )}
                          <button
                            onClick={() => setConfirmTarget({ kind: 'upload', id: u.id, label: u.original_filename })}
                            className="text-rose-600 hover:text-rose-700"
                            title="Delete upload"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      {/* Dataset Versions */}
      <SectionCard title="Dataset Versions" subtitle="Approved snapshots used for analytics and forecasting" action={<Database className="h-4 w-4 text-slate-400" />}>
        {versions.length === 0 ? (
          <p className="text-xs text-slate-500">No approved dataset versions yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                <tr>
                  <th className="pb-2 pr-3">Version</th>
                  <th className="pb-2 pr-3">Mode</th>
                  <th className="pb-2 pr-3">Rows</th>
                  <th className="pb-2 pr-3">Date Range</th>
                  <th className="pb-2 pr-3">Timestamps</th>
                  <th className="pb-2 pr-3">Status</th>
                  {isOwner && <th className="pb-2">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {versions.map((v) => (
                  <tr key={v.id}>
                    <td className="py-2 pr-3 font-mono font-semibold">v{v.version_number}</td>
                    <td className="py-2 pr-3 uppercase">{v.import_mode}</td>
                    <td className="py-2 pr-3">{formatNumber(v.row_count)}</td>
                    <td className="py-2 pr-3 text-slate-500">
                      {v.date_start?.slice(0, 10)} → {v.date_end?.slice(0, 10)}
                    </td>
                    <td className="py-2 pr-3">{v.has_timestamps ? 'Yes (Hourly capable)' : 'Date only'}</td>
                    <td className="py-2 pr-3">
                      <Badge variant={v.is_active ? 'success' : 'default'}>
                        {v.is_active ? 'Active' : 'Archived'}
                      </Badge>
                    </td>
                    {isOwner && (
                      <td className="py-2">
                        <button
                          onClick={() => setConfirmTarget({ kind: 'version', id: v.id, label: `Dataset Version v${v.version_number}` })}
                          className="text-rose-600 hover:text-rose-700"
                          title="Delete dataset version"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
    </div>
  );
};
