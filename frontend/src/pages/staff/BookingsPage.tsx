import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Plus, XCircle, ArrowUpCircle } from 'lucide-react'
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

interface BookingRow {
  id: number
  token_no: number
  farmer: { id: number; name: string; phone: string; village?: string }
  field?: { id: number; label: string; area_acres: string }
  service_type: { code: string; name: string }
  window_start: string
  window_end: string
  est_acres: string | null
  est_hours: string | null
  source: string
  priority_tier: number
  status: string
  notes: string
  version: number
}

export default function BookingsPage() {
  const qc = useQueryClient()
  const [status, setStatus] = useState('')
  const [priorityTarget, setPriorityTarget] = useState<BookingRow | null>(null)
  const [toTier, setToTier] = useState(1)
  const [reason, setReason] = useState('')

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['bookings', status],
    queryFn: () =>
      apiJson<{ count: number; results: BookingRow[] }>(
        `/api/v1/bookings?page_size=50${status ? `&status=${status}` : ''}`
      ),
  })

  const cancelMutation = useMutation({
    mutationFn: (id: number) =>
      apiJson(`/api/v1/bookings/${id}/cancel`, {
        method: 'POST',
        body: JSON.stringify({
          reason: 'Cancelled by staff from bookings console',
        }),
      }),
    onSuccess: () => {
      toast.success('Booking cancelled')
      void qc.invalidateQueries({ queryKey: ['bookings'] })
      void qc.invalidateQueries({ queryKey: ['queue'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const priorityMutation = useMutation({
    mutationFn: ({
      id,
      tier,
      why,
    }: {
      id: number
      tier: number
      why: string
    }) =>
      apiJson(`/api/v1/bookings/${id}/priority`, {
        method: 'POST',
        body: JSON.stringify({ to_tier: tier, reason: why }),
      }),
    onSuccess: () => {
      toast.success('Priority updated & logged publicly')
      setPriorityTarget(null)
      setReason('')
      void qc.invalidateQueries({ queryKey: ['bookings'] })
      void qc.invalidateQueries({ queryKey: ['queue'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const rows = data?.results || []

  return (
    <div className="space-y-5">
      <PageHeader
        title="Bookings"
        subtitle={`${data?.count ?? 0} total bookings in PostgreSQL`}
        actions={
          <Link
            to="/app/bookings/new"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium hover:opacity-90"
          >
            <Plus size={16} /> New Booking
          </Link>
        }
      />

      <div className="flex flex-wrap gap-2">
        {[
          '',
          'CONFIRMED',
          'WAITLISTED',
          'REQUESTED',
          'COMPLETED',
          'CANCELLED',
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

      {priorityTarget && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            priorityMutation.mutate({
              id: priorityTarget.token_no,
              tier: toTier,
              why: reason.trim(),
            })
          }}
          className="bg-secondary/60 border border-primary/30 rounded-2xl p-4 space-y-3"
        >
          <div className="text-sm font-semibold text-primary">
            Priority Override for Token #{priorityTarget.token_no} (
            {priorityTarget.farmer.name})
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <select
              value={toTier}
              onChange={(e) => setToTier(Number(e.target.value))}
              aria-label="Priority tier"
            >
              <option value={1}>Tier 1 (Urgent)</option>
              <option value={2}>Tier 2 (Normal)</option>
              <option value={3}>Tier 3 (Flexible)</option>
            </select>
            <input
              type="text"
              required
              minLength={10}
              placeholder="Public audit reason (min 10 chars)"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="sm:col-span-2"
            />
            <div className="flex gap-2">
              <button
                type="submit"
                disabled={priorityMutation.isPending}
                className="flex-1 bg-primary text-primary-foreground py-2 rounded-lg text-xs font-medium"
              >
                Apply
              </button>
              <button
                type="button"
                onClick={() => setPriorityTarget(null)}
                className="px-3 py-2 bg-white border border-border rounded-lg text-xs"
              >
                Cancel
              </button>
            </div>
          </div>
        </form>
      )}

      {isLoading && <LoadingCard />}
      {error && <ErrorBanner error={error} onRetry={() => refetch()} />}
      {!isLoading && !error && rows.length === 0 && (
        <EmptyState title="No bookings found" />
      )}

      {rows.length > 0 && (
        <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="p-3">Token</th>
                <th className="p-3">Farmer</th>
                <th className="p-3">Service</th>
                <th className="p-3">Window (IST)</th>
                <th className="p-3">Area / Hrs</th>
                <th className="p-3">Tier</th>
                <th className="p-3">Status</th>
                <th className="p-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((b) => (
                <tr
                  key={b.token_no}
                  className="border-b border-border/50 last:border-0"
                >
                  <td className="p-3 font-display font-bold text-primary">
                    #{b.token_no}
                  </td>
                  <td className="p-3">
                    <div className="font-medium">{b.farmer?.name}</div>
                    <div className="text-xs text-muted-foreground">
                      {b.farmer?.phone}
                    </div>
                  </td>
                  <td className="p-3">
                    {b.service_type?.name || b.service_type?.code}
                  </td>
                  <td className="p-3 text-xs whitespace-nowrap">
                    {formatIstDateTime(b.window_start)}
                  </td>
                  <td className="p-3 text-xs">
                    {b.est_acres || '—'} ac / {b.est_hours || '—'} h
                  </td>
                  <td className="p-3 text-xs font-semibold">
                    T{b.priority_tier}
                  </td>
                  <td className="p-3">
                    <StatusChip status={b.status} />
                  </td>
                  <td className="p-3 text-right whitespace-nowrap">
                    {['REQUESTED', 'WAITLISTED', 'CONFIRMED'].includes(
                      b.status
                    ) && (
                      <div className="inline-flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            setPriorityTarget(b)
                            setToTier(b.priority_tier === 1 ? 2 : 1)
                          }}
                          className="p-1.5 rounded-lg border border-border hover:bg-secondary/60"
                          title="Priority override"
                        >
                          <ArrowUpCircle size={15} />
                        </button>
                        <button
                          type="button"
                          onClick={() => cancelMutation.mutate(b.token_no)}
                          className="p-1.5 rounded-lg border border-border text-destructive hover:bg-destructive/10"
                          title="Cancel booking"
                        >
                          <XCircle size={15} />
                        </button>
                      </div>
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
