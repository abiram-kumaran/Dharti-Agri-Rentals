import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from 'recharts'
import {
  Download,
  Share2,
  AlertTriangle,
  Plus,
  Landmark,
  Fuel,
} from 'lucide-react'
import { toast } from 'sonner'
import { useAuth } from '@/lib/auth-context'
import { apiJson, authenticatedFetch } from '@/lib/api-client'
import {
  PageHeader,
  LoadingCard,
  ErrorBanner,
  StatusChip,
  formatINR,
} from '@/components/ui/DataUI'

interface MachineRow {
  machine_id: number
  asset_code: string
  machine_type: string
  status: string
  income: string
  cost: string
  profit: string
  worked_hours: string
  available_hours: string
  utilization_pct: string
  is_idle: boolean
}

interface DuesRow {
  village_id: number
  village: string
  bucket_0_30: string
  bucket_31_60: string
  bucket_60_plus: string
  total: string
}

interface AlertRow {
  kind: string
  severity: string
  entity: string
  entity_id: string
  message: string
}

interface DashboardResponse {
  range: string
  from_date: string
  to_date: string
  totals: { income: string; cost: string; profit: string; dues: string }
  machines: MachineRow[]
  idle_machines: string[]
  loss_making_machines: string[]
  dues: {
    results: DuesRow[]
    totals: {
      bucket_0_30: string
      bucket_31_60: string
      bucket_60_plus: string
      total: string
    }
  }
  fuel_anomalies: Array<{
    fuel_log_id: number
    asset_code: string
    litres: string
    litres_per_hour: string | null
    flag_no_job: boolean
    flag_high_consumption: boolean
  }>
  alerts: AlertRow[]
  counts: { active_jobs: number; pending_outbox: number; overdue_tools: number }
}

interface SubsidyRow {
  id: number
  machine: { asset_code: string }
  claim_amount: string
  status: string
  percent: string
}

interface LoanRow {
  id: number
  machine: { asset_code: string }
  emi_amount: string
  due_day: number
  remaining_emis: number
}

