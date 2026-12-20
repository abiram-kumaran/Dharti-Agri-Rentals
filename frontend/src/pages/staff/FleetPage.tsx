import { useQuery } from '@tanstack/react-query'
import { apiJson } from '@/lib/api-client'
import {
  PageHeader,
  LoadingCard,
  ErrorBanner,
  StatusChip,
} from '@/components/ui/DataUI'

interface MachineItem {
  id: number
  asset_code: string
  kind: string
  machine_type: string
  status: string
  engine_hours: string
  service_interval_hours: string | null
  last_service_hours: string
  home_village?: { name: string } | string | null
}

export default function FleetPage() {
  const {
    data: machines = [],
    isLoading: mLoading,
    error: mErr,
    refetch: mRefetch,
  } = useQuery({
    queryKey: ['machines'],
    queryFn: () => apiJson<MachineItem[]>('/api/v1/machines'),
  })

  return (
    <div className="space-y-5">
      <PageHeader
        title="Fleet Status"
        subtitle={`${machines.length} machines/implements — engine hours & service meters`}
      />

      {mLoading && <LoadingCard />}
      {mErr && <ErrorBanner error={mErr} onRetry={() => mRefetch()} />}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {machines.map((m) => {
          const hrsSince = Math.max(
            0,
            Number(m.engine_hours) - Number(m.last_service_hours)
          )
          const interval = Number(m.service_interval_hours || 0)
          const pct =
            interval > 0
              ? Math.min(100, Math.round((hrsSince / interval) * 100))
              : 0
          return (
            <div
              key={m.id}
              className="bg-white rounded-2xl border border-border p-4 space-y-2.5 shadow-soft"
            >
              <div className="flex items-center justify-between">
                <div className="font-display text-xl text-primary">
                  {m.asset_code}
                </div>
                <StatusChip status={m.status} />
              </div>
              <div className="text-xs text-muted-foreground">
                {m.machine_type.replace(/_/g, ' ')} ·{' '}
                {m.kind.replace(/_/g, ' ')}
              </div>
              {interval > 0 ? (
                <div className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span>Service meter</span>
                    <span className="font-semibold">
                      {hrsSince.toFixed(1)} / {interval} h
                    </span>
                  </div>
                  <div className="h-2 bg-muted rounded-full overflow-hidden">
                    <div
                      className={`h-full ${hrsSince >= interval ? 'bg-destructive' : pct >= 85 ? 'bg-warning' : 'bg-success'}`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    Engine hours: {m.engine_hours} h
                  </div>
                </div>
              ) : (
                <div className="text-xs text-muted-foreground">
                  Implement (no engine hour meter)
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
