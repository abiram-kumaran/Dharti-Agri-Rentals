import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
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

interface JobRow {
  id: number
  status: string
  farmer?: { name: string; phone?: string }
  service?: { name: string; code: string } | string
  machine?: { asset_code: string } | string
  operator?: { name: string } | string
  claimed_area_acres: string | null
  recorded_area_acres: string | null
  final_area_acres: string | null
  start_hour_meter: string | null
  end_hour_meter: string | null
  discrepancy_flag: boolean
  meter_gap_flag: boolean
  dispute_note: string
  started_at: string | null
  ended_at: string | null
}

export default function JobsPage() {
  const qc = useQueryClient()
  const [status, setStatus] = useState('')
  const [resolveTarget, setResolveTarget] = useState<JobRow | null>(null)
  const [finalArea, setFinalArea] = useState('')
  const [note, setNote] = useState('')

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['jobs', status],
    queryFn: () =>
      apiJson<{ count: number; results: JobRow[] }>(
        `/api/v1/jobs?page_size=50${status ? `&status=${status}` : ''}`
      ),
  })

  const resolveMutation = useMutation({
    mutationFn: () =>
      apiJson(`/api/v1/jobs/${resolveTarget?.id}/resolve`, {
        method: 'POST',
        body: JSON.stringify({
          final_area_acres: finalArea,
          reason: note.trim(),
        }),
      }),
    onSuccess: () => {
      toast.success('Dispute resolved and invoice updated')
      setResolveTarget(null)
      setNote('')
      void qc.invalidateQueries({ queryKey: ['jobs'] })
      void qc.invalidateQueries({ queryKey: ['invoices'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const rows = data?.results || []

  return (
    <div className="space-y-5">
      <PageHeader
        title="Jobs & Proof Review"
        subtitle={`${data?.count ?? 0} executed jobs with hour meters, area claims, and dispute resolution.`}
      />

      <div className="flex flex-wrap gap-2">
        {[
          '',
          'DISPUTED',
          'AWAITING_CONFIRMATION',
          'STARTED',
          'CONFIRMED',
          'BILLED',
        ].map((st) => (
          <button
            key={st || 'all'}
            type="button"
            onClick={() => setStatus(st)}
            className={`px-3.5 py-1.5 rounded-full text-xs font-semibold ${
              status === st
                ? 'bg-primary text-primary-foreground'
                : 'bg-white border border-border text-foreground hover:bg-muted/40'
            }`}
          >
            {st || 'ALL'}
          </button>
        ))}
      </div>

      {resolveTarget && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            resolveMutation.mutate()
          }}
          className="bg-secondary/60 border border-primary/30 rounded-2xl p-4 grid grid-cols-1 md:grid-cols-4 gap-3 items-end"
        >
          <div className="md:col-span-4 text-sm font-semibold text-primary">
            Resolve Job #{resolveTarget.id} · Claimed:{' '}
            {resolveTarget.claimed_area_acres} ac | Recorded:{' '}
            {resolveTarget.recorded_area_acres} ac
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">
              Final Area (acres)
            </label>
            <input
              type="number"
              step="0.01"
              min="0.01"
              required
              value={finalArea}
              onChange={(e) => setFinalArea(e.target.value)}
              className="w-full"
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-xs font-medium mb-1">
              Resolution Note (min 10 chars)
            </label>
            <input
              type="text"
              required
              minLength={10}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="w-full"
            />
          </div>
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={resolveMutation.isPending}
              className="flex-1 bg-primary text-primary-foreground py-2 rounded-lg text-xs font-medium"
            >
              Resolve
            </button>
            <button
              type="button"
              onClick={() => setResolveTarget(null)}
              className="px-3 py-2 bg-white border border-border rounded-lg text-xs"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {isLoading && <LoadingCard />}
      {error && <ErrorBanner error={error} onRetry={() => refetch()} />}
      {!isLoading && !error && rows.length === 0 && (
        <EmptyState title="No jobs in this view" />
      )}

      {rows.length > 0 && (
        <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="p-3">Job</th>
                <th className="p-3">Farmer</th>
                <th className="p-3">Machine / Op</th>
                <th className="p-3">Area (Claim / Rec / Final)</th>
                <th className="p-3">Meter</th>
                <th className="p-3">Started</th>
                <th className="p-3">Status</th>
                <th className="p-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((j) => (
                <tr
                  key={j.id}
                  className="border-b border-border/50 last:border-0"
                >
                  <td className="p-3 font-semibold text-primary">#{j.id}</td>
                  <td className="p-3">{j.farmer?.name || '—'}</td>
                  <td className="p-3 text-xs">
                    {typeof j.machine === 'string'
                      ? j.machine
                      : j.machine?.asset_code || '—'}{' '}
                    /{' '}
                    {typeof j.operator === 'string'
                      ? j.operator
                      : j.operator?.name || '—'}
                  </td>
                  <td className="p-3 text-xs">
                    {j.claimed_area_acres ?? '—'} /{' '}
                    {j.recorded_area_acres ?? '—'} /{' '}
                    <strong>{j.final_area_acres ?? '—'}</strong> ac
                  </td>
                  <td className="p-3 text-xs">
                    {j.start_hour_meter ?? '—'} → {j.end_hour_meter ?? '—'}
                  </td>
                  <td className="p-3 text-xs whitespace-nowrap">
                    {formatIstDateTime(j.started_at)}
                  </td>
                  <td className="p-3">
                    <div className="flex flex-wrap gap-1">
                      <StatusChip status={j.status} />
                      {j.discrepancy_flag && (
                        <StatusChip status="DISPUTED" label="Flag" />
                      )}
                    </div>
                  </td>
                  <td className="p-3 text-right">
                    {j.status === 'DISPUTED' && (
                      <button
                        type="button"
                        onClick={() => {
                          setResolveTarget(j)
                          setFinalArea(
                            j.recorded_area_acres || j.claimed_area_acres || ''
                          )
                        }}
                        className="px-3 py-1 rounded-lg bg-primary text-primary-foreground text-xs font-medium"
                      >
                        Resolve
                      </button>
                    )}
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