export default function DashboardPage() {
  const { user } = useAuth()
  const isOwner = user?.role === 'OWNER'
  const [range, setRange] = useState<'today' | 'week' | 'season'>(
    isOwner ? 'season' : 'today'
  )

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['dashboard', range],
    queryFn: () =>
      apiJson<DashboardResponse>(`/api/v1/reports/dashboard?range=${range}`),
    refetchInterval: 30000,
  })

  const { data: loansResp } = useQuery({
    queryKey: ['loans'],
    queryFn: () => apiJson<{ results: LoanRow[] }>('/api/v1/loans'),
    enabled: isOwner,
  })

  const { data: subsidyResp } = useQuery({
    queryKey: ['subsidy-claims'],
    queryFn: () => apiJson<{ results: SubsidyRow[] }>('/api/v1/subsidy-claims'),
    enabled: isOwner,
  })

  const handleExport = async (metric: string) => {
    try {
      const resp = await authenticatedFetch(
        `/api/v1/reports/export?metric=${encodeURIComponent(metric)}&range=${range}&format=csv`
      )
      if (!resp.ok) throw new Error('Export failed')
      const blob = await resp.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `dharti-${metric}-${range}.csv`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
      toast.success(`Exported ${metric}.csv`)
    } catch {
      toast.error('CSV export failed')
    }
  }

  const handleShare = async () => {
    if (!data) return
    const text = `Dharti Agri Rentals (${range.toUpperCase()}: ${data.from_date} to ${data.to_date})\nIncome: ${formatINR(data.totals.income)}\nCost: ${formatINR(data.totals.cost)}\nProfit: ${formatINR(data.totals.profit)}\nPending Dues: ${formatINR(data.totals.dues)}\nAlerts: ${data.alerts.length} · Idle: ${data.idle_machines.join(', ') || 'None'}`
    try {
      await navigator.clipboard.writeText(text)
      toast.success('Summary copied to clipboard')
    } catch {
      toast.info(text)
    }
  }

  const chartData = (data?.machines || []).map((m) => ({
    name: m.asset_code,
    Income: Number(m.income),
    Cost: Number(m.cost),
    Profit: Number(m.profit),
  }))

  const monthlyEmiTotal = (loansResp?.results || []).reduce(
    (acc, l) => acc + Number(l.emi_amount || 0),
    0
  )
  const subsidyTotal = (subsidyResp?.results || []).reduce(
    (acc, s) => acc + Number(s.claim_amount || 0),
    0
  )

  return (
    <div className="space-y-6">
      <PageHeader
        title={
          isOwner
            ? `नमस्ते, ${user?.name || 'Owner'}`
            : `Operations Command — ${user?.name || 'Manager'}`
        }
        subtitle={
          data
            ? isOwner
              ? `Executive P&L · ${data.from_date} to ${data.to_date}`
              : `Daily dispatch, queue & field follow-up · ${data.from_date} to ${data.to_date}`
            : 'Loading live overview...'
        }
        actions={
          <>
            <div className="inline-flex rounded-full bg-white border border-border p-1">
              {(['today', 'week', 'season'] as const).map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => setRange(r)}
                  className={`px-3 py-1 rounded-full text-xs font-semibold capitalize transition-colors ${
                    range === r
                      ? 'bg-primary text-primary-foreground'
                      : 'text-foreground hover:bg-muted/50'
                  }`}
                >
                  {r}
                </button>
              ))}
            </div>
            {isOwner && (
              <>
                <button
                  type="button"
                  onClick={() => handleExport('machine_pnl')}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-white border border-border text-xs font-medium hover:bg-muted/40"
                >
                  <Download size={14} /> CSV
                </button>
                <button
                  type="button"
                  onClick={handleShare}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-white border border-border text-xs font-medium hover:bg-muted/40"
                >
                  <Share2 size={14} /> Share
                </button>
              </>
            )}
            <Link
              to="/app/bookings/new"
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-medium hover:opacity-90"
            >
              <Plus size={14} /> New Booking
            </Link>
          </>
        }
      />

      {isLoading && <LoadingCard label="Loading dashboard metrics..." />}
      {error && <ErrorBanner error={error} onRetry={() => refetch()} />}

      {data && isOwner && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white rounded-2xl border border-border p-5 shadow-soft">
              <div className="text-xs text-muted-foreground font-medium">
                Total Income
              </div>
              <div className="text-3xl font-display text-primary mt-1">
                {formatINR(data.totals.income)}
              </div>
              <div className="text-xs text-muted-foreground mt-1 capitalize">
                {range} billed revenue
              </div>
            </div>
            <div className="bg-white rounded-2xl border border-border p-5 shadow-soft">
              <div className="text-xs text-muted-foreground font-medium">
                Running Cost (incl. EMIs)
              </div>
              <div className="text-3xl font-display text-foreground mt-1">
                {formatINR(data.totals.cost)}
              </div>
              <div className="text-xs text-muted-foreground mt-1">
                Fuel, service, parts, wages, EMI
              </div>
            </div>
            <div className="bg-white rounded-2xl border border-border p-5 shadow-soft">
              <div className="text-xs text-muted-foreground font-medium">
                Net Profit
              </div>
              <div
                className={`text-3xl font-display mt-1 ${
                  Number(data.totals.profit) >= 0
                    ? 'text-success'
                    : 'text-destructive'
                }`}
              >
                {formatINR(data.totals.profit)}
              </div>
              <div className="text-xs text-muted-foreground mt-1">
                Loss-making: {data.loss_making_machines.join(', ') || 'None'}
              </div>
            </div>
            <div className="bg-white rounded-2xl border border-border p-5 shadow-soft">
              <div className="text-xs text-muted-foreground font-medium">
                Pending Dues
              </div>
              <div className="text-3xl font-display text-destructive mt-1">
                {formatINR(data.totals.dues)}
              </div>
              <div className="text-xs text-muted-foreground mt-1">
                Idle fleet: {data.idle_machines.join(', ') || 'None'}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Link
              to="/app/maintenance"
              className="bg-white rounded-2xl border border-border p-4 shadow-soft hover:border-primary flex items-center justify-between gap-3"
            >
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-secondary flex items-center justify-center text-primary">
                  <Landmark size={18} />
                </div>
                <div>
                  <div className="text-xs text-muted-foreground">
                    Loans &amp; 40% Harvester Subsidy
                  </div>
                  <div className="font-semibold text-sm text-foreground">
                    EMIs: {formatINR(monthlyEmiTotal)}/mo · Subsidy Tracked:{' '}
                    {formatINR(subsidyTotal)}
                  </div>
                </div>
              </div>
              <span className="text-xs font-medium text-primary">Manage →</span>
            </Link>
            <Link
              to="/app/fuel"
              className="bg-white rounded-2xl border border-border p-4 shadow-soft hover:border-destructive flex items-center justify-between gap-3"
            >
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-destructive/10 flex items-center justify-center text-destructive">
                  <Fuel size={18} />
                </div>
                <div>
                  <div className="text-xs text-muted-foreground">
                    Diesel Anomaly Monitor
                  </div>
                  <div className="font-semibold text-sm text-foreground">
                    {data.fuel_anomalies.length} suspicious fills flagged (no
                    job or &gt;1.5× L/h)
                  </div>
                </div>
              </div>
              <span className="text-xs font-medium text-destructive">
                Inspect →
              </span>
            </Link>
          </div>
        </>
      )}

      {data && !isOwner && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Link
            to="/app/jobs"
            className="bg-white rounded-2xl border border-border p-5 shadow-soft hover:border-primary"
          >
            <div className="text-xs text-muted-foreground font-medium">
              Active Field Jobs
            </div>
            <div className="text-3xl font-display text-primary mt-1">
              {data.counts.active_jobs}
            </div>
            <div className="text-xs text-muted-foreground mt-1">
              Monitor &amp; resolve disputes →
            </div>
          </Link>
          <Link
            to="/app/tools"
            className="bg-white rounded-2xl border border-border p-5 shadow-soft hover:border-destructive"
          >
            <div className="text-xs text-muted-foreground font-medium">
              Overdue Tools
            </div>
            <div className="text-3xl font-display text-destructive mt-1">
              {data.counts.overdue_tools}
            </div>
            <div className="text-xs text-muted-foreground mt-1">
              Sprayers &amp; pumps pending return →
            </div>
          </Link>
          <Link
            to="/app/messages"
            className="bg-white rounded-2xl border border-border p-5 shadow-soft hover:border-primary"
          >
            <div className="text-xs text-muted-foreground font-medium">
              Pending Hindi Messages
            </div>
            <div className="text-3xl font-display text-foreground mt-1">
              {data.counts.pending_outbox}
            </div>
            <div className="text-xs text-muted-foreground mt-1">
              WhatsApp outbox queue →
            </div>
          </Link>
          <Link
            to="/app/billing"
            className="bg-white rounded-2xl border border-border p-5 shadow-soft hover:border-primary"
          >
            <div className="text-xs text-muted-foreground font-medium">
              Village Dues to Collect
            </div>
            <div className="text-3xl font-display text-destructive mt-1">
              {formatINR(data.totals.dues)}
            </div>
            <div className="text-xs text-muted-foreground mt-1">
              Collect cash/UPI &amp; send reminders →
            </div>
          </Link>
        </div>
      )}

      {data && (
        <>
          <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
            {isOwner ? (
              <div className="xl:col-span-2 bg-white rounded-2xl border border-border p-5 shadow-soft">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                  <h3 className="text-lg font-display text-primary">
                    Machine Income vs Cost
                  </h3>
                  <span className="text-xs text-muted-foreground">
                    Idle: {data.idle_machines.join(', ') || 'None'}
                  </span>
                </div>
                <div className="h-64 w-full min-w-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={chartData}
                      margin={{ top: 8, right: 12, left: 0, bottom: 8 }}
                    >
                      <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip formatter={(v: number) => formatINR(v)} />
                      <Legend />
                      <Bar
                        dataKey="Income"
                        fill="#0F3C65"
                        radius={[6, 6, 0, 0]}
                      />
                      <Bar
                        dataKey="Cost"
                        fill="#D97236"
                        radius={[6, 6, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            ) : (
              <div className="xl:col-span-2 bg-white rounded-2xl border border-border p-5 shadow-soft">
                <h3 className="text-lg font-display text-primary mb-3">
                  Quick Operations Actions
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <Link
                    to="/app/intake"
                    className="border border-border rounded-xl p-4 hover:bg-secondary/50 transition-colors"
                  >
                    <div className="font-semibold text-sm text-primary">
                      Intake Inbox
                    </div>
                    <p className="text-xs text-muted-foreground mt-1">
                      Convert missed calls &amp; WhatsApp voice notes to
                      bookings.
                    </p>
                  </Link>
                  <Link
                    to="/app/bookings/new"
                    className="border border-border rounded-xl p-4 hover:bg-secondary/50 transition-colors"
                  >
                    <div className="font-semibold text-sm text-primary">
                      New / Group Booking
                    </div>
                    <p className="text-xs text-muted-foreground mt-1">
                      Single farmer or Sarpanch 20-family batch booking.
                    </p>
                  </Link>
                  <Link
                    to="/app/schedule"
                    className="border border-border rounded-xl p-4 hover:bg-secondary/50 transition-colors"
                  >
                    <div className="font-semibold text-sm text-primary">
                      Schedule Board
                    </div>
                    <p className="text-xs text-muted-foreground mt-1">
                      Apply weather holds, check leave blocks, run allocator.
                    </p>
                  </Link>
                  <Link
                    to="/app/tools"
                    className="border border-border rounded-xl p-4 hover:bg-secondary/50 transition-colors"
                  >
                    <div className="font-semibold text-sm text-primary">
                      Tools Counter
                    </div>
                    <p className="text-xs text-muted-foreground mt-1">
                      Check out sprayers/pumps (₹1,000 deposit) &amp; settle
                      late returns.
                    </p>
                  </Link>
                </div>
              </div>
            )}

            <div className="bg-white rounded-2xl border border-border p-5 shadow-soft">
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-lg font-display text-primary flex items-center gap-1.5">
                  <AlertTriangle size={18} className="text-warning" />{' '}
                  Operational Alerts
                </h3>
                <span className="text-xs font-semibold bg-secondary px-2 py-0.5 rounded-full">
                  {data.alerts.length}
                </span>
              </div>
              <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
                {data.alerts.length === 0 && (
                  <p className="text-sm text-muted-foreground">
                    All clear — no open alerts.
                  </p>
                )}
                {data.alerts.map((a, idx) => (
                  <div
                    key={`${a.kind}-${a.entity_id}-${idx}`}
                    className="border border-border rounded-xl p-3 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-foreground">
                        {a.kind.replace(/_/g, ' ')}
                      </span>
                      <StatusChip status={a.severity} />
                    </div>
                    <p className="text-muted-foreground">{a.message}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="bg-white rounded-2xl border border-border p-5 shadow-soft">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
              <h3 className="text-lg font-display text-primary">
                Dues by Village (Aging)
              </h3>
              <Link
                to="/app/billing"
                className="text-xs font-medium text-primary hover:underline"
              >
                Open Billing →
              </Link>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-left text-xs text-muted-foreground">
                    <th className="py-2 pr-3">Village</th>
                    <th className="py-2 px-3 text-right">0–30 days</th>
                    <th className="py-2 px-3 text-right">31–60 days</th>
                    <th className="py-2 px-3 text-right">60+ days</th>
                    <th className="py-2 pl-3 text-right">Total</th>
                  </tr>
                </thead>
                <tbody>
                  {data.dues.results.slice(0, 12).map((row) => (
                    <tr
                      key={row.village_id}
                      className="border-b border-border/50 last:border-0"
                    >
                      <td className="py-2 pr-3 font-medium">{row.village}</td>
                      <td className="py-2 px-3 text-right">
                        {formatINR(row.bucket_0_30)}
                      </td>
                      <td className="py-2 px-3 text-right">
                        {formatINR(row.bucket_31_60)}
                      </td>
                      <td className="py-2 px-3 text-right text-destructive font-medium">
                        {formatINR(row.bucket_60_plus)}
                      </td>
                      <td className="py-2 pl-3 text-right font-semibold">
                        {formatINR(row.total)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
