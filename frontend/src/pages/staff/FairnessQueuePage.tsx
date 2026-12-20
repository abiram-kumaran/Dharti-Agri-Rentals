import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Scale, Bell } from 'lucide-react'
import { toast } from 'sonner'
import { apiJson } from '@/lib/api-client'

interface QueueEntry {
  token_no: number
  first_name: string
  village: string
  position: number
  waitlist_position: number | null
  status: string
  priority_tier: number
  estimated_start: string | null
}

interface BoardResp {
  total_entries: number
  boards: Array<{
    service_code: string
    village: string
    count: number
    entries: QueueEntry[]
  }>
}

interface OverrideResp {
  results: Array<{
    id: number
    token_no: number
    first_name: string
    village: string
    service_code: string
    previous_position: number
    new_position: number
    reason: string
    actor: string | null
    created_at: string
  }>
}

export default function FairnessQueuePage() {
  const qc = useQueryClient()
  const board = useQuery({
    queryKey: ['fairness-board'],
    queryFn: () => apiJson<BoardResp>('/api/v1/fairness/queue-board'),
  })
  const overrides = useQuery({
    queryKey: ['fairness-overrides'],
    queryFn: () => apiJson<OverrideResp>('/api/v1/fairness/overrides'),
  })

  const notify = useMutation({
    mutationFn: () =>
      apiJson<{ queued: number; skipped_duplicate: number }>(
        '/api/v1/fairness/notify-positions',
        {
          method: 'POST',
          body: JSON.stringify({}),
        }
      ),
    onSuccess: (res) => {
      toast.success(
        `Queued ${res.queued} Hindi draft notices (${res.skipped_duplicate} skipped duplicates).`
      )
      void qc.invalidateQueries({ queryKey: ['outbox'] })
    },
    onError: () => toast.error('Could not queue position notices.'),
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-serif text-3xl text-primary flex items-center gap-2">
            <Scale size={26} />
            Fairness <span className="italic">Ledger</span>
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            First-come village queue board (first name &amp; village only — no
            phone numbers) and override audit log.
          </p>
        </div>
        <button
          type="button"
          onClick={() => notify.mutate()}
          disabled={notify.isPending}
          className="inline-flex items-center gap-2 rounded-xl bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90 disabled:opacity-50"
        >
          <Bell size={16} />
          Queue Hindi Position Notices
        </button>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {board.data?.boards.map((b) => (
          <div
            key={`${b.service_code}-${b.village}`}
            className="bg-white rounded-2xl border shadow-sm overflow-hidden"
          >
            <div className="px-4 py-3 border-b flex items-center justify-between">
              <div className="font-medium text-primary">
                {b.village} ·{' '}
                <span className="text-xs font-normal text-muted-foreground">
                  {b.service_code}
                </span>
              </div>
              <span className="text-xs bg-[#FFF2BA] text-[#0F3C65] rounded-full px-2.5 py-0.5 font-medium">
                {b.count} in queue
              </span>
            </div>
            <ul className="divide-y text-sm">
              {b.entries.map((e) => (
                <li
                  key={e.token_no}
                  className="px-4 py-2.5 flex items-center justify-between"
                >
                  <div>
                    <span className="font-medium">#{e.position}</span>{' '}
                    {e.first_name}{' '}
                    <span className="text-xs text-muted-foreground">
                      (Token #{e.token_no})
                    </span>
                  </div>
                  <span className="text-xs text-muted-foreground">
                    {e.status} · T{e.priority_tier}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ))}
        {!board.isLoading && !board.data?.boards.length && (
          <div className="bg-white rounded-2xl border p-6 text-sm text-muted-foreground md:col-span-2">
            No bookings currently waiting in the queue.
          </div>
        )}
      </div>

      <div className="bg-white rounded-2xl border shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b font-medium text-primary">
          Logged Queue Overrides
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-left text-xs uppercase text-muted-foreground">
              <tr>
                <th className="px-4 py-3">Token</th>
                <th className="px-4 py-3">Farmer</th>
                <th className="px-4 py-3">Move</th>
                <th className="px-4 py-3">Reason</th>
                <th className="px-4 py-3">By</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {overrides.data?.results.map((r) => (
                <tr key={r.id}>
                  <td className="px-4 py-3 font-medium">#{r.token_no}</td>
                  <td className="px-4 py-3">
                    {r.first_name} ({r.village})
                  </td>
                  <td className="px-4 py-3">
                    #{r.previous_position} → #{r.new_position}
                  </td>
                  <td className="px-4 py-3">{r.reason}</td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {r.actor || '—'}
                  </td>
                </tr>
              ))}
              {!overrides.isLoading && !overrides.data?.results.length && (
                <tr>
                  <td
                    colSpan={5}
                    className="px-4 py-6 text-center text-muted-foreground"
                  >
                    No queue overrides logged yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
