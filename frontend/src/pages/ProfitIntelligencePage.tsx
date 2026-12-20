import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { DollarSign, Percent, Receipt, Upload, Wallet } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { apiRequest, formatCurrency } from '../lib/api';
import {
  AlertBanner,
  Badge,
  KpiCard,
  LoadingState,
  SectionCard,
} from '../components/common/UI';

interface ProfitResponse {
  profitability_available: boolean;
  currency: string;
  reason?: string;
  summary: {
    purchase_expenditure: number;
    total_sales_revenue: number;
    cost_matched_revenue: number;
    cogs: number;
    gross_profit: number;
    gross_margin_pct: number | null;
    matched_skus: number;
    unmatched_skus: number;
  } | null;
  products: {
    sku_id: string;
    product_name: string;
    category: string;
    net_units_sold: number;
    revenue: number;
    avg_unit_cost: number | null;
    cogs: number | null;
    gross_profit: number | null;
    gross_margin_pct: number | null;
    cost_matched: boolean;
  }[];
  categories: {
    category: string;
    revenue: number;
    cogs: number;
    gross_profit: number;
    gross_margin_pct: number | null;
    skus_matched: number;
  }[];
  top_revenue_products: { sku_id: string; product_name: string; category: string; revenue: number }[];
  top_profit_products: { sku_id: string; product_name: string; gross_profit: number; gross_margin_pct: number | null }[];
  notes: string[];
}

export const ProfitIntelligencePage: React.FC = () => {
  const { user } = useAuth();
  const isOwner = user?.role === 'OWNER';

  const [data, setData] = useState<ProfitResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [uploadMsg, setUploadMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [uploading, setUploading] = useState(false);

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await apiRequest<ProfitResponse>('/profit/summary');
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to access Profit Intelligence.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleUploadPurchases = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setUploadMsg(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await apiRequest<{ valid_rows: number; rejected_rows: number }>('/profit/purchases/upload', {
        method: 'POST',
        body: fd,
      });
      setUploadMsg({
        type: 'success',
        text: `Uploaded ${res.valid_rows} valid purchase-cost rows (${res.rejected_rows} rejected).`,
      });
      await load();
    } catch (err) {
      setUploadMsg({ type: 'error', text: err instanceof Error ? err.message : 'Upload failed.' });
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  if (loading) return <LoadingState message="Calculating cost of goods sold and gross margin..." />;
  if (error) return <AlertBanner variant="error" title="Restricted Access">{error}</AlertBanner>;
  if (!data) return null;

  return (
    <div className="space-y-6">
      {isOwner && (
        <SectionCard
          title="Supplier Purchase-Cost Upload"
          subtitle="Required fields: purchase_date, product_name, quantity_purchased, unit_cost (optional: sku_id, supplier_invoice, supplier_name)"
        >
          <div className="flex flex-wrap items-center gap-4">
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700 transition">
              <Upload className="h-4 w-4" />
              {uploading ? 'Uploading...' : 'Upload Purchase CSV / XLSX'}
              <input
                type="file"
                accept=".csv,.xlsx,.xls"
                onChange={handleUploadPurchases}
                disabled={uploading}
                className="hidden"
              />
            </label>
            <p className="text-xs text-slate-500">
              Only the Owner can upload purchase records. Finance users have read-only report access.
            </p>
          </div>
          {uploadMsg && (
            <div className="mt-3">
              <AlertBanner variant={uploadMsg.type === 'error' ? 'error' : 'success'}>
                {uploadMsg.text}
              </AlertBanner>
            </div>
          )}
        </SectionCard>
      )}

      {data.notes.map((n, i) => (
        <AlertBanner key={i} variant="info">{n}</AlertBanner>
      ))}

      {!data.profitability_available ? (
        <AlertBanner variant="warning" title="Profitability Currently Unavailable">
          {data.reason}
        </AlertBanner>
      ) : data.summary ? (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            <KpiCard
              title="Cost-Matched Revenue"
              value={formatCurrency(data.summary.cost_matched_revenue, data.currency)}
              subtitle={`${data.summary.matched_skus} matched / ${data.summary.unmatched_skus} unmatched SKUs`}
              icon={<DollarSign className="h-5 w-5" />}
              accent="indigo"
            />
            <KpiCard
              title="COGS"
              value={formatCurrency(data.summary.cogs, data.currency)}
              subtitle={`Purchase spend: ${formatCurrency(data.summary.purchase_expenditure, data.currency)}`}
              icon={<Receipt className="h-5 w-5" />}
              accent="amber"
            />
            <KpiCard
              title="Gross Profit"
              value={formatCurrency(data.summary.gross_profit, data.currency)}
              subtitle="NOT net profit (excludes operating expenses)"
              icon={<Wallet className="h-5 w-5" />}
              accent="emerald"
            />
            <KpiCard
              title="Gross Margin"
              value={data.summary.gross_margin_pct !== null ? `${data.summary.gross_margin_pct}%` : '—'}
              subtitle="Gross profit ÷ cost-matched revenue"
              icon={<Percent className="h-5 w-5" />}
              accent="indigo"
            />
          </div>

          {data.categories.length > 0 && (
            <SectionCard title="Category Gross Profit vs COGS" subtitle="Matched SKUs only">
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.categories}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                    <XAxis dataKey="category" tick={{ fontSize: 11 }} stroke="#94a3b8" />
                    <YAxis tick={{ fontSize: 11 }} stroke="#94a3b8" />
                    <Tooltip />
                    <Bar dataKey="cogs" fill="#f59e0b" name="COGS" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="gross_profit" fill="#10b981" name="Gross Profit" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </SectionCard>
          )}

          <SectionCard title="SKU Profitability Breakdown" subtitle="Unmatched SKUs clearly flagged instead of estimating costs">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                  <tr>
                    <th className="pb-2 pr-3">SKU</th>
                    <th className="pb-2 pr-3">Product</th>
                    <th className="pb-2 pr-3 text-right">Revenue</th>
                    <th className="pb-2 pr-3 text-right">Avg Unit Cost</th>
                    <th className="pb-2 pr-3 text-right">COGS</th>
                    <th className="pb-2 pr-3 text-right">Gross Profit</th>
                    <th className="pb-2 pr-3 text-right">Margin</th>
                    <th className="pb-2">Cost Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {data.products.map((p) => (
                    <tr key={p.sku_id}>
                      <td className="py-2 pr-3 font-mono text-[11px]">{p.sku_id}</td>
                      <td className="py-2 pr-3 font-medium text-slate-900 dark:text-white">{p.product_name}</td>
                      <td className="py-2 pr-3 text-right">{formatCurrency(p.revenue, data.currency)}</td>
                      <td className="py-2 pr-3 text-right">{p.avg_unit_cost !== null ? formatCurrency(p.avg_unit_cost, data.currency) : '—'}</td>
                      <td className="py-2 pr-3 text-right">{p.cogs !== null ? formatCurrency(p.cogs, data.currency) : '—'}</td>
                      <td className="py-2 pr-3 text-right font-semibold">{p.gross_profit !== null ? formatCurrency(p.gross_profit, data.currency) : '—'}</td>
                      <td className="py-2 pr-3 text-right">{p.gross_margin_pct !== null ? `${p.gross_margin_pct}%` : '—'}</td>
                      <td className="py-2">
                        <Badge variant={p.cost_matched ? 'success' : 'warning'}>
                          {p.cost_matched ? 'Matched' : 'Missing Cost'}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </SectionCard>
        </>
      ) : null}
    </div>
  );
};
