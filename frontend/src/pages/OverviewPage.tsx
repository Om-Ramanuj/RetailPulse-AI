import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  Database,
  DollarSign,
  Layers,
  Package,
  Receipt,
  ShoppingBag,
} from 'lucide-react';
import { apiRequest, formatCurrency, formatNumber } from '../lib/api';
import type { OverviewResponse } from '../types';
import {
  AlertBanner,
  Button,
  EmptyState,
  KpiCard,
  LoadingState,
  SectionCard,
} from '../components/common/UI';

export const OverviewPage: React.FC = () => {
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [categories, setCategories] = useState<string[]>([]);
  const [selectedCategory, setSelectedCategory] = useState('ALL');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [metric, setMetric] = useState<'revenue' | 'units'>('revenue');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = async (cat = selectedCategory, sd = startDate, ed = endDate) => {
    setLoading(true);
    setError('');
    try {
      const params = new URLSearchParams();
      if (cat && cat !== 'ALL') params.set('category', cat);
      if (sd) params.set('start_date', sd);
      if (ed) params.set('end_date', ed);
      const res = await apiRequest<OverviewResponse>(`/analytics/overview?${params.toString()}`);
      setData(res);
      if (cat === 'ALL' && res.category_share.length > 0) {
        setCategories(res.category_share.map((c) => c.category));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load overview.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (loading && !data) return <LoadingState message="Loading store overview..." />;
  if (error) return <AlertBanner variant="error" title="Error loading overview">{error}</AlertBanner>;
  if (!data || !data.has_data) {
    return (
      <EmptyState
        icon={<Database className="h-6 w-6" />}
        title="No Approved Sales Data Yet"
        description="Upload a CSV, XLSX, or XLS sales file in Data Management, confirm column mappings, review the cleaning report, and approve the dataset to unlock live analytics and demand forecasts."
        action={
          <Link to="/data">
            <Button>Go to Data Management</Button>
          </Link>
        }
      />
    );
  }

  const { kpis, currency, date_range } = data;

  return (
    <div className="space-y-6">
      {/* Filters */}
      <div className="flex flex-wrap items-end justify-between gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm">
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label className="block text-[11px] font-medium text-slate-500 dark:text-slate-400 mb-1">
              Category
            </label>
            <select
              value={selectedCategory}
              onChange={(e) => {
                setSelectedCategory(e.target.value);
                load(e.target.value, startDate, endDate);
              }}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-1.5 text-xs text-slate-800 dark:text-slate-200"
            >
              <option value="ALL">All Categories</option>
              {categories.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-medium text-slate-500 dark:text-slate-400 mb-1">
              From Date
            </label>
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-1.5 text-xs text-slate-800 dark:text-slate-200"
            />
          </div>
          <div>
            <label className="block text-[11px] font-medium text-slate-500 dark:text-slate-400 mb-1">
              To Date
            </label>
            <input
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-1.5 text-xs text-slate-800 dark:text-slate-200"
            />
          </div>
          <Button size="sm" onClick={() => load(selectedCategory, startDate, endDate)}>
            Apply
          </Button>
          {(startDate || endDate || selectedCategory !== 'ALL') && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setSelectedCategory('ALL');
                setStartDate('');
                setEndDate('');
                load('ALL', '', '');
              }}
            >
              Reset
            </Button>
          )}
        </div>
        {date_range && (
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Data range: <strong className="text-slate-800 dark:text-slate-200">{date_range.start}</strong> to{' '}
            <strong className="text-slate-800 dark:text-slate-200">{date_range.end}</strong> ({date_range.observed_days} observed days)
          </p>
        )}
      </div>

      {/* Honest warnings */}
      {data.warnings.length > 0 && (
        <div className="space-y-2">
          {data.warnings.map((w, idx) => (
            <AlertBanner key={idx} variant="warning">{w}</AlertBanner>
          ))}
        </div>
      )}

      {/* KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
        <KpiCard
          title="Net Revenue"
          value={formatCurrency(kpis.total_revenue, currency)}
          subtitle="Includes recorded returns & discounts"
          icon={<DollarSign className="h-5 w-5" />}
          accent="indigo"
        />
        <KpiCard
          title="Units Sold"
          value={formatNumber(kpis.total_units)}
          subtitle={kpis.return_units > 0 ? `${formatNumber(kpis.return_units)} returned units` : 'Gross positive sales'}
          icon={<ShoppingBag className="h-5 w-5" />}
          accent="emerald"
        />
        <KpiCard
          title="Transactions"
          value={formatNumber(kpis.total_transactions)}
          subtitle={
            kpis.avg_order_value !== null
              ? `Avg ${formatCurrency(kpis.avg_order_value, currency)} / order`
              : 'Order IDs not present (AOV unavailable)'
          }
          icon={<Receipt className="h-5 w-5" />}
          accent="slate"
        />
        <KpiCard
          title="Active SKUs"
          value={formatNumber(kpis.active_skus)}
          subtitle="Unique products sold"
          icon={<Package className="h-5 w-5" />}
          accent="amber"
        />
        <KpiCard
          title="Categories"
          value={formatNumber(kpis.active_categories)}
          subtitle={data.has_timestamps ? 'Hourly + daily capable' : 'Daily granularity only'}
          icon={<Layers className="h-5 w-5" />}
          accent="indigo"
        />
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <SectionCard
          title="Historical Sales Trend"
          subtitle="Observed trading days only (missing dates are not filled as zeros)"
          className="xl:col-span-2"
          action={
            <div className="flex rounded-lg border border-slate-200 dark:border-slate-700 p-0.5 text-xs">
              <button
                onClick={() => setMetric('revenue')}
                className={`rounded-md px-2.5 py-1 font-medium transition ${metric === 'revenue' ? 'bg-indigo-600 text-white' : 'text-slate-600 dark:text-slate-300'}`}
              >
                Revenue
              </button>
              <button
                onClick={() => setMetric('units')}
                className={`rounded-md px-2.5 py-1 font-medium transition ${metric === 'units' ? 'bg-indigo-600 text-white' : 'text-slate-600 dark:text-slate-300'}`}
              >
                Units
              </button>
            </div>
          }
        >
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.daily_trend}>
                <defs>
                  <linearGradient id="revGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#6366f1" stopOpacity={0.28} />
                    <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={24} stroke="#94a3b8" />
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
                <Area
                  type="monotone"
                  dataKey={metric}
                  stroke="#6366f1"
                  strokeWidth={2}
                  fill="url(#revGrad)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </SectionCard>

        <SectionCard title="Revenue by Category" subtitle="Share of positive sales revenue">
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.category_share.slice(0, 8)} layout="vertical" margin={{ left: 12 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                <XAxis type="number" tick={{ fontSize: 11 }} stroke="#94a3b8" />
                <YAxis type="category" dataKey="category" width={90} tick={{ fontSize: 11 }} stroke="#94a3b8" />
                <Tooltip
                  contentStyle={{
                    borderRadius: 8,
                    border: '1px solid #334155',
                    backgroundColor: '#0f172a',
                    color: '#f8fafc',
                    fontSize: 12,
                  }}
                />
                <Bar dataKey="revenue" fill="#4f46e5" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </SectionCard>
      </div>

      {/* Top Products */}
      <SectionCard
        title="Top Performing Products"
        subtitle="Ranked by historical revenue"
        action={
          <Link to="/products" className="text-xs font-medium text-indigo-600 dark:text-indigo-400 hover:underline">
            View Product Intelligence →
          </Link>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
              <tr>
                <th className="pb-2.5 pr-4 font-medium">SKU</th>
                <th className="pb-2.5 pr-4 font-medium">Product</th>
                <th className="pb-2.5 pr-4 font-medium">Category</th>
                <th className="pb-2.5 pr-4 font-medium text-right">Units Sold</th>
                <th className="pb-2.5 font-medium text-right">Revenue</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {data.top_products.map((p) => (
                <tr key={p.sku_id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                  <td className="py-2.5 pr-4 font-mono text-[11px] text-slate-600 dark:text-slate-300">{p.sku_id}</td>
                  <td className="py-2.5 pr-4 font-medium text-slate-900 dark:text-white">{p.product_name}</td>
                  <td className="py-2.5 pr-4 text-slate-600 dark:text-slate-400">{p.category}</td>
                  <td className="py-2.5 pr-4 text-right text-slate-700 dark:text-slate-300">{formatNumber(p.units)}</td>
                  <td className="py-2.5 text-right font-semibold text-slate-900 dark:text-white">
                    {formatCurrency(p.revenue, currency)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionCard>

      {/* Plain-Language Retailer Intelligence */}
      {data.retailer_insights && data.retailer_insights.length > 0 && (
        <SectionCard
          title="Automatic Sales Highlights"
          subtitle="Plain-language summary calculated strictly from your uploaded records"
        >
          <ul className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs text-slate-700 dark:text-slate-300">
            {data.retailer_insights.map((ins, idx) => (
              <li key={idx} className="rounded-lg bg-slate-50 dark:bg-slate-800/60 px-3 py-2">
                {ins}
              </li>
            ))}
          </ul>
          <div className="mt-4 grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
            <div>
              <p className="font-semibold text-slate-800 dark:text-slate-200 mb-1.5">Best-Selling by Quantity</p>
              {(data.top_products_by_qty || []).slice(0, 5).map((p) => (
                <div key={p.sku_id} className="flex justify-between py-1 border-b border-slate-100 dark:border-slate-800">
                  <span className="truncate pr-2">{p.product_name}</span>
                  <span className="font-medium shrink-0">{formatNumber(p.units)} units</span>
                </div>
              ))}
            </div>
            <div>
              <p className="font-semibold text-emerald-700 dark:text-emerald-400 mb-1.5">Rising Sales Trend</p>
              {(data.rising_products || []).length === 0 ? (
                <p className="text-slate-500">Not enough multi-week history yet.</p>
              ) : (
                (data.rising_products || []).map((p) => (
                  <div key={p.sku_id} className="flex justify-between py-1 border-b border-slate-100 dark:border-slate-800">
                    <span className="truncate pr-2">{p.product_name}</span>
                    <span className="font-semibold text-emerald-600">+{p.change_pct}%</span>
                  </div>
                ))
              )}
            </div>
            <div>
              <p className="font-semibold text-amber-700 dark:text-amber-400 mb-1.5">Slow-Moving / Declining</p>
              {(data.slow_moving_products || []).length === 0 ? (
                <p className="text-slate-500">Requires 14+ days of sales to identify slow movers.</p>
              ) : (
                (data.slow_moving_products || []).slice(0, 5).map((p) => (
                  <div key={p.sku_id} className="flex justify-between py-1 border-b border-slate-100 dark:border-slate-800">
                    <span className="truncate pr-2">{p.product_name}</span>
                    <span className="text-slate-500 shrink-0">{formatNumber(p.units)} units</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </SectionCard>
      )}
    </div>
  );
};
