import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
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
  formatIstDateTime,
} from '@/components/ui/DataUI'

interface ToolRow {
  id: number
  asset_code: string
  tool_type: string
  tool_type_label?: string
  status: string
  deposit: string
  replacement_value: string
}

interface OverdueCheckout {
  checkout_id: number
  tool: { id?: number; asset_code: string; tool_type: string } | string
  farmer: { id?: number; name: string; phone: string } | string
  village?: string
  due_at: string
  days_late?: number
}

function defaultDue(): string {
  const d = new Date(Date.now() + 2 * 86400_000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T18:00`
}

export default function ToolsPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const canTransact = user?.role === 'OWNER' || user?.role === 'MANAGER'

  const [showCheckout, setShowCheckout] = useState(false)
  const [selectedToolId, setSelectedToolId] = useState('')
  const [farmerPhone, setFarmerPhone] = useState('')
  const [dueAt, setDueAt] = useState(defaultDue())
  const [overrideReason, setOverrideReason] = useState('')
  const [returnTarget, setReturnTarget] = useState<OverdueCheckout | null>(null)
  const [condition, setCondition] = useState('GOOD')
  const [notes, setNotes] = useState('')

  const {
    data: toolsResp,
    isLoading,
    error,
    refetch,
  } = useQuery({
    queryKey: ['tools'],
    queryFn: () =>
      apiJson<{ count: number; results: ToolRow[] }>(
        '/api/v1/tools?page_size=100'
      ),
  })

  const { data: overdueResp } = useQuery({
    queryKey: ['tools-overdue'],
    queryFn: () =>
      apiJson<{ overdue: OverdueCheckout[] }>('/api/v1/tool-checkouts/overdue'),
  })

  const tools = toolsResp?.results || []
  const availableTools = tools.filter((t) => t.status === 'IN_STORE')
  const overdue = overdueResp?.overdue || []

  const checkoutMutation = useMutation({
    mutationFn: async () => {
      const farmer = await apiJson<{ id: number; name: string }>(
        `/api/v1/farmers/lookup?phone=${encodeURIComponent(farmerPhone.trim())}`
      )
      const toolId = Number(selectedToolId || availableTools[0]?.id)
      const payload: Record<string, unknown> = {
        farmer_id: farmer.id,
        due_at: `${dueAt}:00+05:30`,
        out_condition: 'GOOD',
      }
      if (overrideReason.trim().length >= 10) {
        payload.override = true
        payload.override_reason = overrideReason.trim()
      }
      return apiJson(`/api/v1/tools/${toolId}/checkout`, {
        method: 'POST',
        body: JSON.stringify(payload),
      })
    },
    onSuccess: () => {
      toast.success('Tool checked out & ₹1,000 deposit recorded in ledger')
      setShowCheckout(false)
      setFarmerPhone('')
      setOverrideReason('')
      void qc.invalidateQueries({ queryKey: ['tools'] })
      void qc.invalidateQueries({ queryKey: ['tools-overdue'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const returnMutation = useMutation({
    mutationFn: () =>
      apiJson(`/api/v1/tool-checkouts/${returnTarget?.checkout_id}/return`, {
        method: 'POST',
        body: JSON.stringify({
          in_condition: condition,
          condition_notes: notes.trim(),
        }),
      }),
    onSuccess: () => {
      toast.success('Tool returned & settlement invoice created')
      setReturnTarget(null)
      setNotes('')
      void qc.invalidateQueries({ queryKey: ['tools'] })
      void qc.invalidateQueries({ queryKey: ['tools-overdue'] })
      void qc.invalidateQueries({ queryKey: ['invoices'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  return (
    <div className="space-y-6">
      <PageHeader
        title="Small Tools (Sprayers & Pumps)"
        subtitle={
          canTransact
            ? `${availableTools.length} in store / ${tools.length} total · ₹1,000 deposit · ${overdue.length} overdue`
            : `Mechanic read-only view — ${tools.length} tools · ${overdue.length} overdue`
        }
        actions={
          canTransact ? (
            <button
              type="button"
              onClick={() => setShowCheckout((v) => !v)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-medium"
            >
              <Plus size={15} /> Checkout Tool
            </button>
          ) : undefined
        }
      />

      {showCheckout && canTransact && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            checkoutMutation.mutate()
          }}
          className="bg-white rounded-2xl border border-border p-5 grid grid-cols-1 sm:grid-cols-4 gap-3 items-end shadow-soft"
        >
          <div>
            <label htmlFor="tc-tool" className="block text-xs font-medium mb-1">
              Tool (In Store)
            </label>
            <select
              id="tc-tool"
              value={selectedToolId || String(availableTools[0]?.id || '')}
              onChange={(e) => setSelectedToolId(e.target.value)}
              className="w-full"
            >
              {availableTools.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.asset_code} ({t.tool_type.replace(/_/g, ' ')})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label
              htmlFor="tc-phone"
              className="block text-xs font-medium mb-1"
            >
              Farmer Phone
            </label>
            <input
              id="tc-phone"
              type="tel"
              required
              placeholder="9100000005"
              value={farmerPhone}
              onChange={(e) => setFarmerPhone(e.target.value)}
              className="w-full"
            />
          </div>
          <div>
            <label htmlFor="tc-due" className="block text-xs font-medium mb-1">
              Due Back (IST)
            </label>
            <input
              id="tc-due"
              type="datetime-local"
              required
              value={dueAt}
              onChange={(e) => setDueAt(e.target.value)}
              className="w-full"
            />
          </div>
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={checkoutMutation.isPending}
              className="flex-1 bg-primary text-primary-foreground py-2 rounded-lg text-xs font-medium"
            >
              Checkout (₹1,000 dep)
            </button>
            <button
              type="button"
              onClick={() => setShowCheckout(false)}
              className="px-3 py-2 border border-border rounded-lg text-xs"
            >
              Cancel
            </button>
          </div>
          <div className="sm:col-span-4">
            <input
              type="text"
              placeholder="Optional override reason (min 10 chars) if farmer has unpaid dues or overdue tool"
              value={overrideReason}
              onChange={(e) => setOverrideReason(e.target.value)}
              className="w-full text-xs"
            />
          </div>
        </form>
      )}

      {overdue.length > 0 && (
        <section className="bg-destructive/5 border border-destructive/30 rounded-2xl p-5 space-y-3">
          <h3 className="text-lg font-display text-destructive">
            Overdue Checkouts
          </h3>
          <div className="space-y-2">
            {overdue.map((co) => (
              <div
                key={co.checkout_id}
                className="bg-white rounded-xl border border-border p-3 flex flex-wrap items-center justify-between gap-3"
              >
                <div className="text-sm">
                  <span className="font-semibold text-primary">
                    {typeof co.tool === 'string'
                      ? co.tool
                      : co.tool?.asset_code}
                  </span>{' '}
                  ·{' '}
                  {typeof co.farmer === 'string'
                    ? co.farmer
                    : `${co.farmer?.name} (${co.farmer?.phone})`}
                  <div className="text-xs text-muted-foreground">
                    Due: {formatIstDateTime(co.due_at)}
                    {co.days_late != null ? ` · ${co.days_late} days late` : ''}
                    {co.village ? ` · ${co.village}` : ''}
                  </div>
                </div>
                {canTransact && (
                  <button
                    type="button"
                    onClick={() => setReturnTarget(co)}
                    className="px-3 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-medium"
                  >
                    Process Return
                  </button>
                )}
              </div>
            ))}
          </div>

          {returnTarget && canTransact && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                returnMutation.mutate()
              }}
              className="bg-white rounded-xl border-2 border-primary/30 p-4 grid grid-cols-1 sm:grid-cols-4 gap-3 items-end"
            >
              <div>
                <label className="block text-xs font-medium mb-1">
                  Return Condition
                </label>
                <select
                  value={condition}
                  onChange={(e) => setCondition(e.target.value)}
                  className="w-full"
                >
                  <option value="GOOD">Good</option>
                  <option value="MINOR_WEAR">Minor Wear</option>
                  <option value="DAMAGED">Damaged</option>
                  <option value="LOST">Lost</option>
                </select>
              </div>
              <div className="sm:col-span-2">
                <label className="block text-xs font-medium mb-1">Notes</label>
                <input
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Condition notes (e.g. cracked tank)"
                  className="w-full"
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="submit"
                  disabled={returnMutation.isPending}
                  className="flex-1 bg-primary text-primary-foreground py-2 rounded-lg text-xs font-medium"
                >
                  Settle
                </button>
                <button
                  type="button"
                  onClick={() => setReturnTarget(null)}
                  className="px-3 py-2 border border-border rounded-lg text-xs"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}
        </section>
      )}

      {isLoading && <LoadingCard />}
      {error && <ErrorBanner error={error} onRetry={() => refetch()} />}

      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-3">
        {tools.map((t) => (
          <div
            key={t.id}
            className="bg-white rounded-2xl border border-border p-3.5 space-y-1.5 shadow-soft"
          >
            <span className="font-display text-lg text-primary">
              {t.asset_code}
            </span>
            <div className="text-xs text-muted-foreground">
              {t.tool_type_label || t.tool_type.replace(/_/g, ' ')}
            </div>
            <div className="flex items-center justify-between pt-1">
              <StatusChip status={t.status} />
              <span className="text-[11px] text-muted-foreground">
                {formatINR(t.deposit)}
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
