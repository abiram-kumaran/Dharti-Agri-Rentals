import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import {
  PageHeader,
  LoadingCard,
  ErrorBanner,
  formatIstDateTime,
} from '@/components/ui/DataUI'

interface SettingRow {
  key: string
  value: unknown
  description: string
}

interface AuditRow {
  id: number
  actor_name: string | null
  entity: string
  entity_id: string
  action: string
  reason: string
  at: string
}

interface VillageRow {
  id: number
  name: string
  district: string
  bigha_acres: string | null
}

export default function SettingsPage() {
  const qc = useQueryClient()
  const [tab, setTab] = useState<'settings' | 'villages' | 'audit'>('settings')

  const { data: settingsResp, isLoading, error, refetch } = useQuery({
    queryKey: ['settings'],
    queryFn: () => apiJson<{ results: SettingRow[] }>('/api/v1/settings'),
  })

  const { data: villages = [] } = useQuery({
    queryKey: ['villages'],
    queryFn: () => apiJson<VillageRow[]>('/api/v1/villages'),
    enabled: tab === 'villages',
  })

  const { data: auditResp } = useQuery({
    queryKey: ['audit-log'],
    queryFn: () => apiJson<{ results: AuditRow[] }>('/api/v1/audit-log?page_size=50'),
    enabled: tab === 'audit',
  })

  const updateMutation = useMutation({
    mutationFn: ({ key, value }: { key: string; value: unknown }) =>
      apiJson('/api/v1/settings', {
        method: 'PATCH',
        body: JSON.stringify({ [key]: value }),
      }),
    onSuccess: () => {
      toast.success('Setting updated & audited')
      void qc.invalidateQueries({ queryKey: ['settings'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const villageMutation = useMutation({
    mutationFn: ({ id, bigha_acres }: { id: number; bigha_acres: string }) =>
      apiJson(`/api/v1/villages/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ bigha_acres }),
      }),
    onSuccess: () => {
      toast.success('Village bigha conversion factor updated')
      void qc.invalidateQueries({ queryKey: ['villages'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  return (
    <div className="space-y-5">
      <PageHeader
        title="Settings, Bigha Factors & Audit Log"
        subtitle="Owner-only governance: AppSetting rules, per-village bigha conversion overrides, and immutable audit trail."
        actions={
          <div className="inline-flex rounded-full bg-white border border-border p-1">
            {([
              ['settings', 'Config'],
              ['villages', 'Bigha Factors'],
              ['audit', 'Audit Log'],
            ] as const).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setTab(key)}
                className={`px-3.5 py-1 rounded-full text-xs font-semibold ${
                  tab === key ? 'bg-primary text-primary-foreground' : 'text-foreground'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        }
      />

      {tab === 'settings' && (
        <>
          {isLoading && <LoadingCard />}
          {error && <ErrorBanner error={error} onRetry={() => refetch()} />}
          <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-foreground">
                  <th className="p-3">Key</th>
                  <th className="p-3">Value</th>
                  <th className="p-3">Description</th>
                </tr>
              </thead>
              <tbody>
                {(settingsResp?.results || []).map((s) => (
                  <tr key={s.key} className="border-b border-border/50 last:border-0">
                    <td className="p-3 font-mono text-xs font-semibold text-primary">{s.key}</td>
                    <td className="p-3 font-mono text-xs">
                      <button
                        type="button"
                        onClick={() => {
                          const raw = window.prompt(`New JSON value for ${s.key}:`, JSON.stringify(s.value))
                          if (raw == null) return
                          try {
                            updateMutation.mutate({ key: s.key, value: JSON.parse(raw) })
                          } catch {
                            toast.error('Enter valid JSON')
                          }
                        }}
                        className="px-2 py-1 rounded bg-background border border-border hover:border-primary"
                      >
                        {JSON.stringify(s.value)}
                      </button>
                    </td>
                    <td className="p-3 text-xs text-muted-foreground">{s.description}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {tab === 'villages' && (
        <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="p-3">Village</th>
                <th className="p-3">District</th>
                <th className="p-3">1 Bigha = Acres</th>
                <th className="p-3 text-right">Override</th>
              </tr>
            </thead>
            <tbody>
              {villages.map((v) => (
                <tr key={v.id} className="border-b border-border/50 last:border-0">
                  <td className="p-3 font-medium">{v.name}</td>
                  <td className="p-3 text-xs text-muted-foreground">{v.district}</td>
                  <td className="p-3 font-mono text-xs">
                    {v.bigha_acres ? (
                      <span className="font-semibold text-primary">{v.bigha_acres} ac (override)</span>
                    ) : (
                      <span className="text-muted-foreground">0.2500 ac (Indore default)</span>
                    )}
                  </td>
                  <td className="p-3 text-right">
                    <button
                      type="button"
                      onClick={() => {
                        const raw = window.prompt(
                          `Acres per 1 bigha for ${v.name} (e.g. 0.31):`,
                          v.bigha_acres || '0.25',
                        )
                        if (raw == null || !raw.trim()) return
                        villageMutation.mutate({ id: v.id, bigha_acres: raw.trim() })
                      }}
                      className="px-2.5 py-1 rounded-lg border border-border text-xs font-medium hover:bg-secondary/60"
                    >
                      Edit
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'audit' && (
        <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="p-3">Time</th>
                <th className="p-3">Actor</th>
                <th className="p-3">Action</th>
                <th className="p-3">Entity</th>
                <th className="p-3">Reason</th>
              </tr>
            </thead>
            <tbody>
              {(auditResp?.results || []).map((a) => (
                <tr key={a.id} className="border-b border-border/50 last:border-0">
                  <td className="p-3 text-xs whitespace-nowrap">{formatIstDateTime(a.at)}</td>
                  <td className="p-3 text-xs font-medium">{a.actor_name || 'System'}</td>
                  <td className="p-3 font-mono text-xs">{a.action}</td>
                  <td className="p-3 text-xs">{a.entity} #{a.entity_id}</td>
                  <td className="p-3 text-xs text-muted-foreground">{a.reason || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
