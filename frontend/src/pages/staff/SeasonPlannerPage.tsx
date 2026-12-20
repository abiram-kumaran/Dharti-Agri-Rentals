import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CalendarRange, AlertTriangle, Layers } from 'lucide-react'
import { apiJson } from '@/lib/api-client'

interface WeekRow {
  week: string
  week_start: string
  week_end: string
  demand_hours: string
  booked_hours: string
  capacity_hours: string
  service_downtime_hours: string
  operator_leave_hours: string
  gap_hours: string
  utilization_pct: string
  status: 'SHORTAGE' | 'TIGHT' | 'SURPLUS'
  active_windows: string[]
  fleet_count: number
  operator_count: number
}

interface CapacityResp {
  from: string
  to: string
  machine_type: string
  is_placeholder_forecast: boolean
  assumptions_note: string
  weeks: WeekRow[]
}

interface BatchingResp {
  count: number
  read_only: boolean
  suggestions: Array<{
    village: string
    service_name: string
    day: string
    booking_count: number
    total_acres: string
    tokens: number[]
    suggestion: string
  }>
}

const STATUS_STYLE: Record<string, string> = {
  SHORTAGE: 'bg-red-100 text-red-800 border-red-200',
  TIGHT: 'bg-amber-100 text-amber-800 border-amber-200',
  SURPLUS: 'bg-emerald-100 text-emerald-800 border-emerald-200',
}

export default function SeasonPlannerPage() {
  const [machineType, setMachineType] = useState('')
  const capacity = useQuery({
    queryKey: ['planning-capacity', machineType],
    queryFn: () =>
      apiJson<CapacityResp>(
        `/api/v1/planning/capacity${machineType ? `?machine_type=${encodeURIComponent(machineType)}` : ''}`
      ),
  })
  const batching = useQuery({
    queryKey: ['planning-batching'],
    queryFn: () => apiJson<BatchingResp>('/api/v1/planning/batching'),
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-serif text-3xl text-primary flex items-center gap-2">
            <CalendarRange size={26} />
            Season <span className="italic">Planner</span>
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Forward machine-hour demand vs fleet capacity and read-only village
            batching suggestions.
          </p>
        </div>
        <select
          value={machineType}
          onChange={(e) => setMachineType(e.target.value)}
          className="rounded-lg border bg-white px-3 py-2 text-sm"
          aria-label="Filter by machine type"
        >
          <option value="">All machine types</option>
          <option value="TRACTOR">Tractor</option>
          <option value="SEED_DRILL">Seed Drill</option>
          <option value="COMBINE">Combine Harvester</option>
          <option value="STRAW_REAPER">Straw Reaper</option>
        </select>
      </div>

      {capacity.data?.is_placeholder_forecast && (
        <div className="rounded-xl border border-amber-300 bg-[#FFF2BA] px-4 py-3 text-sm text-[#0F3C65] flex gap-2">
          <AlertTriangle size={18} className="flex-shrink-0 mt-0.5" />
          <span>
            <strong>Placeholder forecast:</strong>{' '}
            {capacity.data.assumptions_note}
          </span>
        </div>
      )}

      {capacity.isError && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          Season Capacity Planner is currently disabled or unavailable.
        </div>
      )}

      <div className="bg-white rounded-2xl border shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b font-medium text-primary">
          Weekly Capacity Heatmap
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-left text-xs uppercase text-muted-foreground">
              <tr>
                <th className="px-4 py-3">Week</th>
                <th className="px-4 py-3">Demand (h)</th>
                <th className="px-4 py-3">Capacity (h)</th>
                <th className="px-4 py-3">Gap (h)</th>
                <th className="px-4 py-3">Util %</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Active Windows</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {capacity.isLoading && (
                <tr>
                  <td
                    colSpan={7}
                    className="px-4 py-6 text-center text-muted-foreground"
                  >
                    Loading forecast...
                  </td>
                </tr>
              )}
              {capacity.data?.weeks.map((w) => (
                <tr key={w.week}>
                  <td className="px-4 py-3 font-medium whitespace-nowrap">
                    {w.week}
                    <div className="text-xs text-muted-foreground font-normal">
                      {w.week_start} – {w.week_end}
                    </div>
                  </td>
                  <td className="px-4 py-3">{w.demand_hours}</td>
                  <td className="px-4 py-3">{w.capacity_hours}</td>
                  <td className="px-4 py-3 font-medium">{w.gap_hours}</td>
                  <td className="px-4 py-3">{w.utilization_pct}%</td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-block rounded-full border px-2.5 py-0.5 text-xs font-medium ${STATUS_STYLE[w.status] || ''}`}
                    >
                      {w.status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-xs text-muted-foreground">
                    {w.active_windows.length
                      ? w.active_windows.join(', ')
                      : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="bg-white rounded-2xl border shadow-sm p-5 space-y-3">
        <h2 className="font-medium text-primary flex items-center gap-2">
          <Layers size={18} />
          Village Batching Suggestions{' '}
          <span className="text-xs text-muted-foreground">(read-only)</span>
        </h2>
        {batching.data?.suggestions.length ? (
          <div className="space-y-2">
            {batching.data.suggestions.map((s, idx) => (
              <div
                key={`${s.village}-${s.day}-${idx}`}
                className="rounded-xl border bg-muted/20 p-3 text-sm"
              >
                <div className="font-medium text-primary">{s.suggestion}</div>
                <div className="text-xs text-muted-foreground mt-1">
                  Tokens: {s.tokens.map((t) => `#${t}`).join(', ')} · Total:{' '}
                  {s.total_acres} acres
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">
            No multi-booking village clusters found in the next 30 days.
          </p>
        )}
      </div>
    </div>
  )
}
