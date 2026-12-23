import React, { useEffect, useState } from 'react';
import {
  Area,
  ComposedChart,
  Line,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Download, RefreshCw, ShieldAlert, TrendingUp } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { apiRequest, downloadCsv, formatCurrency, formatNumber } from '../lib/api';
import type { ForecastItem, ModelInfo } from '../types';
import {
  AlertBanner,
  Badge,
  Button,
  EmptyState,
  LoadingState,
  ReliabilityBadge,
  SectionCard,
} from '../components/common/UI';

const HORIZONS = ['hourly', 'daily', 'weekly', 'monthly', 'yearly'] as const;
type Horizon = (typeof HORIZONS)[number];

interface ForecastResponse {
  horizon: Horizon;
  currency?: string;
  currency_confirmed?: boolean;
  currency_warning?: string | null;
  available: boolean;
  available_skus: string[];
  available_categories: string[];
  items: ForecastItem[];
}

interface ReliabilityResponse {
  overall_status: string;
  checks: { id: string; title: string; status: 'ok' | 'warning'; summary: string }[];
  missing_dates_count: number;
  outliers: { date: string; units: number; type: string; reason: string }[];
  drift_alerts: { scope: string; shift_pct: number; direction: string; message: string }[];
  history_months: number;
}

export const ForecastCentrePage: React.FC = () => {
  const { user } = useAuth();
  const isOwner = user?.role === 'OWNER';

  const [horizon, setHorizon] = useState<Horizon>('daily');
  const [selectedSku, setSelectedSku] = useState('');
  const [selectedCat, setSelectedCat] = useState('ALL');
  const [data, setData] = useState<ForecastResponse | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [reliability, setReliability] = useState<ReliabilityResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [training, setTraining] = useState(false);
  const [msg, setMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const load = async (h = horizon, sku = selectedSku, cat = selectedCat) => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ horizon: h });
      if (sku) params.set('sku_id', sku);
      else if (cat && cat !== 'ALL') params.set('category', cat);
      const [fRes, mRes, rRes] = await Promise.all([
        apiRequest<ForecastResponse>(`/forecasts/results?${params.toString()}`),
        apiRequest<ModelInfo[]>('/forecasts/models'),
        apiRequest<ReliabilityResponse>('/forecasts/reliability'),
      ]);
      setData(fRes);
      setModels(mRes);
      setReliability(rRes);
    } catch (err) {
      setMsg({ type: 'error', text: err instanceof Error ? err.message : 'Failed to load forecasts.' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(horizon, selectedSku, selectedCat);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleTrain = async () => {
    setTraining(true);
    setMsg(null);
    try {
      const summary = await apiRequest<{ horizons_generated: string[]; skus_forecasted: number }>(
        '/forecasts/train?max_skus=20',
        { method: 'POST' },
      );
      setMsg({
        type: 'success',
        text: `Backtesting complete! Generated horizons: ${summary.horizons_generated.join(', ')} (${summary.skus_forecasted} top SKUs).`,
      });
      await load(horizon, selectedSku, selectedCat);
    } catch (err) {
      setMsg({ type: 'error', text: err instanceof Error ? err.message : 'Training failed.' });
    } finally {
      setTraining(false);
    }
  };

  const chartData = (data?.items || []).map((it) => ({
    label: it.target_hour !== null ? `${it.target_date.slice(5)} ${String(it.target_hour).padStart(2, '0')}:00` : it.target_date,
    predicted: it.predicted_qty,
    lower: it.lower_bound,
    upper: it.upper_bound,
  }));

  const uniqueWarnings = Array.from(new Set((data?.items || []).flatMap((i) => i.warnings || [])));
  const activeModelsForHorizon = models.filter((m) => m.horizon === horizon);

  return (
    <div className="space-y-6">
      {/* Top Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm">
        <div className="flex flex-wrap items-center gap-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 p-1">
          {HORIZONS.map((h) => (
            <button
              key={h}
              onClick={() => {
                setHorizon(h);
                setSelectedSku('');
                setSelectedCat('ALL');
                load(h, '', 'ALL');
              }}
              className={`rounded-md px-3 py-1.5 text-xs font-medium capitalize transition ${
                horizon === h
                  ? 'bg-white dark:bg-slate-900 text-indigo-700 dark:text-indigo-300 shadow-sm'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
              }`}
            >
              {h}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {horizon === 'daily' && data && (
            <>
              <select
                value={selectedCat}
                onChange={(e) => {
                  setSelectedCat(e.target.value);
                  setSelectedSku('');
                  load(horizon, '', e.target.value);
                }}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs"
              >
                <option value="ALL">Store Aggregate</option>
                {data.available_categories.map((c) => (
                  <option key={c} value={c}>Category: {c}</option>
                ))}
              </select>
              <select
                value={selectedSku}
                onChange={(e) => {
                  setSelectedSku(e.target.value);
                  setSelectedCat('ALL');
                  load(horizon, e.target.value, 'ALL');
                }}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs max-w-[180px]"
              >
                <option value="">Filter by SKU...</option>
                {data.available_skus.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
            </>
          )}
          <Button
            size="sm"
            variant="secondary"
            disabled={!data?.available}
            onClick={() => downloadCsv(`/forecasts/export?horizon=${horizon}`, `retailpulse_forecasts_${horizon}.csv`)}
          >
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </Button>
          {isOwner && (
            <Button size="sm" loading={training} onClick={handleTrain}>
              <RefreshCw className="h-3.5 w-3.5" />
              Train & Backtest
            </Button>
          )}
        </div>
      </div>

      {msg && (
        <AlertBanner variant={msg.type === 'error' ? 'error' : 'success'}>{msg.text}</AlertBanner>
      )}

      {loading ? (
        <LoadingState message="Loading forecasts and model evaluations..." />
      ) : !data || !data.available ? (
        <EmptyState
          icon={<TrendingUp className="h-6 w-6" />}
          title={horizon === 'hourly' ? 'Hourly Forecasts Unavailable' : 'No Forecasts Generated Yet'}
          description={
            horizon === 'hourly'
              ? 'Hourly forecasting requires genuine transaction timestamps. Date-only datasets do not invent hourly demand patterns.'
              : isOwner
                ? 'Click "Train & Backtest" to run chronological rolling validation across Seasonal Naive, Moving Average, LightGBM, XGBoost, and Statsmodels ETS.'
                : 'Ask the store Owner to train the forecasting engine on approved sales data.'
          }
          action={
            isOwner && horizon !== 'hourly' ? (
              <Button loading={training} onClick={handleTrain}>Run Forecasting Pipeline</Button>
            ) : undefined
          }
        />
      ) : (
        <>
          {uniqueWarnings.map((w, i) => (
            <AlertBanner key={i} variant="warning">{w}</AlertBanner>
          ))}

          {/* Forecast Chart */}
          <SectionCard
            title={`${horizon.charAt(0).toUpperCase() + horizon.slice(1)} Demand Forecast`}
            subtitle={
              selectedSku
                ? `SKU: ${selectedSku}`
                : selectedCat !== 'ALL'
                  ? `Category: ${selectedCat}`
                  : 'Empirical backtest prediction interval (lower–upper) shown around expected quantity'
            }
          >
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                  <XAxis dataKey="label" tick={{ fontSize: 11 }} minTickGap={18} stroke="#94a3b8" />
                  <YAxis tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <Tooltip
                    contentStyle={{
                      borderRadius: 8,
                      border: '1px solid #334155',
                      backgroundColor: '#0f172a',
                      color: '#f8fafc',
                      fontSize: 12,
                    }}
                  />
                  <Area type="monotone" dataKey="upper" stroke="transparent" fill="#6366f1" fillOpacity={0.14} name="Upper Estimate" />
                  <Area type="monotone" dataKey="lower" stroke="transparent" fill="#6366f1" fillOpacity={0.05} name="Lower Estimate" />
                  <Line type="monotone" dataKey="predicted" stroke="#4f46e5" strokeWidth={2.5} dot={{ r: 2.5 }} name="Expected Units" />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </SectionCard>

          {/* Forecast Table */}
          <SectionCard title="Detailed Forecast Schedule" subtitle="Point forecasts with empirical uncertainty ranges and reliability status">
            <div className="overflow-x-auto max-h-96 overflow-y-auto">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-white dark:bg-slate-900 border-b border-slate-200 dark:border-slate-800 text-slate-500">
                  <tr>
                    <th className="pb-2 pr-3">Period</th>
                    <th className="pb-2 pr-3 text-right">Expected Qty</th>
                    <th className="pb-2 pr-3 text-right">Lower Est.</th>
                    <th className="pb-2 pr-3 text-right">Upper Est.</th>
                    <th className="pb-2 pr-3 text-right">Est. Revenue</th>
                    <th className="pb-2 pr-3">Model</th>
                    <th className="pb-2">Reliability</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {data.items.map((r) => (
                    <tr key={r.id}>
                      <td className="py-2 pr-3 font-medium">
                        {r.target_date}
                        {r.target_hour !== null && ` ${String(r.target_hour).padStart(2, '0')}:00`}
                      </td>
                      <td className="py-2 pr-3 text-right font-semibold text-indigo-700 dark:text-indigo-300">
                        {formatNumber(r.predicted_qty, 1)}
                      </td>
                      <td className="py-2 pr-3 text-right text-slate-500">{formatNumber(r.lower_bound, 1)}</td>
                      <td className="py-2 pr-3 text-right text-slate-500">{formatNumber(r.upper_bound, 1)}</td>
                      <td className="py-2 pr-3 text-right">
                        {r.predicted_revenue !== null ? formatCurrency(r.predicted_revenue, data.currency || 'UNKNOWN') : '—'}
                      </td>
                      <td className="py-2 pr-3 font-mono text-[11px]">{r.model_name}</td>
                      <td className="py-2"><ReliabilityBadge status={r.reliability_status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </SectionCard>
        </>
      )}

      {/* Model Evaluation Comparison */}
      {activeModelsForHorizon.length > 0 && (
        <SectionCard
          title="Chronological Backtesting Leaderboard"
          subtitle="Models evaluated on expanding out-of-sample time splits — winner selected automatically with baseline protection"
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                <tr>
                  <th className="pb-2 pr-3">Model</th>
                  <th className="pb-2 pr-3 text-right">WAPE</th>
                  <th className="pb-2 pr-3 text-right">MAE</th>
                  <th className="pb-2 pr-3 text-right">RMSE</th>
                  <th className="pb-2 pr-3 text-right">Bias</th>
                  <th className="pb-2 pr-3 text-right">Interval Cov.</th>
                  <th className="pb-2">Evaluation Window</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {activeModelsForHorizon.map((m) => (
                  <tr key={m.id} className={m.is_selected ? 'bg-indigo-50/40 dark:bg-indigo-500/10' : ''}>
                    <td className="py-2.5 pr-3 font-medium">
                      {m.model_name}{' '}
                      {m.is_selected && <Badge variant="success">Selected</Badge>}
                      {m.is_fallback && <Badge variant="warning">Fallback</Badge>}
                    </td>
                    <td className="py-2.5 pr-3 text-right font-mono">
                      {m.metrics.wape !== undefined ? `${(m.metrics.wape * 100).toFixed(1)}%` : '—'}
                    </td>
                    <td className="py-2.5 pr-3 text-right font-mono">{m.metrics.mae?.toFixed(2) ?? '—'}</td>
                    <td className="py-2.5 pr-3 text-right font-mono">{m.metrics.rmse?.toFixed(2) ?? '—'}</td>
                    <td className="py-2.5 pr-3 text-right font-mono">
                      {m.metrics.bias !== undefined ? `${(m.metrics.bias * 100).toFixed(1)}%` : '—'}
                    </td>
                    <td className="py-2.5 pr-3 text-right font-mono">
                      {m.metrics.interval_coverage !== undefined
                        ? `${(m.metrics.interval_coverage * 100).toFixed(0)}%`
                        : '—'}
                    </td>
                    <td className="py-2.5 text-slate-500">{m.eval_period}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionCard>
      )}

      {/* Prediction Reliability Engine */}
      {reliability && reliability.checks.length > 0 && (
        <SectionCard
          title="Prediction Reliability Engine"
          subtitle="Automated data-quality, stockout, outlier, and demand-drift checks"
          action={<ShieldAlert className="h-4 w-4 text-amber-500" />}
        >
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {reliability.checks.map((c) => (
              <div
                key={c.id}
                className={`rounded-lg border p-3.5 text-xs ${
                  c.status === 'warning'
                    ? 'border-amber-200 bg-amber-50/50 dark:border-amber-500/30 dark:bg-amber-500/10'
                    : 'border-emerald-200 bg-emerald-50/50 dark:border-emerald-500/30 dark:bg-emerald-500/10'
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-1">
                  <strong className="text-slate-900 dark:text-white">{c.title}</strong>
                  <Badge variant={c.status === 'warning' ? 'warning' : 'success'}>
                    {c.status === 'warning' ? 'Review' : 'OK'}
                  </Badge>
                </div>
                <p className="text-slate-600 dark:text-slate-300 leading-relaxed">{c.summary}</p>
              </div>
            ))}
          </div>
        </SectionCard>
      )}
    </div>
  );
};
