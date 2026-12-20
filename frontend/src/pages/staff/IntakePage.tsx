import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import {
  PhoneCall,
  MessageCircle,
  Mic,
  Plus,
  ArrowRight,
  X,
} from 'lucide-react'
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

interface IntakeItem {
  id: number
  channel: string
  phone: string
  note: string
  audio_ref: string
  received_at: string
  status: string
  booking_id: number | null
}

const CHANNEL_ICON: Record<string, typeof PhoneCall> = {
  CALL: PhoneCall,
  MISSED_CALL: PhoneCall,
  WHATSAPP_VOICE: Mic,
  WHATSAPP_TEXT: MessageCircle,
}

export default function IntakePage() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [statusFilter, setStatusFilter] = useState('OPEN')
  const [showNew, setShowNew] = useState(false)
  const [channel, setChannel] = useState('MISSED_CALL')
  const [phone, setPhone] = useState('')
  const [note, setNote] = useState('')

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['intake', statusFilter],
    queryFn: () =>
      apiJson<{ count: number; results: IntakeItem[] }>(
        `/api/v1/intake${statusFilter ? `?status=${statusFilter}` : ''}`
      ),
    refetchInterval: 10000,
  })

  const createMutation = useMutation({
    mutationFn: () =>
      apiJson<IntakeItem>('/api/v1/intake', {
        method: 'POST',
        body: JSON.stringify({
          channel,
          phone: phone.trim(),
          note: note.trim(),
        }),
      }),
    onSuccess: () => {
      toast.success('Intake item logged')
      setPhone('')
      setNote('')
      setShowNew(false)
      void qc.invalidateQueries({ queryKey: ['intake'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const closeMutation = useMutation({
    mutationFn: (id: number) =>
      apiJson(`/api/v1/intake/${id}/close`, {
        method: 'POST',
        body: JSON.stringify({}),
      }),
    onSuccess: () => {
      toast.success('Intake item closed')
      void qc.invalidateQueries({ queryKey: ['intake'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const items = data?.results || []

  return (
    <div className="space-y-5">
      <PageHeader
        title="Intake Inbox"
        subtitle="Missed calls, WhatsApp voice notes, and phone enquiries logged on behalf of farmers."
        actions={
          <button
            type="button"
            onClick={() => setShowNew((v) => !v)}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium hover:opacity-90"
          >
            <Plus size={16} /> Log Call / Note
          </button>
        }
      />

      {showNew && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            createMutation.mutate()
          }}
          className="bg-white rounded-2xl border border-border p-5 grid grid-cols-1 md:grid-cols-4 gap-3 items-end shadow-soft"
        >
          <div>
            <label
              htmlFor="intake-channel"
              className="block text-xs font-medium mb-1"
            >
              Channel
            </label>
            <select
              id="intake-channel"
              value={channel}
              onChange={(e) => setChannel(e.target.value)}
              className="w-full"
            >
              <option value="MISSED_CALL">Missed Call</option>
              <option value="CALL">Phone Call</option>
              <option value="WHATSAPP_VOICE">WhatsApp Voice</option>
              <option value="WHATSAPP_TEXT">WhatsApp Text</option>
            </select>
          </div>
          <div>
            <label
              htmlFor="intake-phone"
              className="block text-xs font-medium mb-1"
            >
              Farmer Phone
            </label>
            <input
              id="intake-phone"
              type="tel"
              required
              placeholder="98XXXXXXXX"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              className="w-full"
            />
          </div>
          <div>
            <label
              htmlFor="intake-note"
              className="block text-xs font-medium mb-1"
            >
              Note
            </label>
            <input
              id="intake-note"
              type="text"
              placeholder="Service / village / bigha"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="w-full"
            />
          </div>
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="flex-1 bg-primary text-primary-foreground py-2 rounded-lg text-sm font-medium disabled:opacity-50"
            >
              Save
            </button>
            <button
              type="button"
              onClick={() => setShowNew(false)}
              className="px-3 py-2 rounded-lg border border-border text-sm"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      <div className="flex flex-wrap gap-2">
        {['OPEN', 'CONVERTED', 'CLOSED', ''].map((st) => (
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
      {!isLoading && !error && items.length === 0 && (
        <EmptyState
          title="No intake items"
          subtitle="All enquiries for this filter have been handled."
        />
      )}

      <div className="space-y-3">
        {items.map((item) => {
          const Icon = CHANNEL_ICON[item.channel] || PhoneCall
          return (
            <div
              key={item.id}
              className="bg-white rounded-2xl border border-border p-4 flex flex-wrap items-center justify-between gap-4 shadow-soft"
            >
              <div className="flex items-start gap-3 min-w-0 flex-1">
                <div className="w-10 h-10 rounded-xl bg-secondary flex items-center justify-center flex-shrink-0 text-primary">
                  <Icon size={18} />
                </div>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-foreground">
                      {item.phone}
                    </span>
                    <StatusChip status={item.status} />
                    <span className="text-xs text-muted-foreground">
                      {item.channel.replace(/_/g, ' ')}
                    </span>
                  </div>
                  <p className="text-sm text-foreground/90 mt-1">
                    {item.note || 'No note recorded.'}
                  </p>
                  <p className="text-xs text-muted-foreground mt-1">
                    {formatIstDateTime(item.received_at)}
                    {item.audio_ref ? ` · Audio: ${item.audio_ref}` : ''}
                  </p>
                </div>
              </div>
              {item.status === 'OPEN' && (
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      navigate(
                        `/app/bookings/new?phone=${encodeURIComponent(item.phone)}&intake_id=${item.id}`
                      )
                    }
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-medium hover:opacity-90"
                  >
                    Convert <ArrowRight size={14} />
                  </button>
                  <button
                    type="button"
                    disabled={closeMutation.isPending}
                    onClick={() => closeMutation.mutate(item.id)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-medium hover:bg-muted/40"
                  >
                    <X size={14} /> Close
                  </button>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
