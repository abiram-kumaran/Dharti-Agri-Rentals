import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Bell, IndianRupee, CheckCircle2 } from 'lucide-react'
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

interface InvoiceRow {
  id: number
  invoice_no: string
  farmer: { id: number; name: string; phone: string; village?: string }
  issue_date: string
  due_date: string
  total: string
  paid_total: string
  balance_due: string
  status: string
}

interface OperatorOpt {
  id: number
  name: string
  hourly_wage: string
}

interface PaySummary {
  operator: { id: number; name: string; hourly_wage: string }
  period: string
  total_hours: string
  total_amount: string
  unpaid_amount: string
  entries: Array<{
    id: number
    job_id: number
    hours: string
    rate: string
    amount: string
    paid_on: string | null
  }>
}

function currentPeriod(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

export default function BillingPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const isOwner = user?.role === 'OWNER'

  const [tab, setTab] = useState<'invoices' | 'payroll'>('invoices')
  const [statusFilter, setStatusFilter] = useState('')
  const [payTarget, setPayTarget] = useState<InvoiceRow | null>(null)
  const [amount, setAmount] = useState('')
  const [method, setMethod] = useState<'CASH' | 'UPI'>('CASH')
  const [reference, setReference] = useState('')

  const [selectedOpId, setSelectedOpId] = useState('')
  const [period, setPeriod] = useState(currentPeriod())

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['invoices', statusFilter],
    queryFn: () =>
      apiJson<{ count: number; results: InvoiceRow[] }>(
        `/api/v1/invoices?page_size=50${statusFilter ? `&status=${statusFilter}` : ''}`
      ),
    enabled: tab === 'invoices',
  })

  const { data: operators = [] } = useQuery({
    queryKey: ['operators'],
    queryFn: () => apiJson<OperatorOpt[]>('/api/v1/operators'),
    enabled: tab === 'payroll',
  })

  const opId = selectedOpId || String(operators[0]?.id || '')

  const { data: paySummary, isLoading: payLoading } = useQuery({
    queryKey: ['operator-pay', opId, period],
    queryFn: () =>
      apiJson<PaySummary>(`/api/v1/operators/${opId}/pay?period=${period}`),
    enabled: tab === 'payroll' && !!opId,
  })

  const payMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/payments', {
        method: 'POST',
        body: JSON.stringify({
          invoice_id: payTarget?.id,
          amount: amount.trim(),
          method,
          reference: method === 'UPI' ? reference.trim() : '',
          idempotency_key: crypto.randomUUID(),
        }),
      }),
    onSuccess: () => {
      toast.success('Payment recorded & ledger updated')
      setPayTarget(null)
      setAmount('')
      setReference('')
      void qc.invalidateQueries({ queryKey: ['invoices'] })
      void qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const reminderMutation = useMutation({
    mutationFn: (id: number) =>
      apiJson(`/api/v1/invoices/${id}/send-reminder`, {
        method: 'POST',
        body: JSON.stringify({}),
      }),
    onSuccess: () => {
      toast.success('Hindi payment reminder queued in Outbox')
      void qc.invalidateQueries({ queryKey: ['outbox'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const markPaidMutation = useMutation({
    mutationFn: () =>
      apiJson(`/api/v1/operators/${opId}/pay/mark-paid`, {
        method: 'POST',
        body: JSON.stringify({ period }),
      }),
    onSuccess: () => {
      toast.success('Operator payroll marked as PAID')
      void qc.invalidateQueries({ queryKey: ['operator-pay', opId, period] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const rows = data?.results || []

  return (
    <div className="space-y-5">
      <PageHeader
        title="Billing & Operator Payroll"
        subtitle="Agricultural hire SAC 9986 (0% GST) · immutable append-only ledger · operator payouts."
        actions={
          <div className="inline-flex rounded-full bg-white border border-border p-1">
            <button
              type="button"
              onClick={() => setTab('invoices')}
              className={`px-3.5 py-1 rounded-full text-xs font-semibold ${
                tab === 'invoices'
                  ? 'bg-primary text-primary-foreground'
                  : 'text-foreground'
              }`}
            >
              Farmer Invoices
            </button>
            <button
              type="button"
              onClick={() => setTab('payroll')}
              className={`px-3.5 py-1 rounded-full text-xs font-semibold ${
                tab === 'payroll'
                  ? 'bg-primary text-primary-foreground'
                  : 'text-foreground'
              }`}
            >
              Operator Payroll
            </button>
          </div>
        }
      />

      {tab === 'invoices' && (
        <>
          <div className="flex flex-wrap gap-2">
            {['', 'UNPAID', 'PARTIAL', 'PAID'].map((st) => (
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

          {payTarget && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                payMutation.mutate()
              }}
              className="bg-secondary/60 border border-primary/30 rounded-2xl p-4 grid grid-cols-1 sm:grid-cols-5 gap-3 items-end"
            >
              <div className="sm:col-span-5 text-sm font-semibold text-primary">
                Record Payment — {payTarget.invoice_no} (
                {payTarget.farmer?.name}) · Balance due:{' '}
                {formatINR(payTarget.balance_due)}
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">
                  Amount (₹)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  max={payTarget.balance_due}
                  required
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  className="w-full"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Method</label>
                <select
                  value={method}
                  onChange={(e) => setMethod(e.target.value as 'CASH' | 'UPI')}
                  className="w-full"
                >
                  <option value="CASH">Cash</option>
                  <option value="UPI">UPI</option>
                </select>
              </div>
              <div className="sm:col-span-2">
                <label className="block text-xs font-medium mb-1">
                  UPI Reference {method === 'UPI' ? '(required)' : '(optional)'}
                </label>
                <input
                  type="text"
                  required={method === 'UPI'}
                  value={reference}
                  onChange={(e) => setReference(e.target.value)}
                  placeholder={method === 'UPI' ? 'UTR / UPI Ref' : '—'}
                  className="w-full"
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="submit"
                  disabled={payMutation.isPending}
                  className="flex-1 bg-primary text-primary-foreground py-2 rounded-lg text-xs font-medium"
                >
                  Pay
                </button>
                <button
                  type="button"
                  onClick={() => setPayTarget(null)}
                  className="px-3 py-2 bg-white border border-border rounded-lg text-xs"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          {isLoading && <LoadingCard />}
          {error && <ErrorBanner error={error} onRetry={() => refetch()} />}

          <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-foreground">
                  <th className="p-3">Invoice</th>
                  <th className="p-3">Farmer</th>
                  <th className="p-3">Issue / Due</th>
                  <th className="p-3 text-right">Total</th>
                  <th className="p-3 text-right">Paid</th>
                  <th className="p-3 text-right">Balance</th>
                  <th className="p-3">Status</th>
                  <th className="p-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((inv) => (
                  <tr
                    key={inv.id}
                    className="border-b border-border/50 last:border-0"
                  >
                    <td className="p-3 font-mono text-xs font-semibold text-primary">
                      {inv.invoice_no}
                    </td>
                    <td className="p-3">
                      <div className="font-medium">{inv.farmer?.name}</div>
                      <div className="text-xs text-muted-foreground">
                        {inv.farmer?.phone}
                      </div>
                    </td>
                    <td className="p-3 text-xs whitespace-nowrap">
                      {inv.issue_date} → {inv.due_date}
                    </td>
                    <td className="p-3 text-right">{formatINR(inv.total)}</td>
                    <td className="p-3 text-right text-success">
                      {formatINR(inv.paid_total)}
                    </td>
                    <td className="p-3 text-right font-semibold text-destructive">
                      {formatINR(inv.balance_due)}
                    </td>
                    <td className="p-3">
                      <StatusChip status={inv.status} />
                    </td>
                    <td className="p-3 text-right whitespace-nowrap">
                      {inv.status !== 'PAID' && (
                        <div className="inline-flex gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setPayTarget(inv)
                              setAmount(inv.balance_due)
                            }}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-primary text-primary-foreground text-xs font-medium"
                          >
                            <IndianRupee size={12} /> Pay
                          </button>
                          <button
                            type="button"
                            onClick={() => reminderMutation.mutate(inv.id)}
                            className="p-1.5 rounded-lg border border-border hover:bg-secondary/60"
                            title="Queue Hindi reminder"
                          >
                            <Bell size={13} />
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {tab === 'payroll' && (
        <div className="space-y-4">
          <div className="bg-white rounded-2xl border border-border p-4 flex flex-wrap items-end gap-3 shadow-soft">
            <div>
              <label className="block text-xs font-medium mb-1">Operator</label>
              <select
                value={opId}
                onChange={(e) => setSelectedOpId(e.target.value)}
              >
                {operators.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name} ({formatINR(o.hourly_wage)}/h)
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">
                Month (YYYY-MM)
              </label>
              <input
                type="month"
                value={period}
                onChange={(e) => setPeriod(e.target.value)}
              />
            </div>
            {!isOwner && (
              <span className="text-xs text-muted-foreground ml-auto">
                Owner approval required to mark payroll paid.
              </span>
            )}
            {isOwner && paySummary && Number(paySummary.unpaid_amount) > 0 && (
              <button
                type="button"
                disabled={markPaidMutation.isPending}
                onClick={() => markPaidMutation.mutate()}
                className="ml-auto inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-success text-white text-xs font-semibold"
              >
                <CheckCircle2 size={14} /> Mark{' '}
                {formatINR(paySummary.unpaid_amount)} Paid
              </button>
            )}
          </div>

          {payLoading && <LoadingCard label="Loading operator timesheet..." />}
          {paySummary && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div className="bg-white rounded-2xl border border-border p-4">
                <div className="text-xs text-muted-foreground">Total Hours</div>
                <div className="text-3xl font-display text-primary mt-1">
                  {paySummary.total_hours} h
                </div>
              </div>
              <div className="bg-white rounded-2xl border border-border p-4">
                <div className="text-xs text-muted-foreground">
                  Total Earned
                </div>
                <div className="text-3xl font-display text-foreground mt-1">
                  {formatINR(paySummary.total_amount)}
                </div>
              </div>
              <div className="bg-white rounded-2xl border border-border p-4">
                <div className="text-xs text-muted-foreground">
                  Unpaid Balance
                </div>
                <div className="text-3xl font-display text-destructive mt-1">
                  {formatINR(paySummary.unpaid_amount)}
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
