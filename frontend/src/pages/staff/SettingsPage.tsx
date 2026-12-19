import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useAuth } from '@/lib/auth-context'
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

export default function SettingsPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const [tab, setTab] = useState<'settings' | 'audit'>('settings')

  const isOwner = user?.role === 'OWNER'

  const { data: settingsResp, isLoading, error, refetch } = useQuery({
    queryKey: ['settings'],
    queryFn: () => apiJson<{ results: SettingRow[] }>('/api/v1/settings'),
    enabled: isOwner,
  })

  const { data: auditResp } = useQuery({
    queryKey: ['audit-log'],
    queryFn: () => apiJson<{ results: AuditRow[] }>('/api/v1/audit-log?page_size=50'),
    enabled: isOwner && tab === 'audit',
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

  if (!isOwner) {
    return (
      <div className="bg-white rounded-2xl border border-border p-8 text-center">
        <h2 className="text-2xl font-display text-destructive">403 — Owner Only</h2>
        <p className="text-sm text-muted-foreground mt-2">
          Only the Owner role can view or modify system settings and audit logs.
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Settings & Audit Log"
        subtitle="Dynamic AppSetting parameters (no magic numbers in code) and immutable change history."
        actions={
          <div className="inline-flex rounded-full bg-white border border-border p-1">
            {(['settings', 'audit'] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={`px-3.5 py-1 rounded-full text-xs font-semibold capitalize ${
                  tab === t ? 'bg-primary text-primary-foreground' : 'text-foreground'
                }`}
              >
                {t}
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

