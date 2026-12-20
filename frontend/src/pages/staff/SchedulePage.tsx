import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Play, CloudRain, CalendarOff } from 'lucide-react'
import { toast } from 'sonner'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import {
  PageHeader,
  LoadingCard,
  ErrorBanner,
  EmptyState,
  StatusChip,
  formatIstDateTime,
} from '@/components/ui/DataUI'

interface ScheduleAssignment {
  id: number
  token_no: number
  status: string
  farmer: string
  village: string
  service?: { code: string; name: string }
  machine?: { id: number; asset_code: string } | null
  implement?: { id: number; asset_code: string } | null
  operator?: { id: number; name: string } | null
  work_start: string
  work_end: string
  blocked_start?: string
  blocked_end?: string
}

interface UnavailabilityBlock {
  id: number
  operator?: { id: number; name: string }
  operator_id?: number
  operator_name?: string
  start: string
  end: string
  reason: string
}

interface ScheduleResponse {
  from: string
  to: string
  assignments: ScheduleAssignment[]
  unavailability: UnavailabilityBlock[]
}

function todayStr(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function nextDayStr(dateStr: string): string {
  const [y, m, d] = dateStr.split('-').map(Number)
  const dt = new Date(y, m - 1, d + 1)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}`
}

export default function SchedulePage() {
  const qc = useQueryClient()
  const [date, setDate] = useState(todayStr())
  const [resource, setResource] = useState<'machine' | 'operator'>('machine')

  const fromIso = `${date}T00:00:00+05:30`
  const toIso = `${nextDayStr(date)}T00:00:00+05:30`

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['schedule', date, resource],
    queryFn: () =>
      apiJson<ScheduleResponse>(
        `/api/v1/schedule?from=${encodeURIComponent(fromIso)}&to=${encodeURIComponent(toIso)}&resource=${resource}`
      ),
    refetchInterval: 10000,
  })

  const rerunMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/scheduling/rerun', {
        method: 'POST',
        body: JSON.stringify({}),
      }),
    onSuccess: () => {
      toast.success('Allocator rerun complete')
      void qc.invalidateQueries({ queryKey: ['schedule'] })
      void qc.invalidateQueries({ queryKey: ['bookings'] })
      void qc.invalidateQueries({ queryKey: ['queue'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const weatherMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/scheduling/weather-holds', {
        method: 'POST',
        body: JSON.stringify({
          from: `${date}T06:00:00+05:30`,
          to: `${date}T18:30:00+05:30`,
          reason: 'Rain hold triggered by staff',
        }),
      }),
    onSuccess: () => {
      toast.success('Weather hold applied & affected farmers notified in Hindi')
      void qc.invalidateQueries({ queryKey: ['schedule'] })
      void qc.invalidateQueries({ queryKey: ['outbox'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  // Group assignments by selected resource (machine or operator)
  const grouped = new Map<
    string,
    { label: string; items: ScheduleAssignment[] }
  >()
  for (const a of data?.assignments || []) {
    const key =
      resource === 'machine'
        ? a.machine?.asset_code || 'Unassigned'
        : a.operator?.name || 'Unassigned'
    const existing = grouped.get(key) || { label: key, items: [] }
    existing.items.push(a)
    grouped.set(key, existing)
  }
  const rows = Array.from(grouped.values()).sort((a, b) =>
    a.label.localeCompare(b.label)
  )
  const leaves = data?.unavailability || []

  return (
    <div className="space-y-5">
      <PageHeader
        title="Schedule Board"
        subtitle="Resource timeline with travel buffers, leave blocks, deterministic allocator, and weather holds."
        actions={
          <>
            <input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              aria-label="Schedule date"
              className="text-sm"
            />
            <div className="inline-flex rounded-full bg-white border border-border p-1">
              {(['machine', 'operator'] as const).map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => setResource(r)}
                  className={`px-3 py-1 rounded-full text-xs font-semibold capitalize ${
                    resource === r
                      ? 'bg-primary text-primary-foreground'
                      : 'text-foreground'
                  }`}
                >
                  {r}s
                </button>
              ))}
            </div>
            <button
              type="button"
              disabled={rerunMutation.isPending}
              onClick={() => rerunMutation.mutate()}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-medium"
            >
              <Play size={14} /> Run Allocator
            </button>
            <button
              type="button"
              disabled={weatherMutation.isPending}
              onClick={() => weatherMutation.mutate()}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-secondary text-secondary-foreground text-xs font-medium"
            >
              <CloudRain size={14} /> Weather Hold
            </button>
          </>
        }
      />

      {leaves.length > 0 && (
        <section className="bg-warning/15 border border-warning rounded-2xl p-4 space-y-2">
          <div className="flex items-center gap-1.5 text-sm font-semibold text-foreground">
            <CalendarOff size={15} /> Operator Leave / Unavailability (
            {leaves.length})
          </div>
          <div className="flex flex-wrap gap-2">
            {leaves.map((lv) => (
              <div
                key={lv.id}
                className="bg-white rounded-xl border border-warning/40 px-3 py-2 text-xs"
              >
                <strong>
                  {lv.operator?.name ||
                    lv.operator_name ||
                    `Operator #${lv.operator_id}`}
                </strong>
                {' · '}
                {lv.reason}
                <div className="text-muted-foreground">
                  {formatIstDateTime(lv.start)} → {formatIstDateTime(lv.end)}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {isLoading && <LoadingCard />}
      {error && <ErrorBanner error={error} onRetry={() => refetch()} />}
      {!isLoading && !error && rows.length === 0 && (
        <EmptyState
          title={`No assignments scheduled on ${date}`}
          subtitle="Select another day (e.g. tomorrow) or click Run Allocator."
        />
      )}

      <div className="space-y-3">
        {rows.map((row) => (
          <div
            key={row.label}
            className="bg-white rounded-2xl border border-border p-4 shadow-soft"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div className="font-display text-xl text-primary">
                {row.label}
              </div>
              <span className="text-xs text-muted-foreground">
                {row.items.length} assignment{row.items.length === 1 ? '' : 's'}
              </span>
            </div>
            <div className="flex flex-wrap gap-2.5">
              {row.items.map((a) => (
                <div
                  key={a.id}
                  className="bg-primary text-primary-foreground rounded-xl px-3.5 py-2.5 text-xs space-y-1 min-w-[220px]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">
                      #{a.token_no} · {a.farmer}
                    </span>
                    <StatusChip status={a.status} />
                  </div>
                  <div className="opacity-90">
                    {a.village} · {a.service?.name || a.service?.code}
                  </div>
                  <div className="opacity-85">
                    {a.machine?.asset_code || '—'}
                    {a.implement ? ` + ${a.implement.asset_code}` : ''}
                    {a.operator ? ` · ${a.operator.name}` : ''}
                  </div>
                  <div className="opacity-80">
                    {formatIstDateTime(a.work_start)} →{' '}
                    {formatIstDateTime(a.work_end)}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
