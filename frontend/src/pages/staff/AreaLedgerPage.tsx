import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  Calculator,
  CheckCircle2,
  MapPin,
  Ruler,
  Scale,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import { ErrorBanner, LoadingCard, PageHeader } from '@/components/ui/DataUI'

interface AreaJobRow {
  id: number
  booking_id: number
  status: string
  farmer: { name: string }
  field: { label?: string; village: string | null }
  service: { name: string; code: string }
  claimed_area_acres: string | null
  claimed_area_value: string | null
  claimed_unit: string | null
  measured_area_acres: string | null
  measured_effective_acres: string | null
  billed_area_acres: string | null
  final_area_acres: string | null
  area_source: string | null
  effective_source: string
  tolerance_pct: string | null
  effective_tolerance_pct: string
  diff_acres: string | null
  diff_pct: string | null
  band_low_acres: string | null
  band_high_acres: string | null
  area_dispute: boolean
  discrepancy_flag: boolean
  dispute_note: string
  gps_track_summary: {
    points?: number
    path_length_m?: number
    implement_width_m?: number
  } | null
}

interface OverviewResp {
  summary: {
    tolerance_pct: string
    total_tracked: number
    pending_disputes: number
    flagged_total: number
    within_tolerance: number
    recent_variance_acres: string
  }
  results: AreaJobRow[]
}

interface VillageOption {
  id: number
  name: string
  bigha_acres: string | null
}

function ToleranceBar({
  claimed,
  measured,
  low,
  high,
  flagged,
}: {
  claimed: number
  measured: number
  low: number
  high: number
  flagged: boolean
}) {
  const maxVal = Math.max(claimed, high, measured, 1) * 1.15
  const pct = (v: number) =>
    `${Math.max(0, Math.min(100, (v / maxVal) * 100))}%`
  const bandLeft = (low / maxVal) * 100
  const bandWidth = Math.max(4, ((high - low) / maxVal) * 100)

  return (
    <div className="space-y-1 min-w-[150px]">
      <div className="relative h-2.5 rounded-full bg-muted overflow-visible">
        <div
          className="absolute top-0 bottom-0 rounded-full bg-primary/20 border border-primary/40"
          style={{ left: `${bandLeft}%`, width: `${bandWidth}%` }}
          title={`Measured ±tolerance band: ${low.toFixed(2)}–${high.toFixed(2)} ac`}
        />
        <div
          className="absolute -top-0.5 w-1.5 h-3.5 rounded-sm bg-primary -translate-x-1/2"
          style={{ left: pct(measured) }}
          title={`Measured: ${measured.toFixed(2)} ac`}
        />
        <div
          className={`absolute -top-1 w-2.5 h-4.5 rounded-full border-2 border-white shadow -translate-x-1/2 ${
            flagged ? 'bg-red-600' : 'bg-emerald-600'
          }`}
          style={{ left: pct(claimed), height: '14px', top: '-2px' }}
          title={`Claimed: ${claimed.toFixed(2)} ac`}
        />
      </div>
      <div className="flex justify-between text-[10px] text-muted-foreground">
        <span>
          Band {low.toFixed(2)}–{high.toFixed(2)} ac
        </span>
        <span
          className={
            flagged
              ? 'text-red-700 font-semibold'
              : 'text-emerald-700 font-medium'
          }
        >
          {flagged ? 'Out of band' : 'OK'}
        </span>
      </div>
    </div>
  )
}

