import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import {
  PageHeader,
  LoadingCard,
  ErrorBanner,
  StatusChip,
  formatINR,
  formatIstDateTime,
} from '@/components/ui/DataUI'

interface DueRow {
  machine_id: number
  asset_code: string
  machine_type: string
  status: string
  level: string
  engine_hours: string
  last_service_hours: string
  service_interval_hours: string
  hours_since_service: string
  remaining_hours: string
}

interface BreakdownRow {
  id: number
  machine: { asset_code: string; id: number } | string
  description: string
  status: string
  reported_at: string
  required_part?: { name: string; qty_on_hand: number } | null
}

interface PartRow {
  id: number
  name: string
  part_no: string
  qty_on_hand: number
  reorder_level: number
  unit_cost: string
  low_stock: boolean
}

export default function MaintenancePage() {
  const qc = useQueryClient()
  const [tab, setTab] = useState<'due' | 'breakdowns' | 'parts'>('due')

  const { data: dueResp, isLoading: dLoading, error: dErr, refetch: dRefetch } = useQuery({
    queryKey: ['maintenance-due'],
    queryFn: () => apiJson<{ results: DueRow[] }>('/api/v1/maintenance/due'),
  })

  const { data: bdResp } = useQuery({
    queryKey: ['breakdowns'],
    queryFn: () => apiJson<{ results: BreakdownRow[] }>('/api/v1/breakdowns'),
  })

  const { data: partsResp } = useQuery({
    queryKey: ['parts'],
    queryFn: () => apiJson<{ results: PartRow[] }>('/api/v1/parts'),
  })

  const resolveBdMutation = useMutation({
    mutationFn: (id: number) =>
      apiJson(`/api/v1/breakdowns/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: 'RESOLVED' }),
      }),
    onSuccess: () => {
      toast.success('Breakdown resolved — machine back to AVAILABLE & allocator rerun')
      void qc.invalidateQueries({ queryKey: ['breakdowns'] })
      void qc.invalidateQueries({ queryKey: ['machines'] })
      void qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const restockMutation = useMutation({
    mutationFn: (part: PartRow) =>
      apiJson(`/api/v1/parts/${part.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ qty_on_hand: part.qty_on_hand + 5 }),
      }),
    onSuccess: () => {
      toast.success('Added +5 stock')
      void qc.invalidateQueries({ queryKey: ['parts'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const dueRows = dueResp?.results || []
  const breakdowns = bdResp?.results || []
  const parts = partsResp?.results || []

  return (
    <div className="space-y-5">
      <PageHeader
        title="Maintenance & Spare Parts"
        subtitle="Service due thresholds, breakdowns, hard-stop tracking, and parts inventory."
        actions={
          <div className="inline-flex rounded-full bg-white border border-border p-1">
            {(['due', 'breakdowns', 'parts'] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={`px-3.5 py-1 rounded-full text-xs font-semibold capitalize ${
                  tab === t ? 'bg-primary text-primary-foreground' : 'text-foreground'
                }`}
              >
                {t}
              </button>
            ))}
          </div>
        }
      />

      {tab === 'due' && (
        <>
          {dLoading && <LoadingCard />}
          {dErr && <ErrorBanner error={dErr} onRetry={() => dRefetch()} />}
          <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-foreground">
                  <th className="p-3">Machine</th>
                  <th className="p-3">Type</th>
                  <th className="p-3">Engine Hours</th>
                  <th className="p-3">Since Service</th>
                  <th className="p-3">Interval</th>
                  <th className="p-3">Remaining</th>
                  <th className="p-3">Service Level</th>
                </tr>
              </thead>
              <tbody>
                {dueRows.map((row) => (
                  <tr key={row.machine_id} className="border-b border-border/50 last:border-0">
                    <td className="p-3 font-display text-lg text-primary">{row.asset_code}</td>
                    <td className="p-3 text-xs">{row.machine_type}</td>
                    <td className="p-3">{row.engine_hours} h</td>
                    <td className="p-3 font-semibold">{row.hours_since_service} h</td>
                    <td className="p-3">{row.service_interval_hours ? `${row.service_interval_hours} h` : '—'}</td>
                    <td className="p-3">{row.remaining_hours ? `${row.remaining_hours} h` : '—'}</td>
                    <td className="p-3"><StatusChip status={row.level} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {tab === 'breakdowns' && (
        <div className="space-y-3">
          {breakdowns.map((b) => (
            <div key={b.id} className="bg-white rounded-2xl border border-border p-4 flex flex-wrap items-center justify-between gap-3 shadow-soft">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-display text-xl text-primary">
                    {typeof b.machine === 'string' ? b.machine : b.machine?.asset_code}
                  </span>
                  <StatusChip status={b.status} />
                </div>
                <p className="text-sm text-foreground mt-1">{b.description}</p>
                <p className="text-xs text-muted-foreground mt-1">
                  Reported: {formatIstDateTime(b.reported_at)}
                  {b.required_part ? ` · Part: ${b.required_part.name} (qty: ${b.required_part.qty_on_hand})` : ''}
                </p>
              </div>
              {b.status !== 'RESOLVED' && (
                <button
                  type="button"
                  disabled={resolveBdMutation.isPending}
                  onClick={() => resolveBdMutation.mutate(b.id)}
                  className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-medium"
                >
                  Mark Resolved
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {tab === 'parts' && (
        <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="p-3">Part No</th>
                <th className="p-3">Name</th>
                <th className="p-3 text-right">Qty</th>
                <th className="p-3 text-right">Reorder At</th>
                <th className="p-3 text-right">Unit Cost</th>
                <th className="p-3">Status</th>
                <th className="p-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {parts.map((p) => (
                <tr key={p.id} className="border-b border-border/50 last:border-0">
                  <td className="p-3 font-mono text-xs">{p.part_no}</td>
                  <td className="p-3 font-medium">{p.name}</td>
                  <td className="p-3 text-right font-semibold">{p.qty_on_hand}</td>
                  <td className="p-3 text-right">{p.reorder_level}</td>
                  <td className="p-3 text-right">{formatINR(p.unit_cost)}</td>
                  <td className="p-3">
                    <StatusChip status={p.low_stock ? 'OVERDUE' : 'OK'} label={p.low_stock ? 'Low Stock' : 'In Stock'} />
                  </td>
                  <td className="p-3 text-right">
                    <button
                      type="button"
                      onClick={() => restockMutation.mutate(p)}
                      className="px-3 py-1 rounded-lg border border-border text-xs font-medium hover:bg-secondary/60"
                    >
                      +5 Restock
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

