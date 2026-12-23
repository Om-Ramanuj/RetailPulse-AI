import React, { useEffect, useState } from 'react';
import {
  Line,
  LineChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Package, Search, X } from 'lucide-react';
import { apiRequest, formatCurrency, formatNumber } from '../lib/api';
import type { ProductIntelligenceItem } from '../types';
import {
  AlertBanner,
  Badge,
  Button,
  EmptyState,
  LoadingState,
  ReliabilityBadge,
  SectionCard,
} from '../components/common/UI';

interface ProductsResponse {
  currency?: string;
  currency_confirmed?: boolean;
  currency_warning?: string | null;
  items: ProductIntelligenceItem[];
  total: number;
  page: number;
  page_size: number;
  weights: Record<string, number>;
  note: string;
}

interface ProductDetailResponse {
  currency?: string;
  currency_warning?: string | null;
  summary: ProductIntelligenceItem;
  history: { date: string; units: number; revenue: number }[];
  forecasts: { date: string; horizon: string; predicted_qty: number; lower_bound: number; upper_bound: number; reliability_status: string }[];
  weights: Record<string, number>;
}

const COMP_LABELS: Record<string, string> = {
  demand_momentum: 'Demand Momentum (25%)',
  seasonal_strength: 'Calendar / Seasonal Strength (20%)',
  demand_consistency: 'Demand Consistency (15%)',
  promotion_response: 'Promotion Response (15%)',
  sales_growth: 'Sales Growth (15%)',
  forecast_reliability: 'Forecast Reliability (10%)',
};

