import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChevronLeft, ChevronRight, Plus, Trash2 } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { apiRequest } from '../lib/api';
import {
  AlertBanner,
  Badge,
  Button,
  LoadingState,
  SectionCard,
  WorkloadBadge,
} from '../components/common/UI';

interface DayCell {
  date: string;
  day: number;
  dow: number;
  source: string;
  expected_units: number | null;
  demand_index: number | null;
  workload: string;
  events: { id: number; title: string; event_type: string; is_store_closed: boolean }[];
  reasons: string[];
}

interface MonthData {
  year: number;
  month: number;
  month_name: string;
  first_weekday: number;
  overall_daily_avg_units: number;
  days: DayCell[];
}

interface PatternsData {
  has_data: boolean;
  weekday_index: { day: string; avg_units: number; demand_index: number; workload: string; days_observed: number }[];
  week_of_month_index: { label: string; avg_units: number; demand_index: number; workload: string }[];
  weekend_vs_weekday: { weekend_avg_units: number | null; weekday_avg_units: number | null; note: string } | null;
  note: string;
}

const BAND_COLORS: Record<string, string> = {
  low: 'bg-emerald-50 border-emerald-200 text-emerald-900 dark:bg-emerald-500/15 dark:border-emerald-500/40 dark:text-emerald-200',
  moderate: 'bg-amber-50 border-amber-200 text-amber-900 dark:bg-amber-500/15 dark:border-amber-500/40 dark:text-amber-200',
  high: 'bg-rose-50 border-rose-200 text-rose-900 dark:bg-rose-500/15 dark:border-rose-500/40 dark:text-rose-200',
  closed: 'bg-slate-200 border-slate-300 text-slate-600 dark:bg-slate-800 dark:border-slate-700 dark:text-slate-400',
  unknown: 'bg-white border-slate-200 text-slate-500 dark:bg-slate-900 dark:border-slate-800 dark:text-slate-400',
};

const HEX_BY_BAND: Record<string, string> = {
  low: '#10b981',
  moderate: '#f59e0b',
  high: '#ef4444',
};

