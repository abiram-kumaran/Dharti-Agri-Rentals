import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, Check, RotateCcw } from 'lucide-react'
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

interface OutboxRow {
  message_id: number
  phone: string
  template_code: string
  rendered_text: string
  channel: string
  status: string
  attempts: number
  created_at: string
  sent_at: string | null
  wa_url: string
  farmer?: { name: string } | null
}

export default function MessagesPage() {
  const qc = useQueryClient()
  const [statusFilter, setStatusFilter] = useState('')

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['outbox', statusFilter],
    queryFn: () =>
      apiJson<{ count: number; results: OutboxRow[] }>(
        `/api/v1/outbox?page_size=50${statusFilter ? `&status=${statusFilter}` : ''}`
      ),
    refetchInterval: 10000,
  })

  const markSentMutation = useMutation({
    mutationFn: (id: number) =>
      apiJson(`/api/v1/outbox/${id}/mark-sent`, {
        method: 'POST',
        body: JSON.stringify({}),
      }),
    onSuccess: () => {
      toast.success('Marked as sent')
      void qc.invalidateQueries({ queryKey: ['outbox'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const retryMutation = useMutation({
    mutationFn: (id: number) =>
      apiJson(`/api/v1/outbox/${id}/retry`, {
        method: 'POST',
        body: JSON.stringify({}),
      }),
    onSuccess: () => {
      toast.success('Re-queued for worker retry')
      void qc.invalidateQueries({ queryKey: ['outbox'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const rows = data?.results || []

  return (
    <div className="space-y-5">
      <PageHeader
        title="Hindi WhatsApp / SMS Outbox"
        subtitle="Mocked message queue (ConsoleSender). Preview exact Devanagari bubbles or open wa.me manually."
      />

      <div className="flex flex-wrap gap-2">
        {['', 'PENDING', 'SENT', 'FAILED', 'DEAD'].map((st) => (
          <button
            key={st || 'all'}
            type="button"
            onClick={() => setStatusFilter(st)}
            className={`px-3.5 py-1.5 rounded-full text-xs font-semibold ${
              statusFilter === st
                ? 'bg-primary text-primary-foreground'
                : 'bg-white border border-border text-foreground hover:bg-muted/40'
            }`}
          >
            {st || 'ALL'}
          </button>
        ))}
      </div>

      {isLoading && <LoadingCard />}
      {error && <ErrorBanner error={error} onRetry={() => refetch()} />}
      {!isLoading && !error && rows.length === 0 && (
        <EmptyState title="No messages in outbox" />
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {rows.map((m) => (
          <div
            key={m.message_id}
            className="bg-white rounded-2xl border border-border p-4 flex flex-col gap-3 shadow-soft"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="font-semibold text-sm text-foreground">
                  {m.farmer?.name || 'Farmer'} · {m.phone}
                </span>
                <div className="text-[11px] text-muted-foreground">
                  {m.template_code} · Attempts: {m.attempts} ·{' '}
                  {formatIstDateTime(m.created_at)}
                </div>
              </div>
              <StatusChip status={m.status} />
            </div>

            <div className="bg-[#DCF8C6] rounded-xl rounded-tl-sm p-3 text-sm text-foreground whitespace-pre-line border border-success/20 font-sans">
              {m.rendered_text}
            </div>

            <div className="flex flex-wrap gap-2 mt-auto">
              {m.wa_url && (
                <a
                  href={m.wa_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-success text-white text-xs font-medium hover:opacity-90"
                >
                  <ExternalLink size={12} /> Open WhatsApp
                </a>
              )}
              {m.status === 'PENDING' && (
                <button
                  type="button"
                  onClick={() => markSentMutation.mutate(m.message_id)}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-medium hover:bg-muted/40"
                >
                  <Check size={12} /> Mark Sent
                </button>
              )}
              {(m.status === 'FAILED' || m.status === 'DEAD') && (
                <button
                  type="button"
                  onClick={() => retryMutation.mutate(m.message_id)}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-medium"
                >
                  <RotateCcw size={12} /> Retry
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
