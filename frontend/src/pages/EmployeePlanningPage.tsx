import React, { useEffect, useState } from 'react';
import { Plus, Trash2, Users } from 'lucide-react';
import { apiRequest, formatNumber } from '../lib/api';
import {
  AlertBanner,
  Badge,
  Button,
  EmptyState,
  LoadingState,
  SectionCard,
  WorkloadBadge,
} from '../components/common/UI';

interface WorkloadResponse {
  has_data: boolean;
  has_timestamps: boolean;
  metric_label: string;
  overall_avg_transactions?: number;
  weekday_guidance: {
    dow: number;
    day: string;
    avg_transactions: number;
    avg_units: number;
    workload_index: number;
    band: string;
    guidance: string;
    days_observed: number;
  }[];
  hourly_heatmap: {
    dow: number;
    day: string;
    hour: number;
    avg_transactions: number;
    intensity: number;
    band: string;
  }[];
  upcoming_peaks: {
    date: string;
    day: string;
    predicted_units: number;
    workload_index: number;
    band: string;
    reliability_status: string;
  }[];
  notes: string[];
}

interface ShiftItem {
  id: number;
  employee_name: string;
  role_title: string;
  shift_date: string;
  start_hour: number;
  end_hour: number;
  status: string;
  notes: string;
}

