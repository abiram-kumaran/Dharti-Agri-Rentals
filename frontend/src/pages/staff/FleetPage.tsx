import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useAuth } from '@/lib/auth-context'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import {
  PageHeader,
  LoadingCard,
  ErrorBanner,
  StatusChip,
  formatINR,
} from '@/components/ui/DataUI'

interface MachineItem {
  id: number
  asset_code: string
  kind: string
  machine_type: string
  status: string
  engine_hours: string
  service_interval_hours: string | null
  last_service_hours: string
  home_village?: { name: string } | string | null
}

interface OperatorItem {
  id: number
  name: string
  hourly_wage: string
  is_active: boolean
  home_village?: { name: string } | string | null
  phone?: string
}

export default function FleetPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const canManageOperators = user?.role === 'OWNER' || user?.role === 'MANAGER'
  const [tab, setTab] = useState<'machines' | 'operators'>('machines')
  const [leaveOp, setLeaveOp] = useState<OperatorItem | null>(null)
  const [leaveStart, setLeaveStart] = useState('')
  const [leaveEnd, setLeaveEnd] = useState('')
  const [leaveReason, setLeaveReason] = useState('Personal leave')

  const { data: machines = [], isLoading: mLoading, error: mErr, refetch: mRefetch } = useQuery({
    queryKey: ['machines'],
    queryFn: () => apiJson<MachineItem[]>('/api/v1/machines'),
  })

  const { data: operators = [], isLoading: oLoading, error: oErr, refetch: oRefetch } = useQuery({
    queryKey: ['operators'],
    queryFn: () => apiJson<OperatorItem[]>('/api/v1/operators'),
    enabled: canManageOperators,
  })

  const leaveMutation = useMutation({
    mutationFn: () =>
      apiJson(`/api/v1/operators/${leaveOp?.id}/unavailability`, {
        method: 'POST',
        body: JSON.stringify({
          start: `${leaveStart}:00+05:30`,
          end: `${leaveEnd}:00+05:30`,
          reason: leaveReason.trim(),
        }),
      }),
    onSuccess: () => {
      toast.success('Operator leave saved & schedule replanned')
      setLeaveOp(null)
      void qc.invalidateQueries({ queryKey: ['schedule'] })
      void qc.invalidateQueries({ queryKey: ['operators'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  return (
    <div className="space-y-5">
      <PageHeader
        title={canManageOperators ? 'Fleet & Operators' : 'Fleet Status'}
        subtitle={
          canManageOperators
            ? `${machines.length} machines/implements · ${operators.length} operators`
            : `${machines.length} machines/implements — engine hours & service meters`
        }
        actions={
          canManageOperators ? (
            <div className="inline-flex rounded-full bg-white border border-border p-1">
              {(['machines', 'operators'] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setTab(t)}
                  className={`px-4 py-1.5 rounded-full text-xs font-semibold capitalize ${
                    tab === t ? 'bg-primary text-primary-foreground' : 'text-foreground'
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>
          ) : undefined
        }
      />

      {tab === 'machines' && (
        <>
          {mLoading && <LoadingCard />}
          {mErr && <ErrorBanner error={mErr} onRetry={() => mRefetch()} />}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {machines.map((m) => {
              const hrsSince = Math.max(0, Number(m.engine_hours) - Number(m.last_service_hours))
              const interval = Number(m.service_interval_hours || 0)
              const pct = interval > 0 ? Math.min(100, Math.round((hrsSince / interval) * 100)) : 0
              return (
                <div key={m.id} className="bg-white rounded-2xl border border-border p-4 space-y-2.5 shadow-soft">
                  <div className="flex items-center justify-between">
                    <div className="font-display text-xl text-primary">{m.asset_code}</div>
                    <StatusChip status={m.status} />
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {m.machine_type.replace(/_/g, ' ')} · {m.kind.replace(/_/g, ' ')}
                  </div>
                  {interval > 0 ? (
                    <div className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span>Service meter</span>
                        <span className="font-semibold">{hrsSince.toFixed(1)} / {interval} h</span>
                      </div>
                      <div className="h-2 bg-muted rounded-full overflow-hidden">
                        <div
                          className={`h-full ${hrsSince >= interval ? 'bg-destructive' : pct >= 85 ? 'bg-warning' : 'bg-success'}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        Engine hours: {m.engine_hours} h
                      </div>
                    </div>
                  ) : (
                    <div className="text-xs text-muted-foreground">Implement (no engine hour meter)</div>
                  )}
                </div>
              )
            })}
          </div>
        </>
      )}

      {tab === 'operators' && canManageOperators && (
        <>
          {oLoading && <LoadingCard />}
          {oErr && <ErrorBanner error={oErr} onRetry={() => oRefetch()} />}

          {leaveOp && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                leaveMutation.mutate()
              }}
              className="bg-secondary/60 border border-primary/30 rounded-2xl p-4 grid grid-cols-1 md:grid-cols-4 gap-3 items-end"
            >
              <div>
                <label className="block text-xs font-medium mb-1">Leave Start ({leaveOp.name})</label>
                <input type="datetime-local" required value={leaveStart} onChange={(e) => setLeaveStart(e.target.value)} className="w-full" />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Leave End</label>
                <input type="datetime-local" required value={leaveEnd} onChange={(e) => setLeaveEnd(e.target.value)} className="w-full" />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Reason</label>
                <input type="text" required value={leaveReason} onChange={(e) => setLeaveReason(e.target.value)} className="w-full" />
              </div>
              <div className="flex gap-2">
                <button type="submit" disabled={leaveMutation.isPending} className="flex-1 bg-primary text-primary-foreground py-2 rounded-lg text-xs font-medium">
                  Mark Leave
                </button>
                <button type="button" onClick={() => setLeaveOp(null)} className="px-3 py-2 bg-white border border-border rounded-lg text-xs">
                  Cancel
                </button>
              </div>
            </form>
          )}

          <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-foreground">
                  <th className="p-3">Operator</th>
                  <th className="p-3">Hourly Wage</th>
                  <th className="p-3">Home Village</th>
                  <th className="p-3">Status</th>
                  <th className="p-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {operators.map((op) => (
                  <tr key={op.id} className="border-b border-border/50 last:border-0">
                    <td className="p-3 font-medium">{op.name}</td>
                    <td className="p-3">{formatINR(op.hourly_wage)}/h</td>
                    <td className="p-3">{typeof op.home_village === 'string' ? op.home_village : op.home_village?.name || '—'}</td>
                    <td className="p-3"><StatusChip status={op.is_active ? 'AVAILABLE' : 'RETIRED'} label={op.is_active ? 'Active' : 'Inactive'} /></td>
                    <td className="p-3 text-right">
                      <button
                        type="button"
                        onClick={() => setLeaveOp(op)}
                        className="px-3 py-1 rounded-lg border border-border text-xs font-medium hover:bg-secondary/60"
                      >
                        Add Leave
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}

