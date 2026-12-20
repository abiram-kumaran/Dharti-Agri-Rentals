import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CloudRain, CheckCircle2 } from 'lucide-react'
import { toast } from 'sonner'
import { apiJson } from '@/lib/api-client'

interface Proposal {
  id: number
  status: string
  disruption: {
    id: number
    disruption_type: string
    village_id: number | null
    machine_id: number | null
    window_start: string
    window_end: string
    reason: string
  }
  summary: {
    affected_count: number
    rescheduled_count: number
    waitlisted_count: number
    dry_run: boolean
  }
  diff: Array<{
    token_no: number
    first_name: string
    village: string
    service_name: string
    before: { start: string; end: string; machine_code: string | null }
    after: {
      action: string
      start: string | null
      end: string | null
      machine_code?: string
    }
  }>
}

interface Village {
  id: number
  name: string
}

export default function ReplanPage() {
  const qc = useQueryClient()
  const [villageId, setVillageId] = useState('')
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [reason, setReason] = useState('Heavy rain forecast')

  const villages = useQuery({
    queryKey: ['villages-replan'],
    queryFn: () => apiJson<Village[]>('/api/v1/villages'),
  })
  const proposals = useQuery({
    queryKey: ['replan-proposals'],
    queryFn: () =>
      apiJson<{ results: Proposal[] }>('/api/v1/planning/replan/proposals'),
  })

  const propose = useMutation({
    mutationFn: () =>
      apiJson<Proposal>('/api/v1/planning/replan/propose', {
        method: 'POST',
        body: JSON.stringify({
          disruption_type: 'RAIN',
          village_id: Number(villageId),
          window_start: `${date}T06:00:00+05:30`,
          window_end: `${date}T20:00:00+05:30`,
          reason,
        }),
      }),
    onSuccess: (p) => {
      toast.success(
        `Dry-run proposal #${p.id} created (${p.summary.affected_count} affected). Nothing changed yet.`
      )
      void qc.invalidateQueries({ queryKey: ['replan-proposals'] })
    },
    onError: () =>
      toast.error('Could not create proposal. Select a village and reason.'),
  })

  const apply = useMutation({
    mutationFn: (id: number) =>
      apiJson<Proposal>(`/api/v1/planning/replan/proposals/${id}/apply`, {
        method: 'POST',
      }),
    onSuccess: (p) => {
      toast.success(
        `Applied proposal #${p.id} and queued Hindi reschedule notices.`
      )
      void qc.invalidateQueries({ queryKey: ['replan-proposals'] })
      void qc.invalidateQueries({ queryKey: ['schedule'] })
    },
    onError: () =>
      toast.error('Proposal could not be applied (it may be stale).'),
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-3xl text-primary flex items-center gap-2">
          <CloudRain size={26} />
          Rain-out &amp; Breakdown <span className="italic">Re-plan</span>
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Generates a dry-run diff first. Existing assignments stay untouched
          until you confirm Apply.
        </p>
      </div>

      <div className="bg-white rounded-2xl border shadow-sm p-5 grid gap-3 md:grid-cols-4 items-end">
        <div>
          <label className="block text-xs font-medium text-muted-foreground mb-1">
            Village
          </label>
          <select
            value={villageId}
            onChange={(e) => setVillageId(e.target.value)}
            className="w-full rounded-lg border px-3 py-2 text-sm bg-white"
          >
            <option value="">Choose village</option>
            {villages.data?.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs font-medium text-muted-foreground mb-1">
            Date
          </label>
          <input
            type="date"
            value={date}
            onChange={(e) => setDate(e.target.value)}
            className="w-full rounded-lg border px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-muted-foreground mb-1">
            Reason
          </label>
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            className="w-full rounded-lg border px-3 py-2 text-sm"
            placeholder="Heavy rain forecast"
          />
        </div>
        <button
          type="button"
          onClick={() => propose.mutate()}
          disabled={!villageId || propose.isPending}
          className="rounded-xl bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90 disabled:opacity-50"
        >
          Preview Dry-run Proposal
        </button>
      </div>

      <div className="space-y-4">
        {proposals.data?.results.map((p) => (
          <div
            key={p.id}
            className="bg-white rounded-2xl border shadow-sm overflow-hidden"
          >
            <div className="px-5 py-3 border-b flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-medium text-primary">
                Proposal #{p.id} · {p.disruption.disruption_type} ·{' '}
                {p.disruption.reason}
                <span className="ml-2 text-xs text-muted-foreground">
                  ({p.summary.affected_count} affected ·{' '}
                  {p.summary.rescheduled_count} rescheduled ·{' '}
                  {p.summary.waitlisted_count} waitlisted)
                </span>
              </div>
              {p.status === 'PROPOSED' ? (
                <button
                  type="button"
                  onClick={() => apply.mutate(p.id)}
                  disabled={apply.isPending}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:opacity-90"
                >
                  <CheckCircle2 size={14} /> Confirm &amp; Apply
                </button>
              ) : (
                <span className="text-xs rounded-full bg-muted px-2.5 py-0.5 font-medium">
                  {p.status}
                </span>
              )}
            </div>
            {p.diff.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-muted/40 text-left text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2">Token</th>
                      <th className="px-4 py-2">Farmer</th>
                      <th className="px-4 py-2">Before</th>
                      <th className="px-4 py-2">Proposed After</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {p.diff.map((row) => (
                      <tr key={row.token_no}>
                        <td className="px-4 py-2 font-medium">
                          #{row.token_no}
                        </td>
                        <td className="px-4 py-2">
                          {row.first_name} ({row.village})
                        </td>
                        <td className="px-4 py-2">
                          {row.before.machine_code || '—'} ·{' '}
                          {row.before.start.slice(0, 16)}
                        </td>
                        <td className="px-4 py-2">
                          {row.after.action === 'RESCHEDULE'
                            ? `${row.after.machine_code || '—'} · ${row.after.start?.slice(0, 16)}`
                            : 'WAITLIST (queue place kept)'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