export const ProductIntelligencePage: React.FC = () => {
  const [data, setData] = useState<ProductsResponse | null>(null);
  const [categories, setCategories] = useState<{ category: string; revenue: number; units: number; skus: number; share_pct: number }[]>([]);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('ALL');
  const [sortBy, setSortBy] = useState('total_revenue');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [detail, setDetail] = useState<ProductDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const load = async (p = page, cat = category, q = search, sb = sortBy) => {
    setLoading(true);
    try {
      const params = new URLSearchParams({
        page: String(p),
        page_size: '25',
        sort_by: sb,
      });
      if (cat && cat !== 'ALL') params.set('category', cat);
      if (q.trim()) params.set('search', q.trim());
      const [prodRes, catRes] = await Promise.all([
        apiRequest<ProductsResponse>(`/analytics/products?${params.toString()}`),
        apiRequest<typeof categories>('/analytics/categories'),
      ]);
      setData(prodRes);
      setCategories(catRes);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(1, category, search, sortBy);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openDetail = async (skuId: string) => {
    setDetailLoading(true);
    try {
      const res = await apiRequest<ProductDetailResponse>(`/analytics/products/${encodeURIComponent(skuId)}`);
      setDetail(res);
    } finally {
      setDetailLoading(false);
    }
  };

  if (loading && !data) return <LoadingState message="Analyzing SKU performance..." />;
  if (!data || (data.total === 0 && !search && category === 'ALL')) {
    return (
      <EmptyState
        icon={<Package className="h-6 w-6" />}
        title="No Products Available"
        description="Approve a sales dataset in Data Management to view SKU intelligence scores, demand consistency, and trends."
      />
    );
  }

  return (
    <div className="space-y-6">
      <AlertBanner variant="info" title="Transparent Scoring Methodology">
        {data.note}
      </AlertBanner>

      {/* Category Comparison */}
      {categories.length > 0 && (
        <SectionCard title="Category Comparison" subtitle="Historical share of positive sales revenue">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {categories.slice(0, 8).map((c) => (
              <button
                key={c.category}
                onClick={() => {
                  setCategory(c.category);
                  setPage(1);
                  load(1, c.category, search, sortBy);
                }}
                className={`rounded-lg border p-3.5 text-left transition ${
                  category === c.category
                    ? 'border-indigo-500 bg-indigo-50/70 dark:bg-indigo-500/10'
                    : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="truncate text-xs font-semibold text-slate-900 dark:text-white">{c.category}</span>
                  <Badge variant="indigo">{c.share_pct}%</Badge>
                </div>
                <p className="mt-1.5 text-sm font-bold text-slate-900 dark:text-white">{formatCurrency(c.revenue)}</p>
                <p className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
                  {formatNumber(c.units)} units · {c.skus} SKUs
                </p>
              </button>
            ))}
          </div>
        </SectionCard>
      )}

      {/* SKU Table */}
      <SectionCard
        title="SKU Intelligence Directory"
        subtitle={`${data.total} product(s) matching current filters`}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                placeholder="Search SKU or name..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    setPage(1);
                    load(1, category, search, sortBy);
                  }
                }}
                className="w-48 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 pl-8 pr-3 py-1.5 text-xs text-slate-800 dark:text-slate-200"
              />
            </div>
            <select
              value={category}
              onChange={(e) => {
                setCategory(e.target.value);
                setPage(1);
                load(1, e.target.value, search, sortBy);
              }}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs"
            >
              <option value="ALL">All Categories</option>
              {categories.map((c) => (
                <option key={c.category} value={c.category}>{c.category}</option>
              ))}
            </select>
            <select
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value);
                load(1, category, search, e.target.value);
              }}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs"
            >
              <option value="total_revenue">Sort: Revenue</option>
              <option value="intelligence_score">Sort: Intelligence Score</option>
              <option value="total_units">Sort: Units Sold</option>
              <option value="growth_pct">Sort: Growth %</option>
              <option value="active_days">Sort: Active Days</option>
            </select>
            <Button size="sm" variant="secondary" onClick={() => load(1, category, search, sortBy)}>
              Filter
            </Button>
          </div>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
              <tr>
                <th className="pb-2.5 pr-3 font-medium">Rank</th>
                <th className="pb-2.5 pr-3 font-medium">SKU</th>
                <th className="pb-2.5 pr-3 font-medium">Product</th>
                <th className="pb-2.5 pr-3 font-medium">Category</th>
                <th className="pb-2.5 pr-3 font-medium text-right">Score</th>
                <th className="pb-2.5 pr-3 font-medium text-right">Growth</th>
                <th className="pb-2.5 pr-3 font-medium text-right">Units</th>
                <th className="pb-2.5 pr-3 font-medium text-right">Revenue</th>
                <th className="pb-2.5 pr-3 font-medium">Reliability</th>
                <th className="pb-2.5 font-medium">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {data.items.map((p) => (
                <tr key={p.sku_id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                  <td className="py-2.5 pr-3 text-slate-500">#{p.rank}</td>
                  <td className="py-2.5 pr-3 font-mono text-[11px]">{p.sku_id}</td>
                  <td className="py-2.5 pr-3 font-medium text-slate-900 dark:text-white">{p.product_name}</td>
                  <td className="py-2.5 pr-3 text-slate-500 dark:text-slate-400">{p.category}</td>
                  <td className="py-2.5 pr-3 text-right">
                    {p.intelligence_score !== null ? (
                      <span className="inline-flex items-center gap-1.5">
                        <strong className="text-slate-900 dark:text-white">{p.intelligence_score}</strong>
                        <Badge
                          variant={
                            p.score_status === 'Strong' ? 'success' : p.score_status === 'Steady' ? 'warning' : 'danger'
                          }
                        >
                          {p.score_status}
                        </Badge>
                      </span>
                    ) : (
                      <Badge>Insufficient History</Badge>
                    )}
                  </td>
                  <td className="py-2.5 pr-3 text-right">
                    {p.growth_pct !== null ? (
                      <span className={p.growth_pct >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}>
                        {p.growth_pct > 0 ? `+${p.growth_pct}%` : `${p.growth_pct}%`}
                      </span>
                    ) : (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                  <td className="py-2.5 pr-3 text-right">{formatNumber(p.total_units)}</td>
                  <td className="py-2.5 pr-3 text-right font-medium">{formatCurrency(p.total_revenue, data.currency || 'UNKNOWN')}</td>
                  <td className="py-2.5 pr-3">
                    {p.forecast_reliability === 'not_forecasted' ? (
                      <Badge>Not Forecasted</Badge>
                    ) : (
                      <ReliabilityBadge status={p.forecast_reliability} />
                    )}
                  </td>
                  <td className="py-2.5">
                    <button
                      onClick={() => openDetail(p.sku_id)}
                      className="text-indigo-600 dark:text-indigo-400 hover:underline font-medium"
                    >
                      Inspect
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {data.total > data.page_size && (
          <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
            <span>
              Page {page} of {Math.ceil(data.total / data.page_size)}
            </span>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="secondary"
                disabled={page <= 1}
                onClick={() => {
                  setPage(page - 1);
                  load(page - 1, category, search, sortBy);
                }}
              >
                Previous
              </Button>
              <Button
                size="sm"
                variant="secondary"
                disabled={page * data.page_size >= data.total}
                onClick={() => {
                  setPage(page + 1);
                  load(page + 1, category, search, sortBy);
                }}
              >
                Next
              </Button>
            </div>
          </div>
        )}
      </SectionCard>

      {/* SKU Detail Modal */}
      {(detail || detailLoading) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-6 shadow-2xl">
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 dark:border-slate-800 pb-4">
              <div>
                <p className="font-mono text-xs text-indigo-600 dark:text-indigo-400">
                  {detail?.summary.sku_id || 'Loading...'}
                </p>
                <h2 className="text-lg font-bold text-slate-900 dark:text-white">
                  {detail?.summary.product_name}
                </h2>
                <p className="text-xs text-slate-500">{detail?.summary.category}</p>
              </div>
              <button
                onClick={() => setDetail(null)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {detailLoading && !detail ? (
              <LoadingState message="Loading SKU breakdown..." />
            ) : detail ? (
              <div className="mt-5 space-y-5">
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-800 p-3">
                    <p className="text-slate-500">Intelligence Score</p>
                    <p className="mt-1 text-lg font-bold text-slate-900 dark:text-white">
                      {detail.summary.intelligence_score ?? 'N/A'}
                    </p>
                  </div>
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-800 p-3">
                    <p className="text-slate-500">Active Days</p>
                    <p className="mt-1 text-lg font-bold">{detail.summary.active_days}</p>
                  </div>
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-800 p-3">
                    <p className="text-slate-500">Avg Price</p>
                    <p className="mt-1 text-lg font-bold">{formatCurrency(detail.summary.avg_unit_price, detail.currency || data?.currency || 'UNKNOWN')}</p>
                  </div>
                  <div className="rounded-lg bg-slate-50 dark:bg-slate-800 p-3">
                    <p className="text-slate-500">Demand CV</p>
                    <p className="mt-1 text-lg font-bold">{detail.summary.consistency_cv ?? '—'}</p>
                  </div>
                </div>

                {/* Component Breakdown */}
                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
                    Score Component Breakdown
                  </h4>
                  {Object.keys(detail.summary.components).length === 0 ? (
                    <AlertBanner variant="warning">
                      Insufficient history to compute a reliable Product Intelligence Score.
                    </AlertBanner>
                  ) : (
                    <div className="space-y-2">
                      {Object.entries(detail.summary.components).map(([k, val]) => (
                        <div key={k} className="flex items-center gap-3 text-xs">
                          <span className="w-56 shrink-0 text-slate-600 dark:text-slate-300">
                            {COMP_LABELS[k] || k}
                          </span>
                          <div className="flex-1 h-2 rounded-full bg-slate-200 dark:bg-slate-700 overflow-hidden">
                            <div
                              className="h-full rounded-full bg-indigo-600 dark:bg-indigo-400"
                              style={{ width: `${val}%` }}
                            />
                          </div>
                          <span className="w-10 text-right font-semibold">{val}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {detail.summary.missing_components.length > 0 && (
                    <p className="mt-2 text-[11px] text-slate-500 dark:text-slate-400">
                      Re-normalized / unavailable components: {detail.summary.missing_components.join(', ')}.
                    </p>
                  )}
                </div>

                {/* Historical Units Chart */}
                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
                    Historical Daily Units
                  </h4>
                  <div className="h-52 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={detail.history}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                        <XAxis dataKey="date" tick={{ fontSize: 10 }} minTickGap={20} stroke="#94a3b8" />
                        <YAxis tick={{ fontSize: 10 }} stroke="#94a3b8" />
                        <Tooltip />
                        <Line type="monotone" dataKey="units" stroke="#4f46e5" strokeWidth={2} dot={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
};
