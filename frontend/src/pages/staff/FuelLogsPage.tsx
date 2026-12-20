import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, AlertTriangle } from 'lucide-react'
import { toast } from 'sonner'
import { useAuth } from '@/lib/auth-context'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import {
  PageHeader,
  LoadingCard,
  ErrorBanner,
  EmptyState,
  StatusChip,
  formatINR,
  formatIstDateTime,
} from '@/components/ui/DataUI'

interface FuelLogRow {
  id: number
  machine: { id: number; asset_code: string } | string
  job_id: number | null
  litres: string
  cost: string
  hour_meter_at_fill: string
  filled_at: string
  filled_by?: { name: string } | string | null
}

interface FuelAnomalyRow {
  fuel_log_id: number
  asset_code: string
  filled_at: string
  litres: string
  hours_since_prev_fill: string | null
  litres_per_hour: string | null
  flag_no_job: boolean
  flag_high_consumption: boolean
}

interface MachineOpt {
  id: number
  asset_code: string
  kind: string
  engine_hours: string
}

export default function FuelLogsPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const canSeeAnomalies = user?.role === 'OWNER' || user?.role === 'MANAGER'
  const [tab, setTab] = useState<'logs' | 'anomalies'>('logs')
  const [showNew, setShowNew] = useState(false)
  const [machineId, setMachineId] = useState('')
  const [litres, setLitres] = useState('25')
  const [cost, setCost] = useState('2375')
  const [meter, setMeter] = useState('')

  const { data: machines = [] } = useQuery({
    queryKey: ['machines'],
    queryFn: () => apiJson<MachineOpt[]>('/api/v1/machines'),
  })

  const powerMachines = machines.filter((m) => m.kind !== 'IMPLEMENT')

  const {
    data: logsResp,
    isLoading,
    error,
    refetch,
  } = useQuery({
    queryKey: ['fuel-logs'],
    queryFn: () =>
      apiJson<{ count: number; results: FuelLogRow[] }>(
        '/api/v1/fuel-logs?page_size=50'
      ),
  })

  const { data: anomaliesResp } = useQuery({
    queryKey: ['fuel-anomalies'],
    queryFn: () =>
      apiJson<{ results: FuelAnomalyRow[] }>('/api/v1/reports/fuel-anomalies'),
    enabled: canSeeAnomalies,
  })

  const createMutation = useMutation({
    mutationFn: () => {
      const mId = Number(machineId || powerMachines[0]?.id)
      const mObj = powerMachines.find((m) => m.id === mId)
      return apiJson('/api/v1/fuel-logs', {
        method: 'POST',
        body: JSON.stringify({
          machine_id: mId,
          client_uuid: crypto.randomUUID(),
          litres: litres.trim(),
          cost: cost.trim(),
          hour_meter_at_fill: meter.trim() || mObj?.engine_hours || '0',
        }),
      })
    },
    onSuccess: () => {
      toast.success('Diesel fill recorded')
      setShowNew(false)
      setMeter('')
      void qc.invalidateQueries({ queryKey: ['fuel-logs'] })
      void qc.invalidateQueries({ queryKey: ['fuel-anomalies'] })
      void qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const logs = logsResp?.results || []
  const anomalies = anomaliesResp?.results || []

  return (
    <div className="space-y-5">
      <PageHeader
        title="Diesel & Fuel Tracking"
        subtitle="Every diesel fill logged against a machine and hour meter — suspicious spikes flagged automatically."
        actions={
          <>
            {canSeeAnomalies && (
              <div className="inline-flex rounded-full bg-white border border-border p-1">
                <button
                  type="button"
                  onClick={() => setTab('logs')}
                  className={`px-3.5 py-1 rounded-full text-xs font-semibold ${
                    tab === 'logs'
                      ? 'bg-primary text-primary-foreground'
                      : 'text-foreground'
                  }`}
                >
                  All Fills ({logsResp?.count ?? logs.length})
                </button>
                <button
                  type="button"
                  onClick={() => setTab('anomalies')}
                  className={`px-3.5 py-1 rounded-full text-xs font-semibold ${
                    tab === 'anomalies'
                      ? 'bg-destructive text-white'
                      : 'text-foreground'
                  }`}
                >
                  Anomalies ({anomalies.length})
                </button>
              </div>
            )}
            <button
              type="button"
              onClick={() => setShowNew((v) => !v)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-medium"
            >
              <Plus size={15} /> Log Diesel Fill
            </button>
          </>
        }
      />

      {showNew && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            createMutation.mutate()
          }}
          className="bg-white rounded-2xl border border-border p-4 grid grid-cols-1 sm:grid-cols-5 gap-3 items-end shadow-soft"
        >
          <div>
            <label
              htmlFor="fl-machine"
              className="block text-xs font-medium mb-1"
            >
              Machine
            </label>
            <select
              id="fl-machine"
              value={machineId || String(powerMachines[0]?.id || '')}
              onChange={(e) => setMachineId(e.target.value)}
              className="w-full"
            >
              {powerMachines.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.asset_code} ({m.engine_hours} h)
                </option>
              ))}
            </select>
          </div>
          <div>
            <label
              htmlFor="fl-litres"
              className="block text-xs font-medium mb-1"
            >
              Litres
            </label>
            <input
              id="fl-litres"
              type="number"
              step="0.01"
              min="0.5"
              required
              value={litres}
              onChange={(e) => setLitres(e.target.value)}
              className="w-full"
            />
          </div>
          <div>
            <label htmlFor="fl-cost" className="block text-xs font-medium mb-1">
              Cost (₹)
            </label>
            <input
              id="fl-cost"
              type="number"
              step="0.01"
              min="1"
              required
              value={cost}
              onChange={(e) => setCost(e.target.value)}
              className="w-full"
            />
          </div>
          <div>
            <label
              htmlFor="fl-meter"
              className="block text-xs font-medium mb-1"
            >
              Hour Meter
            </label>
            <input
              id="fl-meter"
              type="number"
              step="0.01"
              placeholder="Current meter"
              value={meter}
              onChange={(e) => setMeter(e.target.value)}
              className="w-full"
            />
          </div>
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="flex-1 bg-primary text-primary-foreground py-2 rounded-lg text-xs font-medium"
            >
              Save
            </button>
            <button
              type="button"
              onClick={() => setShowNew(false)}
              className="px-3 py-2 border border-border rounded-lg text-xs"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {tab === 'logs' && (
        <>
          {isLoading && <LoadingCard />}
          {error && <ErrorBanner error={error} onRetry={() => refetch()} />}
          {!isLoading && !error && logs.length === 0 && (
            <EmptyState title="No fuel fills logged yet" />
          )}
          {logs.length > 0 && (
            <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-left text-xs text-muted-foreground">
                    <th className="p-3">Machine</th>
                    <th className="p-3">Filled At (IST)</th>
                    <th className="p-3 text-right">Litres</th>
                    <th className="p-3 text-right">Cost</th>
                    <th className="p-3 text-right">Meter</th>
                    <th className="p-3">Job Link</th>
                    <th className="p-3">Logged By</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map((row) => (
                    <tr
                      key={row.id}
                      className="border-b border-border/50 last:border-0"
                    >
                      <td className="p-3 font-display text-lg text-primary">
                        {typeof row.machine === 'string'
                          ? row.machine
                          : row.machine?.asset_code}
                      </td>
                      <td className="p-3 text-xs whitespace-nowrap">
                        {formatIstDateTime(row.filled_at)}
                      </td>
                      <td className="p-3 text-right font-semibold">
                        {row.litres} L
                      </td>
                      <td className="p-3 text-right">{formatINR(row.cost)}</td>
                      <td className="p-3 text-right text-xs">
                        {row.hour_meter_at_fill} h
                      </td>
                      <td className="p-3">
                        {row.job_id ? (
                          <StatusChip
                            status="CONFIRMED"
                            label={`Job #${row.job_id}`}
                          />
                        ) : (
                          <StatusChip status="DISPUTED" label="No Job" />
                        )}
                      </td>
                      <td className="p-3 text-xs text-muted-foreground">
                        {typeof row.filled_by === 'string'
                          ? row.filled_by
                          : row.filled_by?.name || '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {tab === 'anomalies' && canSeeAnomalies && (
        <div className="space-y-3">
          {anomalies.length === 0 && (
            <EmptyState
              title="No fuel anomalies detected"
              subtitle="All machine consumption is within 1.5× median L/h."
            />
          )}
          {anomalies.map((a) => (
            <div
              key={a.fuel_log_id}
              className="bg-white rounded-2xl border border-destructive/30 p-4 flex flex-wrap items-center justify-between gap-3 shadow-soft"
            >
              <div className="flex items-start gap-3">
                <AlertTriangle
                  size={18}
                  className="text-destructive mt-0.5 flex-shrink-0"
                />
                <div>
                  <div className="font-display text-lg text-primary">
                    {a.asset_code} · {a.litres} L
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {formatIstDateTime(a.filled_at)}
                    {a.hours_since_prev_fill
                      ? ` · ${a.hours_since_prev_fill} h since previous fill`
                      : ''}
                    {a.litres_per_hour ? ` · ${a.litres_per_hour} L/h` : ''}
                  </div>
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {a.flag_no_job && (
                  <StatusChip status="DISPUTED" label="No Job Linked" />
                )}
                {a.flag_high_consumption && (
                  <StatusChip status="HIGH" label="High L/h Spike" />
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
