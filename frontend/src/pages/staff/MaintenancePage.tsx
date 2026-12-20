import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Wrench, AlertTriangle } from 'lucide-react'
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

interface DueRow {
  machine_id: number
  asset_code: string
  machine_type: string
  status: string
  level: string
  engine_hours: string
  last_service_hours: string
  service_interval_hours: string | null
  hours_since_service: string
  remaining_hours: string | null
}

interface BreakdownRow {
  id: number
  machine: { asset_code: string; id: number } | string
  description: string
  status: string
  reported_at: string
  required_part?: { name: string; qty_on_hand: number } | null
}

interface PartRow {
  id: number
  name: string
  part_no: string
  qty_on_hand: number
  reorder_level: number
  unit_cost: string
  low_stock: boolean
}

interface SubsidyRow {
  id: number
  machine: { asset_code: string }
  scheme: string
  percent: string
  eligible_cost: string
  claim_amount: string
  cap_note: string
  status: string
  filed_on: string | null
}

interface LoanRow {
  id: number
  machine: { asset_code: string }
  emi_amount: string
  due_day: number
  remaining_emis: number
}

interface VillageOption {
  id: number
  name: string
}

export default function MaintenancePage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const isOwner = user?.role === 'OWNER'
  const canSeeFinance = user?.role === 'OWNER' || user?.role === 'MANAGER'
  const canAddAssets = user?.role === 'OWNER' || user?.role === 'MANAGER'

  const [tab, setTab] = useState<'due' | 'breakdowns' | 'parts' | 'finance'>(
    'due'
  )
  const [lowStockOnly, setLowStockOnly] = useState(false)

  // Add Machine CTA form (OWNER / MANAGER only)
  const [showAddMachine, setShowAddMachine] = useState(false)
  const [mAssetCode, setMAssetCode] = useState('')
  const [mKind, setMKind] = useState<
    'POWER_UNIT' | 'IMPLEMENT' | 'SELF_PROPELLED'
  >('POWER_UNIT')
  const [mType, setMType] = useState<
    'TRACTOR' | 'ROTAVATOR' | 'SEED_DRILL' | 'COMBINE' | 'STRAW_REAPER'
  >('TRACTOR')
  const [mEngineHours, setMEngineHours] = useState('0')
  const [mIntervalHours, setMIntervalHours] = useState('250')
  const [mVillageId, setMVillageId] = useState('')

  // Service record form
  const [serviceTarget, setServiceTarget] = useState<DueRow | null>(null)
  const [svcKind, setSvcKind] = useState<'SCHEDULED' | 'REPAIR'>('SCHEDULED')
  const [svcCost, setSvcCost] = useState('3500')
  const [svcNotes, setSvcNotes] = useState('')

  // Breakdown form
  const [showBdForm, setShowBdForm] = useState(false)
  const [bdMachineId, setBdMachineId] = useState('')
  const [bdDesc, setBdDesc] = useState('')
  const [bdPartId, setBdPartId] = useState('')

  // Add part form
  const [showPartForm, setShowPartForm] = useState(false)
  const [partName, setPartName] = useState('')
  const [partNo, setPartNo] = useState('')
  const [partQty, setPartQty] = useState('5')
  const [partReorder, setPartReorder] = useState('2')
  const [partCost, setPartCost] = useState('500')

  // Use part form
  const [usePartTarget, setUsePartTarget] = useState<PartRow | null>(null)
  const [useMachineId, setUseMachineId] = useState('')
  const [useQty, setUseQty] = useState('1')

  // Subsidy claim form (OWNER only)
  const [subMachineId, setSubMachineId] = useState('')
  const [subScheme, setSubScheme] = useState('SMAM Combine Harvester Subsidy')
  const [subCost, setSubCost] = useState('2200000')
  const [subPercent, setSubPercent] = useState('40')

  const {
    data: dueResp,
    isLoading: dLoading,
    error: dErr,
    refetch: dRefetch,
  } = useQuery({
    queryKey: ['maintenance-due'],
    queryFn: () => apiJson<{ results: DueRow[] }>('/api/v1/maintenance/due'),
  })

  const { data: bdResp } = useQuery({
    queryKey: ['breakdowns'],
    queryFn: () => apiJson<{ results: BreakdownRow[] }>('/api/v1/breakdowns'),
  })

  const { data: partsResp } = useQuery({
    queryKey: ['parts', lowStockOnly],
    queryFn: () =>
      apiJson<{ results: PartRow[] }>(
        lowStockOnly ? '/api/v1/parts/low-stock' : '/api/v1/parts'
      ),
  })

  const { data: subsidyResp } = useQuery({
    queryKey: ['subsidy-claims'],
    queryFn: () => apiJson<{ results: SubsidyRow[] }>('/api/v1/subsidy-claims'),
    enabled: canSeeFinance && tab === 'finance',
  })

  const { data: loansResp } = useQuery({
    queryKey: ['loans'],
    queryFn: () => apiJson<{ results: LoanRow[] }>('/api/v1/loans'),
    enabled: canSeeFinance && tab === 'finance',
  })

  const { data: villages = [] } = useQuery({
    queryKey: ['villages-maintenance'],
    queryFn: () => apiJson<VillageOption[]>('/api/v1/villages'),
    enabled: canAddAssets && showAddMachine,
  })

  const addMachineMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/machines', {
        method: 'POST',
        body: JSON.stringify({
          asset_code: mAssetCode.trim().toUpperCase(),
          kind: mKind,
          machine_type: mType,
          status: 'AVAILABLE',
          engine_hours: mEngineHours.trim() || '0',
          service_interval_hours:
            mKind === 'IMPLEMENT' ? null : mIntervalHours.trim() || '250',
          last_service_hours: mEngineHours.trim() || '0',
          home_village_id: mVillageId ? Number(mVillageId) : null,
        }),
      }),
    onSuccess: () => {
      toast.success('Machine added to fleet')
      setShowAddMachine(false)
      setMAssetCode('')
      setMEngineHours('0')
      setMIntervalHours('250')
      setMVillageId('')
      void qc.invalidateQueries({ queryKey: ['maintenance-due'] })
      void qc.invalidateQueries({ queryKey: ['machines'] })
      void qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const dueRows = dueResp?.results || []
  const poweredRows = dueRows.filter((r) => r.service_interval_hours != null)
  const breakdowns = bdResp?.results || []
  const parts = partsResp?.results || []

  const serviceMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/maintenance/service-records', {
        method: 'POST',
        body: JSON.stringify({
          machine_id: serviceTarget?.machine_id,
          kind: svcKind,
          done_at_hours: serviceTarget?.engine_hours,
          cost: svcCost.trim(),
          notes: svcNotes.trim() || `${svcKind} maintenance logged`,
        }),
      }),
    onSuccess: () => {
      toast.success('Service record saved — due status updated')
      setServiceTarget(null)
      setSvcNotes('')
      void qc.invalidateQueries({ queryKey: ['maintenance-due'] })
      void qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const breakdownMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/breakdowns', {
        method: 'POST',
        body: JSON.stringify({
          machine_id: Number(
            bdMachineId || poweredRows[0]?.machine_id || dueRows[0]?.machine_id
          ),
          description: bdDesc.trim(),
          required_part_id: bdPartId ? Number(bdPartId) : null,
        }),
      }),
    onSuccess: () => {
      toast.success(
        'Breakdown logged — active bookings requeued & mechanic alerted'
      )
      setShowBdForm(false)
      setBdDesc('')
      setBdPartId('')
      void qc.invalidateQueries({ queryKey: ['breakdowns'] })
      void qc.invalidateQueries({ queryKey: ['maintenance-due'] })
      void qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const resolveBdMutation = useMutation({
    mutationFn: (id: number) =>
      apiJson(`/api/v1/breakdowns/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          status: 'RESOLVED',
          reason: 'Repaired and inspected',
        }),
      }),
    onSuccess: () => {
      toast.success(
        'Breakdown resolved — machine back to AVAILABLE & allocator rerun'
      )
      void qc.invalidateQueries({ queryKey: ['breakdowns'] })
      void qc.invalidateQueries({ queryKey: ['machines'] })
      void qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const addPartMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/parts', {
        method: 'POST',
        body: JSON.stringify({
          name: partName.trim(),
          part_no: partNo.trim(),
          qty_on_hand: Number(partQty),
          reorder_level: Number(partReorder),
          unit_cost: partCost.trim(),
        }),
      }),
    onSuccess: () => {
      toast.success('Spare part added')
      setShowPartForm(false)
      setPartName('')
      setPartNo('')
      void qc.invalidateQueries({ queryKey: ['parts'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const usePartMutation = useMutation({
    mutationFn: () =>
      apiJson(`/api/v1/parts/${usePartTarget?.id}/use`, {
        method: 'POST',
        body: JSON.stringify({
          machine_id: Number(
            useMachineId || poweredRows[0]?.machine_id || dueRows[0]?.machine_id
          ),
          qty: Number(useQty),
        }),
      }),
    onSuccess: () => {
      toast.success('Part consumed & stock updated atomically')
      setUsePartTarget(null)
      void qc.invalidateQueries({ queryKey: ['parts'] })
      void qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const restockMutation = useMutation({
    mutationFn: (part: PartRow) =>
      apiJson(`/api/v1/parts/${part.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ qty_on_hand: part.qty_on_hand + 5 }),
      }),
    onSuccess: () => {
      toast.success('Added +5 stock')
      void qc.invalidateQueries({ queryKey: ['parts'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const subsidyMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/subsidy-claims', {
        method: 'POST',
        body: JSON.stringify({
          machine_id: Number(subMachineId || poweredRows[0]?.machine_id),
          scheme: subScheme.trim(),
          eligible_cost: subCost.trim(),
          percent: subPercent.trim(),
          cap_note:
            'Indicative claim; verify MP state/scheme cap before filing',
        }),
      }),
    onSuccess: () => {
      toast.success('Subsidy claim drafted')
      void qc.invalidateQueries({ queryKey: ['subsidy-claims'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  return (
    <div className="space-y-5">
      <PageHeader
        title="Maintenance & Spare Parts"
        subtitle="Engine-hour servicing, breakdown dispatch, parts stock, and fleet readiness."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canAddAssets && (
              <button
                type="button"
                onClick={() => setShowAddMachine((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90"
              >
                <Plus size={14} /> Add Machine
              </button>
            )}
            <div className="inline-flex flex-wrap rounded-full bg-white border border-border p-1">
              {(
                [
                  ['due', 'Service Due'],
                  [
                    'breakdowns',
                    `Breakdowns (${breakdowns.filter((b) => b.status !== 'RESOLVED').length})`,
                  ],
                  ['parts', 'Spare Parts'],
                  ...(canSeeFinance
                    ? [['finance', 'Loans & Subsidy'] as const]
                    : []),
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setTab(key)}
                  className={`px-3.5 py-1 rounded-full text-xs font-semibold ${
                    tab === key
                      ? 'bg-primary text-primary-foreground'
                      : 'text-foreground'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        }
      />

      {canAddAssets && showAddMachine && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            addMachineMutation.mutate()
          }}
          className="bg-white border border-primary/30 rounded-2xl p-4 shadow-sm grid grid-cols-1 sm:grid-cols-6 gap-3 items-end"
        >
          <div className="sm:col-span-6 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-primary">
              Add New Machine / Implement
            </h3>
            <button
              type="button"
              onClick={() => setShowAddMachine(false)}
              className="text-xs text-muted-foreground hover:text-foreground"
            >
              Close
            </button>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">
              Asset Code *
            </label>
            <input
              type="text"
              required
              maxLength={16}
              value={mAssetCode}
              onChange={(e) => setMAssetCode(e.target.value)}
              placeholder="e.g. T-09"
              className="w-full"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Kind</label>
            <select
              value={mKind}
              onChange={(e) =>
                setMKind(
                  e.target.value as
                    'POWER_UNIT' | 'IMPLEMENT' | 'SELF_PROPELLED'
                )
              }
              className="w-full"
            >
              <option value="POWER_UNIT">Power Unit</option>
              <option value="IMPLEMENT">Implement</option>
              <option value="SELF_PROPELLED">Self-Propelled</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">
              Machine Type
            </label>
            <select
              value={mType}
              onChange={(e) =>
                setMType(
                  e.target.value as
                    | 'TRACTOR'
                    | 'ROTAVATOR'
                    | 'SEED_DRILL'
                    | 'COMBINE'
                    | 'STRAW_REAPER'
                )
              }
              className="w-full"
            >
              <option value="TRACTOR">Tractor</option>
              <option value="ROTAVATOR">Rotavator</option>
              <option value="SEED_DRILL">Seed Drill</option>
              <option value="COMBINE">Combine Harvester</option>
              <option value="STRAW_REAPER">Straw Reaper</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">
              Engine Hours
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              value={mEngineHours}
              onChange={(e) => setMEngineHours(e.target.value)}
              className="w-full"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">
              Service Interval (h)
            </label>
            <input
              type="number"
              step="1"
              min="1"
              disabled={mKind === 'IMPLEMENT'}
              value={mIntervalHours}
              onChange={(e) => setMIntervalHours(e.target.value)}
              className="w-full disabled:opacity-50"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">
              Home Village
            </label>
            <select
              value={mVillageId}
              onChange={(e) => setMVillageId(e.target.value)}
              className="w-full"
            >
              <option value="">Unassigned</option>
              {villages.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </div>
          <div className="sm:col-span-6 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowAddMachine(false)}
              className="px-4 py-2 rounded-lg border border-border bg-white text-xs font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={addMachineMutation.isPending}
              className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
            >
              {addMachineMutation.isPending ? 'Saving...' : 'Save Machine'}
            </button>
          </div>
        </form>
      )}

      {tab === 'due' && (
        <>
          {serviceTarget && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                serviceMutation.mutate()
              }}
              className="bg-secondary/60 border border-primary/30 rounded-2xl p-4 grid grid-cols-1 sm:grid-cols-5 gap-3 items-end"
            >
              <div className="sm:col-span-5 text-sm font-semibold text-primary">
                Log Service for {serviceTarget.asset_code} (at{' '}
                {serviceTarget.engine_hours} engine h)
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Kind</label>
                <select
                  value={svcKind}
                  onChange={(e) =>
                    setSvcKind(e.target.value as 'SCHEDULED' | 'REPAIR')
                  }
                  className="w-full"
                >
                  <option value="SCHEDULED">Scheduled (resets interval)</option>
                  <option value="REPAIR">Repair</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">
                  Cost (₹)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  required
                  value={svcCost}
                  onChange={(e) => setSvcCost(e.target.value)}
                  className="w-full"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="block text-xs font-medium mb-1">Notes</label>
                <input
                  type="text"
                  value={svcNotes}
                  onChange={(e) => setSvcNotes(e.target.value)}
                  placeholder="Oil, filters, belt..."
                  className="w-full"
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="submit"
                  disabled={serviceMutation.isPending}
                  className="flex-1 bg-primary text-primary-foreground py-2 rounded-lg text-xs font-medium"
                >
                  Save
                </button>
                <button
                  type="button"
                  onClick={() => setServiceTarget(null)}
                  className="px-3 py-2 bg-white border border-border rounded-lg text-xs"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          {dLoading && <LoadingCard />}
          {dErr && <ErrorBanner error={dErr} onRetry={() => dRefetch()} />}
          <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-foreground">
                  <th className="p-3">Machine</th>
                  <th className="p-3">Type</th>
                  <th className="p-3">Engine Hours</th>
                  <th className="p-3">Since Service</th>
                  <th className="p-3">Interval</th>
                  <th className="p-3">Remaining</th>
                  <th className="p-3">Service Level</th>
                  <th className="p-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {dueRows.map((row) => (
                  <tr
                    key={row.machine_id}
                    className="border-b border-border/50 last:border-0"
                  >
                    <td className="p-3 font-display text-lg text-primary">
                      {row.asset_code}
                    </td>
                    <td className="p-3 text-xs">{row.machine_type}</td>
                    <td className="p-3">{row.engine_hours} h</td>
                    <td className="p-3 font-semibold">
                      {row.hours_since_service} h
                    </td>
                    <td className="p-3">
                      {row.service_interval_hours
                        ? `${row.service_interval_hours} h`
                        : '—'}
                    </td>
                    <td className="p-3">
                      {row.remaining_hours ? `${row.remaining_hours} h` : '—'}
                    </td>
                    <td className="p-3">
                      <StatusChip status={row.level} />
                    </td>
                    <td className="p-3 text-right">
                      <button
                        type="button"
                        onClick={() => setServiceTarget(row)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-border text-xs font-medium hover:bg-secondary/60"
                      >
                        <Wrench size={12} /> Log Service
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {tab === 'breakdowns' && (
        <div className="space-y-4">
          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => setShowBdForm((v) => !v)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-destructive text-white text-xs font-medium"
            >
              <AlertTriangle size={14} /> Report Breakdown
            </button>
          </div>
          {showBdForm && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                breakdownMutation.mutate()
              }}
              className="bg-white rounded-2xl border border-destructive/40 p-4 grid grid-cols-1 sm:grid-cols-4 gap-3 items-end"
            >
              <div>
                <label className="block text-xs font-medium mb-1">
                  Machine
                </label>
                <select
                  value={
                    bdMachineId || String(poweredRows[0]?.machine_id || '')
                  }
                  onChange={(e) => setBdMachineId(e.target.value)}
                  className="w-full"
                >
                  {poweredRows.map((m) => (
                    <option key={m.machine_id} value={m.machine_id}>
                      {m.asset_code}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">
                  Required Part (optional)
                </label>
                <select
                  value={bdPartId}
                  onChange={(e) => setBdPartId(e.target.value)}
                  className="w-full"
                >
                  <option value="">None / Diagnose</option>
                  {parts.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} (qty {p.qty_on_hand})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">
                  Description
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Drive belt snapped"
                  value={bdDesc}
                  onChange={(e) => setBdDesc(e.target.value)}
                  className="w-full"
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="submit"
                  disabled={breakdownMutation.isPending}
                  className="flex-1 bg-destructive text-white py-2 rounded-lg text-xs font-medium"
                >
                  Alert &amp; Requeue
                </button>
                <button
                  type="button"
                  onClick={() => setShowBdForm(false)}
                  className="px-3 py-2 border border-border rounded-lg text-xs"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}
          <div className="space-y-3">
            {breakdowns.map((b) => (
              <div
                key={b.id}
                className="bg-white rounded-2xl border border-border p-4 flex flex-wrap items-center justify-between gap-3 shadow-soft"
              >
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-display text-xl text-primary">
                      {typeof b.machine === 'string'
                        ? b.machine
                        : b.machine?.asset_code}
                    </span>
                    <StatusChip status={b.status} />
                  </div>
                  <p className="text-sm text-foreground mt-1">
                    {b.description}
                  </p>
                  <p className="text-xs text-muted-foreground mt-1">
                    Reported: {formatIstDateTime(b.reported_at)}
                    {b.required_part
                      ? ` · Part: ${b.required_part.name} (qty: ${b.required_part.qty_on_hand})`
                      : ''}
                  </p>
                </div>
                {b.status !== 'RESOLVED' && (
                  <button
                    type="button"
                    disabled={resolveBdMutation.isPending}
                    onClick={() => resolveBdMutation.mutate(b.id)}
                    className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-medium"
                  >
                    Mark Resolved
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'parts' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="inline-flex items-center gap-2 text-xs font-medium cursor-pointer">
              <input
                type="checkbox"
                checked={lowStockOnly}
                onChange={(e) => setLowStockOnly(e.target.checked)}
              />
              Show low-stock parts only
            </label>
            <button
              type="button"
              onClick={() => setShowPartForm((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-medium"
            >
              <Plus size={14} /> Add Part
            </button>
          </div>

          {showPartForm && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                addPartMutation.mutate()
              }}
              className="bg-white rounded-2xl border border-border p-4 grid grid-cols-1 sm:grid-cols-6 gap-3 items-end"
            >
              <input
                type="text"
                required
                placeholder="Part Name"
                value={partName}
                onChange={(e) => setPartName(e.target.value)}
                className="sm:col-span-2"
              />
              <input
                type="text"
                required
                placeholder="Part No"
                value={partNo}
                onChange={(e) => setPartNo(e.target.value)}
              />
              <input
                type="number"
                min="0"
                required
                placeholder="Qty"
                value={partQty}
                onChange={(e) => setPartQty(e.target.value)}
              />
              <input
                type="number"
                step="0.01"
                min="0"
                required
                placeholder="Unit ₹"
                value={partCost}
                onChange={(e) => setPartCost(e.target.value)}
              />
              <button
                type="submit"
                disabled={addPartMutation.isPending}
                className="bg-primary text-primary-foreground py-2 rounded-lg text-xs font-medium"
              >
                Save Part
              </button>
              <input
                type="number"
                min="0"
                value={partReorder}
                onChange={(e) => setPartReorder(e.target.value)}
                placeholder="Reorder level"
                className="text-xs"
              />
            </form>
          )}

          {usePartTarget && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                usePartMutation.mutate()
              }}
              className="bg-secondary/60 border border-primary/30 rounded-2xl p-4 flex flex-wrap items-end gap-3"
            >
              <div className="text-sm font-semibold text-primary w-full">
                Use {usePartTarget.name} (in stock: {usePartTarget.qty_on_hand})
              </div>
              <select
                value={useMachineId || String(poweredRows[0]?.machine_id || '')}
                onChange={(e) => setUseMachineId(e.target.value)}
              >
                {poweredRows.map((m) => (
                  <option key={m.machine_id} value={m.machine_id}>
                    {m.asset_code}
                  </option>
                ))}
              </select>
              <input
                type="number"
                min="1"
                max={Math.max(1, usePartTarget.qty_on_hand)}
                value={useQty}
                onChange={(e) => setUseQty(e.target.value)}
                className="w-24"
              />
              <button
                type="submit"
                disabled={usePartMutation.isPending}
                className="px-4 py-2 bg-primary text-primary-foreground rounded-lg text-xs font-medium"
              >
                Consume
              </button>
              <button
                type="button"
                onClick={() => setUsePartTarget(null)}
                className="px-3 py-2 bg-white border border-border rounded-lg text-xs"
              >
                Cancel
              </button>
            </form>
          )}

          <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-foreground">
                  <th className="p-3">Part No</th>
                  <th className="p-3">Name</th>
                  <th className="p-3 text-right">Qty</th>
                  <th className="p-3 text-right">Reorder At</th>
                  <th className="p-3 text-right">Unit Cost</th>
                  <th className="p-3">Status</th>
                  <th className="p-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {parts.map((p) => (
                  <tr
                    key={p.id}
                    className="border-b border-border/50 last:border-0"
                  >
                    <td className="p-3 font-mono text-xs">{p.part_no}</td>
                    <td className="p-3 font-medium">{p.name}</td>
                    <td className="p-3 text-right font-semibold">
                      {p.qty_on_hand}
                    </td>
                    <td className="p-3 text-right">{p.reorder_level}</td>
                    <td className="p-3 text-right">{formatINR(p.unit_cost)}</td>
                    <td className="p-3">
                      <StatusChip
                        status={p.low_stock ? 'OVERDUE' : 'OK'}
                        label={p.low_stock ? 'Low Stock' : 'In Stock'}
                      />
                    </td>
                    <td className="p-3 text-right whitespace-nowrap space-x-1.5">
                      <button
                        type="button"
                        disabled={p.qty_on_hand <= 0}
                        onClick={() => setUsePartTarget(p)}
                        className="px-2.5 py-1 rounded-lg bg-primary text-primary-foreground text-xs font-medium disabled:opacity-40"
                      >
                        Use
                      </button>
                      <button
                        type="button"
                        onClick={() => restockMutation.mutate(p)}
                        className="px-2.5 py-1 rounded-lg border border-border text-xs font-medium hover:bg-secondary/60"
                      >
                        +5 Restock
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'finance' && canSeeFinance && (
        <div className="space-y-6">
          <section className="bg-white rounded-2xl border border-border p-5 space-y-3 shadow-soft">
            <h3 className="text-xl font-display text-primary">
              Tractor &amp; Harvester Loan EMIs
            </h3>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-left text-xs text-muted-foreground">
                    <th className="py-2 pr-3">Machine</th>
                    <th className="py-2 px-3 text-right">Monthly EMI</th>
                    <th className="py-2 px-3">Due Day</th>
                    <th className="py-2 pl-3 text-right">Remaining EMIs</th>
                  </tr>
                </thead>
                <tbody>
                  {(loansResp?.results || []).map((l) => (
                    <tr
                      key={l.id}
                      className="border-b border-border/50 last:border-0"
                    >
                      <td className="py-2 pr-3 font-display text-lg text-primary">
                        {l.machine.asset_code}
                      </td>
                      <td className="py-2 px-3 text-right font-semibold">
                        {formatINR(l.emi_amount)}
                      </td>
                      <td className="py-2 px-3 text-xs">
                        {l.due_day}th of month
                      </td>
                      <td className="py-2 pl-3 text-right">
                        {l.remaining_emis}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="bg-white rounded-2xl border border-border p-5 space-y-4 shadow-soft">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xl font-display text-primary">
                40% Subsidy Claims (Owner Filed)
              </h3>
              {!isOwner && (
                <span className="text-xs text-muted-foreground">
                  View-only for Manager
                </span>
              )}
            </div>
            {isOwner && (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  subsidyMutation.mutate()
                }}
                className="grid grid-cols-1 sm:grid-cols-5 gap-2.5 bg-background p-3.5 rounded-xl border border-border"
              >
                <select
                  value={
                    subMachineId || String(poweredRows[0]?.machine_id || '')
                  }
                  onChange={(e) => setSubMachineId(e.target.value)}
                >
                  {poweredRows.map((m) => (
                    <option key={m.machine_id} value={m.machine_id}>
                      {m.asset_code}
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  required
                  value={subScheme}
                  onChange={(e) => setSubScheme(e.target.value)}
                  placeholder="Scheme name"
                />
                <input
                  type="number"
                  step="0.01"
                  min="1"
                  required
                  value={subCost}
                  onChange={(e) => setSubCost(e.target.value)}
                  placeholder="Eligible Cost ₹"
                />
                <input
                  type="number"
                  step="0.1"
                  min="1"
                  max="100"
                  required
                  value={subPercent}
                  onChange={(e) => setSubPercent(e.target.value)}
                  placeholder="%"
                />
                <button
                  type="submit"
                  disabled={subsidyMutation.isPending}
                  className="bg-primary text-primary-foreground py-2 rounded-lg text-xs font-medium"
                >
                  Draft Claim
                </button>
              </form>
            )}
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-left text-xs text-muted-foreground">
                    <th className="py-2 pr-3">Machine</th>
                    <th className="py-2 px-3">Scheme</th>
                    <th className="py-2 px-3 text-right">Eligible Cost</th>
                    <th className="py-2 px-3 text-right">%</th>
                    <th className="py-2 px-3 text-right">Claim</th>
                    <th className="py-2 pl-3">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {(subsidyResp?.results || []).map((s) => (
                    <tr
                      key={s.id}
                      className="border-b border-border/50 last:border-0"
                    >
                      <td className="py-2 pr-3 font-display text-lg text-primary">
                        {s.machine.asset_code}
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-medium">{s.scheme}</div>
                        <div className="text-[11px] text-muted-foreground">
                          {s.cap_note}
                        </div>
                      </td>
                      <td className="py-2 px-3 text-right">
                        {formatINR(s.eligible_cost)}
                      </td>
                      <td className="py-2 px-3 text-right">{s.percent}%</td>
                      <td className="py-2 px-3 text-right font-semibold text-success">
                        {formatINR(s.claim_amount)}
                      </td>
                      <td className="py-2 pl-3">
                        <StatusChip status={s.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