export const EmployeePlanningPage: React.FC = () => {
  const [workload, setWorkload] = useState<WorkloadResponse | null>(null);
  const [shifts, setShifts] = useState<ShiftItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [empName, setEmpName] = useState('');
  const [roleTitle, setRoleTitle] = useState('Sales Associate');
  const [shiftDate, setShiftDate] = useState('');
  const [startHour, setStartHour] = useState(9);
  const [endHour, setEndHour] = useState(17);
  const [status, setStatus] = useState<'available' | 'scheduled' | 'holiday' | 'unavailable'>('available');

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      const [wl, sh] = await Promise.all([
        apiRequest<WorkloadResponse>('/planning/workload'),
        apiRequest<ShiftItem[]>('/planning/shifts'),
      ]);
      setWorkload(wl);
      setShifts(sh);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load employee planning.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleAddShift = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest('/planning/shifts', {
      method: 'POST',
      body: JSON.stringify({
        employee_name: empName,
        role_title: roleTitle,
        shift_date: shiftDate,
        start_hour: Number(startHour),
        end_hour: Number(endHour),
        status,
      }),
    });
    setEmpName('');
    await load();
  };

  const handleDeleteShift = async (id: number) => {
    await apiRequest(`/planning/shifts/${id}`, { method: 'DELETE' });
    await load();
  };

  if (loading) return <LoadingState message="Loading workload guidance..." />;
  if (error) return <AlertBanner variant="error" title="Access / Load Error">{error}</AlertBanner>;
  if (!workload || !workload.has_data) {
    return (
      <EmptyState
        icon={<Users className="h-6 w-6" />}
        title="No Sales History for Workload Guidance"
        description="Approve a sales dataset in Data Management to identify busy/quiet days and manage shift availability."
      />
    );
  }

  const hours = Array.from(new Set(workload.hourly_heatmap.map((h) => h.hour))).sort((a, b) => a - b);
  const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
  const heatLookup = new Map<string, WorkloadResponse['hourly_heatmap'][number]>();
  for (const cell of workload.hourly_heatmap) {
    heatLookup.set(`${cell.day}-${cell.hour}`, cell);
  }

  return (
    <div className="space-y-6">
      {workload.notes.map((n, i) => (
        <AlertBanner key={i} variant="info">{n}</AlertBanner>
      ))}

      {/* Weekday Guidance */}
      <SectionCard
        title={`Weekday Workload Guidance (${workload.metric_label})`}
        subtitle="Relative busyness vs store average (1.00× = typical day). No arbitrary headcount invented."
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
              <tr>
                <th className="pb-2 pr-3">Day</th>
                <th className="pb-2 pr-3 text-right">Avg Txns (Proxy)</th>
                <th className="pb-2 pr-3 text-right">Avg Units</th>
                <th className="pb-2 pr-3 text-right">Index</th>
                <th className="pb-2 pr-3">Workload</th>
                <th className="pb-2">Guidance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {workload.weekday_guidance.map((w) => (
                <tr key={w.dow}>
                  <td className="py-2.5 pr-3 font-medium text-slate-900 dark:text-white">{w.day}</td>
                  <td className="py-2.5 pr-3 text-right">{formatNumber(w.avg_transactions, 1)}</td>
                  <td className="py-2.5 pr-3 text-right">{formatNumber(w.avg_units, 1)}</td>
                  <td className="py-2.5 pr-3 text-right font-mono">{w.workload_index.toFixed(2)}×</td>
                  <td className="py-2.5 pr-3"><WorkloadBadge band={w.band} /></td>
                  <td className="py-2.5 text-slate-600 dark:text-slate-300">{w.guidance}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionCard>

      {/* Hourly Heatmap (if timestamps exist) */}
      {workload.has_timestamps && hours.length > 0 && (
        <SectionCard title="Hourly Workload Heatmap" subtitle="Intensity based on average hourly transaction traffic proxy">
          <div className="overflow-x-auto">
            <table className="text-[10px] border-separate border-spacing-1">
              <thead>
                <tr>
                  <th className="text-left pr-2 text-slate-500">Day</th>
                  {hours.map((h) => (
                    <th key={h} className="px-1.5 text-slate-500 font-normal">
                      {String(h).padStart(2, '0')}h
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {days.map((d) => (
                  <tr key={d}>
                    <td className="pr-2 font-medium text-slate-700 dark:text-slate-300 whitespace-nowrap">
                      {d.slice(0, 3)}
                    </td>
                    {hours.map((h) => {
                      const c = heatLookup.get(`${d}-${h}`);
                      const bg = !c
                        ? 'bg-slate-100 dark:bg-slate-800'
                        : c.band === 'high'
                          ? 'bg-rose-500 text-white'
                          : c.band === 'moderate'
                            ? 'bg-amber-400 text-slate-900'
                            : 'bg-emerald-300/80 text-slate-900';
                      return (
                        <td
                          key={h}
                          title={c ? `${d} ${h}:00 — ${c.avg_transactions} avg txns` : 'No sales recorded'}
                          className={`h-7 w-9 rounded text-center font-mono ${bg}`}
                        >
                          {c ? c.avg_transactions.toFixed(0) : ''}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionCard>
      )}

      {/* Upcoming Predicted Peak Days */}
      {workload.upcoming_peaks.length > 0 && (
        <SectionCard title="Upcoming 14-Day Predicted Workload" subtitle="Derived from latest aggregate daily forecast">
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5 text-xs">
            {workload.upcoming_peaks.map((p) => (
              <div
                key={p.date}
                className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 flex flex-col justify-between gap-2"
              >
                <div>
                  <p className="font-semibold text-slate-900 dark:text-white">{p.date.slice(5)}</p>
                  <p className="text-[11px] text-slate-500">{p.day.slice(0, 3)}</p>
                </div>
                <p className="text-sm font-bold">{formatNumber(p.predicted_units, 0)} u</p>
                <WorkloadBadge band={p.band} />
              </div>
            ))}
          </div>
        </SectionCard>
      )}

      {/* Shift Availability & Holiday Manager */}
      <SectionCard title="Employee Availability & Holidays" subtitle="Record shifts, availability, or planned time off">
        <form onSubmit={handleAddShift} className="mb-5 flex flex-wrap items-end gap-3 text-xs">
          <div>
            <label className="block mb-1 text-slate-500">Employee Name</label>
            <input
              type="text"
              required
              value={empName}
              onChange={(e) => setEmpName(e.target.value)}
              placeholder="e.g. Jordan Patel"
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5"
            />
          </div>
          <div>
            <label className="block mb-1 text-slate-500">Role</label>
            <input
              type="text"
              value={roleTitle}
              onChange={(e) => setRoleTitle(e.target.value)}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 w-36"
            />
          </div>
          <div>
            <label className="block mb-1 text-slate-500">Date</label>
            <input
              type="date"
              required
              value={shiftDate}
              onChange={(e) => setShiftDate(e.target.value)}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5"
            />
          </div>
          <div>
            <label className="block mb-1 text-slate-500">Start</label>
            <input
              type="number"
              min={0}
              max={23}
              value={startHour}
              onChange={(e) => setStartHour(Number(e.target.value))}
              className="w-16 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2 py-1.5"
            />
          </div>
          <div>
            <label className="block mb-1 text-slate-500">End</label>
            <input
              type="number"
              min={1}
              max={24}
              value={endHour}
              onChange={(e) => setEndHour(Number(e.target.value))}
              className="w-16 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2 py-1.5"
            />
          </div>
          <div>
            <label className="block mb-1 text-slate-500">Status</label>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value as typeof status)}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5"
            >
              <option value="available">Available</option>
              <option value="scheduled">Scheduled</option>
              <option value="holiday">Holiday</option>
              <option value="unavailable">Unavailable</option>
            </select>
          </div>
          <Button size="sm" type="submit">
            <Plus className="h-3.5 w-3.5" />
            Save
          </Button>
        </form>

        {shifts.length === 0 ? (
          <p className="text-xs text-slate-500">No shift entries recorded yet.</p>
        ) : (
          <div className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
            {shifts.map((s) => (
              <div key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <div className="flex items-center gap-3">
                  <span className="font-mono text-slate-500">{s.shift_date}</span>
                  <span className="font-medium text-slate-900 dark:text-white">{s.employee_name}</span>
                  <span className="text-slate-500">{s.role_title}</span>
                  <span className="font-mono text-slate-600 dark:text-slate-300">
                    {String(s.start_hour).padStart(2, '0')}:00–{String(s.end_hour).padStart(2, '0')}:00
                  </span>
                  <Badge
                    variant={
                      s.status === 'scheduled' ? 'indigo' : s.status === 'available' ? 'success' : 'warning'
                    }
                  >
                    {s.status}
                  </Badge>
                </div>
                <button
                  onClick={() => handleDeleteShift(s.id)}
                  className="text-rose-500 hover:text-rose-700"
                  title="Remove shift"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </SectionCard>
    </div>
  );
};