export default function AreaLedgerPage() {
  const qc = useQueryClient()
  const [tab, setTab] = useState<'disputes' | 'all'>('disputes')
  const [showSim, setShowSim] = useState(true)

  // Interactive simulator state
  const [simVillageId, setSimVillageId] = useState('')
  const [simClaimedVal, setSimClaimedVal] = useState('12')
  const [simClaimedUnit, setSimClaimedUnit] = useState<
    'BIGHA' | 'ACRE' | 'HECTARE'
  >('BIGHA')
  const [simMeasured, setSimMeasured] = useState('4.10')
  const [simSource, setSimSource] = useState<'gps' | 'manual' | 'estimate'>(
    'gps'
  )

  // Resolve modal state
  const [resolveTarget, setResolveTarget] = useState<AreaJobRow | null>(null)
  const [finalArea, setFinalArea] = useState('')
  const [resolveReason, setResolveReason] = useState('')
  const [resolveError, setResolveError] = useState<string | null>(null)

  const overview = useQuery({
    queryKey: ['area-ledger-overview'],
    queryFn: () => apiJson<OverviewResp>('/api/v1/area-ledger/overview'),
  })

  const { data: villages = [] } = useQuery({
    queryKey: ['villages-area-ledger'],
    queryFn: () => apiJson<VillageOption[]>('/api/v1/villages'),
  })

  const resolveMutation = useMutation({
    mutationFn: () =>
      apiJson<{ invoice?: { invoice_no?: string; total?: string } }>(
        `/api/v1/jobs/${resolveTarget?.id}/resolve`,
        {
          method: 'POST',
          body: JSON.stringify({
            final_area_acres: finalArea.trim(),
            reason: resolveReason.trim(),
          }),
        }
      ),
    onSuccess: (res) => {
      const invText = res?.invoice?.invoice_no
        ? ` · Invoice ${res.invoice.invoice_no}`
        : ''
      toast.success(`Dispute resolved & billed${invText}`)
      setResolveTarget(null)
      setFinalArea('')
      setResolveReason('')
      setResolveError(null)
      void qc.invalidateQueries({ queryKey: ['area-ledger-overview'] })
      void qc.invalidateQueries({ queryKey: ['jobs'] })
      void qc.invalidateQueries({ queryKey: ['invoices'] })
      void qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => {
      const msg = getErrorMessage(err)
      setResolveError(msg)
      toast.error(msg)
    },
  })

  const summary = overview.data?.summary
  const tolPct = Number(summary?.tolerance_pct || 10)
  const allRows = useMemo(
    () => overview.data?.results || [],
    [overview.data?.results]
  )
  const disputeRows = useMemo(
    () => allRows.filter((j) => j.area_dispute || j.discrepancy_flag),
    [allRows]
  )
  const visibleRows = tab === 'disputes' ? disputeRows : allRows

  // Live simulator math
  const selectedVillage = villages.find((v) => String(v.id) === simVillageId)
  const bighaFactor = Number(selectedVillage?.bigha_acres || 0.25)
  const rawClaim = Number(simClaimedVal) || 0
  const simClaimedAcres =
    simClaimedUnit === 'BIGHA'
      ? rawClaim * bighaFactor
      : simClaimedUnit === 'HECTARE'
        ? rawClaim * 2.47105
        : rawClaim
  const simMeasuredAcres = Number(simMeasured) || 0
  const simDiffPct =
    simClaimedAcres > 0 && simMeasuredAcres > 0
      ? ((simMeasuredAcres - simClaimedAcres) / simClaimedAcres) * 100
      : 0
  const simAbsPct = Math.abs(simDiffPct)
  const simFlagged =
    simClaimedAcres > 0 && simMeasuredAcres > 0 && simAbsPct > tolPct
  const simBandLow = simMeasuredAcres * (1 - tolPct / 100)
  const simBandHigh = simMeasuredAcres * (1 + tolPct / 100)

  return (
    <div className="space-y-5">
      <PageHeader
        title="Area Ledger"
        subtitle={`Claimed vs measured vs billed area with village bigha conversion and an honest ±${tolPct}% tolerance band.`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setShowSim((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-full border border-primary bg-white px-3.5 py-1.5 text-xs font-semibold text-primary hover:bg-secondary/60"
            >
              <Calculator size={14} />{' '}
              {showSim ? 'Hide Simulator' : 'Try Tolerance Simulator'}
            </button>
            <div className="inline-flex rounded-full bg-white border border-border p-1 shadow-sm">
              {(
                [
                  ['disputes', `Disputes (${disputeRows.length})`],
                  ['all', `All Tracked (${allRows.length})`],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setTab(key)}
                  className={`px-4 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                    tab === key
                      ? 'bg-primary text-primary-foreground shadow-sm'
                      : 'text-foreground hover:bg-muted/60'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        }
      />

      {/* KPI cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white rounded-2xl border border-border p-4 shadow-soft">
          <div className="text-xs text-muted-foreground">Pending Review</div>
          <div className="font-display text-3xl text-red-700 mt-1">
            {summary?.pending_disputes ?? 0}
          </div>
          <div className="text-[11px] text-muted-foreground mt-0.5">
            Bills held in draft
          </div>
        </div>
        <div className="bg-white rounded-2xl border border-border p-4 shadow-soft">
          <div className="text-xs text-muted-foreground">Within Tolerance</div>
          <div className="font-display text-3xl text-emerald-700 mt-1">
            {summary?.within_tolerance ?? 0}
          </div>
          <div className="text-[11px] text-muted-foreground mt-0.5">
            Auto-cleared for billing
          </div>
        </div>
        <div className="bg-white rounded-2xl border border-border p-4 shadow-soft">
          <div className="text-xs text-muted-foreground">Tolerance Rule</div>
          <div className="font-display text-3xl text-primary mt-1">
            ±{tolPct}%
          </div>
          <div className="text-[11px] text-muted-foreground mt-0.5">
            Configurable in Settings
          </div>
        </div>
        <div className="bg-white rounded-2xl border border-border p-4 shadow-soft">
          <div className="text-xs text-muted-foreground">Recent Variance</div>
          <div className="font-display text-3xl text-primary mt-1">
            {summary?.recent_variance_acres ?? '0.00'} ac
          </div>
          <div className="text-[11px] text-muted-foreground mt-0.5">
            Across {summary?.total_tracked ?? 0} jobs
          </div>
        </div>
      </div>

      {/* Interactive Tolerance Simulator */}
      {showSim && (
        <section className="bg-white rounded-2xl border border-primary/25 shadow-soft p-5 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-secondary text-primary flex items-center justify-center">
                <Scale size={18} />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-primary">
                  Interactive Tolerance Check Simulator
                </h2>
                <p className="text-xs text-muted-foreground">
                  Demonstrates per-village bigha conversion and why GPS
                  measurements show an honest ±{tolPct}% band — never false
                  precision.
                </p>
              </div>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
                simFlagged
                  ? 'bg-red-50 border-red-200 text-red-700'
                  : 'bg-emerald-50 border-emerald-200 text-emerald-700'
              }`}
            >
              {simFlagged ? (
                <AlertTriangle size={13} />
              ) : (
                <CheckCircle2 size={13} />
              )}
              {simFlagged
                ? 'Hold Bill in Draft (Dispute)'
                : 'Auto-Bill Measured Area'}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
            <div>
              <label className="block text-xs font-medium mb-1">
                Village (bigha factor)
              </label>
              <select
                value={simVillageId}
                onChange={(e) => setSimVillageId(e.target.value)}
                className="w-full"
              >
                <option value="">Indore default (0.25 ac/bigha)</option>
                {villages.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name} ({v.bigha_acres || '0.2500'} ac)
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">
                Farmer Claimed
              </label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={simClaimedVal}
                  onChange={(e) => setSimClaimedVal(e.target.value)}
                  className="w-20"
                />
                <select
                  value={simClaimedUnit}
                  onChange={(e) =>
                    setSimClaimedUnit(
                      e.target.value as 'BIGHA' | 'ACRE' | 'HECTARE'
                    )
                  }
                  className="flex-1"
                >
                  <option value="BIGHA">Bigha</option>
                  <option value="ACRE">Acre</option>
                  <option value="HECTARE">Hectare</option>
                </select>
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">
                Measured (acres)
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={simMeasured}
                onChange={(e) => setSimMeasured(e.target.value)}
                className="w-full"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Source</label>
              <select
                value={simSource}
                onChange={(e) =>
                  setSimSource(e.target.value as 'gps' | 'manual' | 'estimate')
                }
                className="w-full"
              >
                <option value="gps">GPS Walk (approx)</option>
                <option value="manual">Manual Tape</option>
                <option value="estimate">Operator Estimate</option>
              </select>
            </div>
            <div className="rounded-xl bg-muted/40 border border-border px-3 py-2 text-xs space-y-0.5">
              <div>
                Claimed:{' '}
                <strong className="text-foreground">
                  {simClaimedAcres.toFixed(2)} ac
                </strong>
              </div>
              <div>
                Diff:{' '}
                <strong
                  className={simFlagged ? 'text-red-700' : 'text-emerald-700'}
                >
                  {simDiffPct >= 0 ? '+' : ''}
                  {simDiffPct.toFixed(1)}%
                </strong>
              </div>
            </div>
          </div>

          {simClaimedAcres > 0 && simMeasuredAcres > 0 && (
            <div className="pt-1">
              <ToleranceBar
                claimed={simClaimedAcres}
                measured={simMeasuredAcres}
                low={simBandLow}
                high={simBandHigh}
                flagged={simFlagged}
              />
            </div>
          )}
        </section>
      )}

      {overview.isLoading && <LoadingCard label="Loading area ledger..." />}
      {overview.error && (
        <ErrorBanner
          error={overview.error}
          onRetry={() => void overview.refetch()}
        />
      )}

      {/* Main ledger table */}
      <section className="bg-white rounded-2xl border border-border shadow-soft overflow-hidden">
        <div className="px-5 py-4 border-b border-border flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Ruler size={18} className="text-primary" />
            <h2 className="font-semibold text-primary">
              {tab === 'disputes'
                ? 'Disputes & Flagged Variances'
                : 'All Tracked Area Jobs'}
            </h2>
          </div>
          <span className="text-xs text-muted-foreground">
            Blue pin = measured · Dot = claimed (red if outside ±{tolPct}% band)
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-muted/40 text-left text-xs uppercase text-muted-foreground">
              <tr>
                <th className="p-3.5">Job / Farmer</th>
                <th className="p-3.5">Claimed</th>
                <th className="p-3.5">Measured (±{tolPct}%)</th>
                <th className="p-3.5">Tolerance Check</th>
                <th className="p-3.5">Billed</th>
                <th className="p-3.5">Source</th>
                <th className="p-3.5 text-right">Status / Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {visibleRows.map((j) => {
                const claimedNum = Number(j.claimed_area_acres || 0)
                const measuredNum = Number(j.measured_effective_acres || 0)
                const lowNum = Number(j.band_low_acres || 0)
                const highNum = Number(j.band_high_acres || 0)
                const isFlagged = j.area_dispute || j.discrepancy_flag
                const isPendingDispute = j.status === 'DISPUTED'

                return (
                  <tr
                    key={j.id}
                    className={
                      isPendingDispute ? 'bg-red-50/45' : 'hover:bg-muted/20'
                    }
                  >
                    <td className="p-3.5">
                      <div className="font-semibold text-foreground">
                        Job #{j.id}{' '}
                        <span className="text-xs font-normal text-muted-foreground">
                          · Token #{j.booking_id}
                        </span>
                      </div>
                      <div className="text-xs text-muted-foreground flex items-center gap-1 mt-0.5">
                        {j.farmer.name} · <MapPin size={11} />{' '}
                        {j.field.village || '—'}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {j.service.name}
                      </div>
                    </td>
                    <td className="p-3.5 whitespace-nowrap">
                      <div className="font-semibold">
                        {j.claimed_area_acres ?? '—'} ac
                      </div>
                      {j.claimed_area_value && j.claimed_unit && (
                        <div className="text-[11px] text-muted-foreground">
                          {j.claimed_area_value} {j.claimed_unit}
                        </div>
                      )}
                    </td>
                    <td className="p-3.5 whitespace-nowrap">
                      <div className="font-semibold text-primary">
                        {j.measured_effective_acres ?? '—'} ac
                      </div>
                      {j.diff_pct && (
                        <div
                          className={`text-[11px] font-semibold ${
                            isFlagged ? 'text-red-700' : 'text-emerald-700'
                          }`}
                        >
                          {Number(j.diff_pct) >= 0 ? '+' : ''}
                          {j.diff_pct}% ({j.diff_acres} ac)
                        </div>
                      )}
                    </td>
                    <td className="p-3.5">
                      {claimedNum > 0 && measuredNum > 0 && highNum > 0 ? (
                        <ToleranceBar
                          claimed={claimedNum}
                          measured={measuredNum}
                          low={lowNum}
                          high={highNum}
                          flagged={isFlagged}
                        />
                      ) : (
                        <span className="text-xs text-muted-foreground">—</span>
                      )}
                    </td>
                    <td className="p-3.5 whitespace-nowrap">
                      {j.billed_area_acres || j.final_area_acres ? (
                        <span className="font-semibold text-emerald-700">
                          {j.billed_area_acres || j.final_area_acres} ac
                        </span>
                      ) : (
                        <span className="inline-flex items-center rounded-full bg-amber-100 border border-amber-300 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
                          Held in draft
                        </span>
                      )}
                    </td>
                    <td className="p-3.5">
                      <span className="inline-block rounded-full bg-secondary px-2.5 py-0.5 text-[11px] font-semibold text-primary uppercase">
                        {j.effective_source}
                      </span>
                      {j.gps_track_summary?.points && (
                        <div className="text-[10px] text-muted-foreground mt-0.5">
                          {j.gps_track_summary.points} pts ·{' '}
                          {j.gps_track_summary.path_length_m}m
                        </div>
                      )}
                    </td>
                    <td className="p-3.5 text-right whitespace-nowrap">
                      {isPendingDispute ? (
                        <button
                          type="button"
                          onClick={() => {
                            setResolveTarget(j)
                            setFinalArea(
                              j.measured_effective_acres ||
                                j.claimed_area_acres ||
                                ''
                            )
                            setResolveReason('')
                            setResolveError(null)
                          }}
                          className="rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90"
                        >
                          Resolve Dispute
                        </button>
                      ) : (
                        <span className="inline-flex rounded-full bg-muted px-2.5 py-0.5 text-[11px] font-medium text-foreground">
                          {j.status}
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}
              {!overview.isLoading && visibleRows.length === 0 && (
                <tr>
                  <td
                    colSpan={7}
                    className="p-8 text-center text-muted-foreground"
                  >
                    No area records found for this filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Resolve Dispute modal */}
      {resolveTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
          onClick={() => setResolveTarget(null)}
        >
          <div
            className="w-full max-w-md rounded-2xl bg-white shadow-xl border border-border overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-4 border-b border-border bg-secondary/45 flex items-start justify-between gap-2">
              <div>
                <h3 className="text-base font-semibold text-primary">
                  Resolve Area Dispute — Job #{resolveTarget.id}
                </h3>
                <p className="text-xs text-muted-foreground mt-0.5">
                  {resolveTarget.farmer.name} · Claimed{' '}
                  {resolveTarget.claimed_area_acres} ac vs Measured{' '}
                  {resolveTarget.measured_effective_acres} ac
                </p>
              </div>
              <button
                type="button"
                onClick={() => setResolveTarget(null)}
                className="w-7 h-7 rounded-lg inline-flex items-center justify-center hover:bg-black/10"
              >
                <X size={16} />
              </button>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                resolveMutation.mutate()
              }}
              className="p-5 space-y-4"
            >
              <div>
                <label className="block text-xs font-semibold mb-1">
                  Agreed Final Billed Area (acres) *
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  autoFocus
                  value={finalArea}
                  onChange={(e) => setFinalArea(e.target.value)}
                  className="w-full"
                />
                <div className="flex gap-2 mt-2">
                  {resolveTarget.claimed_area_acres && (
                    <button
                      type="button"
                      onClick={() =>
                        setFinalArea(resolveTarget.claimed_area_acres!)
                      }
                      className="text-[11px] rounded-full border border-border px-2.5 py-0.5 hover:bg-muted"
                    >
                      Use claimed ({resolveTarget.claimed_area_acres} ac)
                    </button>
                  )}
                  {resolveTarget.measured_effective_acres && (
                    <button
                      type="button"
                      onClick={() =>
                        setFinalArea(resolveTarget.measured_effective_acres!)
                      }
                      className="text-[11px] rounded-full border border-border px-2.5 py-0.5 hover:bg-muted"
                    >
                      Use measured ({resolveTarget.measured_effective_acres} ac)
                    </button>
                  )}
                </div>
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1">
                  Resolution Reason (audited, min 10 chars) *
                </label>
                <textarea
                  rows={3}
                  required
                  minLength={10}
                  value={resolveReason}
                  onChange={(e) => setResolveReason(e.target.value)}
                  placeholder="e.g. Verified field boundary jointly with farmer and operator"
                  className="w-full rounded-lg border border-border bg-white px-3 py-2 text-sm focus:border-primary focus:outline-none"
                />
                <div className="text-[11px] text-muted-foreground mt-1">
                  {resolveReason.trim().length}/10 min characters
                </div>
              </div>
              {resolveError && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                  {resolveError}
                </div>
              )}
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setResolveTarget(null)}
                  className="px-4 py-2 rounded-lg border border-border bg-white text-xs font-medium hover:bg-muted"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={
                    resolveMutation.isPending ||
                    resolveReason.trim().length < 10
                  }
                  className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
                >
                  {resolveMutation.isPending
                    ? 'Posting Invoice...'
                    : 'Resolve & Post Invoice'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