export const CalendarIntelligencePage: React.FC = () => {
  const { user } = useAuth();
  const isOwner = user?.role === 'OWNER';

  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [monthData, setMonthData] = useState<MonthData | null>(null);
  const [patterns, setPatterns] = useState<PatternsData | null>(null);
  const [selectedDay, setSelectedDay] = useState<DayCell | null>(null);
  const [loading, setLoading] = useState(true);

  const [evDate, setEvDate] = useState('');
  const [evTitle, setEvTitle] = useState('');
  const [evType, setEvType] = useState<'holiday' | 'festival' | 'promotion' | 'closure' | 'custom'>('festival');
  const [evClosed, setEvClosed] = useState(false);
  const [eventsList, setEventsList] = useState<{ id: number; event_date: string; title: string; event_type: string; is_store_closed: boolean }[]>([]);

  const loadAll = async (y = year, m = month) => {
    setLoading(true);
    try {
      const [md, pt, ev] = await Promise.all([
        apiRequest<MonthData>(`/calendar/month?year=${y}&month=${m}`),
        apiRequest<PatternsData>('/calendar/patterns'),
        apiRequest<typeof eventsList>('/calendar/events'),
      ]);
      setMonthData(md);
      setPatterns(pt);
      setEventsList(ev);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll(year, month);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const shiftMonth = (delta: number) => {
    let nm = month + delta;
    let ny = year;
    if (nm < 1) {
      nm = 12;
      ny -= 1;
    } else if (nm > 12) {
      nm = 1;
      ny += 1;
    }
    setYear(ny);
    setMonth(nm);
    setSelectedDay(null);
    loadAll(ny, nm);
  };

  const handleAddEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!evDate || !evTitle.trim()) return;
    await apiRequest('/calendar/events', {
      method: 'POST',
      body: JSON.stringify({
        event_date: evDate,
        title: evTitle,
        event_type: evType,
        is_store_closed: evClosed || evType === 'closure',
      }),
    });
    setEvTitle('');
    setEvClosed(false);
    await loadAll(year, month);
  };

  const handleDeleteEvent = async (id: number) => {
    await apiRequest(`/calendar/events/${id}`, { method: 'DELETE' });
    await loadAll(year, month);
  };

  if (loading && !monthData) return <LoadingState message="Learning calendar demand patterns..." />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button size="sm" variant="secondary" onClick={() => shiftMonth(-1)}>
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <h2 className="text-lg font-bold text-slate-900 dark:text-white min-w-[160px] text-center">
            {monthData?.month_name} {year}
          </h2>
          <Button size="sm" variant="secondary" onClick={() => shiftMonth(1)}>
            <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Badge variant="success">Green: Low</Badge>
          <Badge variant="warning">Amber: Moderate</Badge>
          <Badge variant="danger">Red: High</Badge>
          <Badge>Gray: Closed</Badge>
        </div>
      </div>

      {/* Interactive Monthly Grid */}
      <SectionCard
        title="Demand Workload Calendar"
        subtitle="Click any day to inspect the reason for its classification. Patterns are learned from actual sales — never assumed."
      >
        <div className="grid grid-cols-7 gap-1.5 text-center text-[11px] font-medium text-slate-500 mb-2">
          {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => (
            <div key={d}>{d}</div>
          ))}
        </div>
        <div className="grid grid-cols-7 gap-1.5">
          {monthData &&
            Array.from({ length: monthData.first_weekday }).map((_, i) => (
              <div key={`pad-${i}`} className="h-20 sm:h-24" />
            ))}
          {monthData?.days.map((d) => (
            <button
              key={d.date}
              onClick={() => setSelectedDay(d)}
              className={`flex h-20 sm:h-24 flex-col items-start justify-between rounded-lg border p-2 text-left transition hover:ring-2 hover:ring-indigo-400 ${
                BAND_COLORS[d.workload] || BAND_COLORS.unknown
              } ${selectedDay?.date === d.date ? 'ring-2 ring-indigo-600' : ''}`}
            >
              <span className="text-xs font-bold">{d.day}</span>
              <div className="w-full space-y-0.5">
                {d.expected_units !== null && d.workload !== 'closed' && (
                  <p className="text-[10px] sm:text-[11px] font-medium truncate">
                    {d.expected_units} units
                  </p>
                )}
                {d.events.length > 0 && (
                  <p className="truncate text-[9px] sm:text-[10px] font-semibold opacity-90">
                    {d.events[0].title}
                  </p>
                )}
              </div>
            </button>
          ))}
        </div>

        {selectedDay && (
          <div className="mt-4 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/60 p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
              <strong className="text-sm text-slate-900 dark:text-white">{selectedDay.date}</strong>
              <WorkloadBadge band={selectedDay.workload} />
            </div>
            <ul className="list-disc list-inside space-y-1 text-slate-700 dark:text-slate-300">
              {selectedDay.reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </div>
        )}
      </SectionCard>

      {/* Learned Patterns Charts */}
      {patterns?.has_data && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <SectionCard title="Weekday Demand Index" subtitle={patterns.note}>
            <div className="h-60">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={patterns.weekday_index}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                  <XAxis dataKey="day" tick={{ fontSize: 11 }} tickFormatter={(v) => v.slice(0, 3)} stroke="#94a3b8" />
                  <YAxis tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <Tooltip />
                  <Bar dataKey="demand_index" radius={[4, 4, 0, 0]} name="Demand Index">
                    {patterns.weekday_index.map((entry, idx) => (
                      <Cell key={idx} fill={HEX_BY_BAND[entry.workload] || '#6366f1'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </SectionCard>

          <SectionCard title="Week-of-Month Pattern" subtitle="First week vs middle vs last week of month">
            <div className="h-60">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={patterns.week_of_month_index}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                  <XAxis dataKey="label" tick={{ fontSize: 10 }} stroke="#94a3b8" />
                  <YAxis tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <Tooltip />
                  <Bar dataKey="demand_index" radius={[4, 4, 0, 0]} fill="#4f46e5" name="Demand Index" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </SectionCard>
        </div>
      )}

      {/* Event Management */}
      <SectionCard title="Custom Events, Holidays & Store Closures" subtitle="Manual events inform calendar classifications and closure forecasts">
        {isOwner ? (
          <form onSubmit={handleAddEvent} className="mb-4 flex flex-wrap items-end gap-3 text-xs">
            <div>
              <label className="block mb-1 text-slate-500">Date</label>
              <input
                type="date"
                required
                value={evDate}
                onChange={(e) => setEvDate(e.target.value)}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5"
              />
            </div>
            <div className="flex-1 min-w-[160px]">
              <label className="block mb-1 text-slate-500">Title</label>
              <input
                type="text"
                required
                value={evTitle}
                onChange={(e) => setEvTitle(e.target.value)}
                placeholder="e.g. Local Festival / Store Closure"
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label className="block mb-1 text-slate-500">Type</label>
              <select
                value={evType}
                onChange={(e) => setEvType(e.target.value as typeof evType)}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5"
              >
                <option value="holiday">Holiday</option>
                <option value="festival">Festival</option>
                <option value="promotion">Promotion</option>
                <option value="closure">Store Closure</option>
                <option value="custom">Custom</option>
              </select>
            </div>
            <label className="flex items-center gap-1.5 pb-2">
              <input type="checkbox" checked={evClosed} onChange={(e) => setEvClosed(e.target.checked)} />
              Store Closed
            </label>
            <Button size="sm" type="submit">
              <Plus className="h-3.5 w-3.5" />
              Add Event
            </Button>
          </form>
        ) : (
          <div className="mb-3">
            <AlertBanner variant="info">Only the store Owner can create or remove calendar events.</AlertBanner>
          </div>
        )}

        {eventsList.length === 0 ? (
          <p className="text-xs text-slate-500">No custom events or closures recorded yet.</p>
        ) : (
          <div className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
            {eventsList.map((ev) => (
              <div key={ev.id} className="flex items-center justify-between py-2">
                <div className="flex items-center gap-3">
                  <span className="font-mono text-slate-500">{ev.event_date}</span>
                  <span className="font-medium text-slate-900 dark:text-white">{ev.title}</span>
                  <Badge variant={ev.is_store_closed ? 'danger' : 'indigo'}>{ev.event_type}</Badge>
                </div>
                {isOwner && (
                  <button
                    onClick={() => handleDeleteEvent(ev.id)}
                    className="text-rose-500 hover:text-rose-700"
                    title="Delete event"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </SectionCard>
    </div>
  );
};
