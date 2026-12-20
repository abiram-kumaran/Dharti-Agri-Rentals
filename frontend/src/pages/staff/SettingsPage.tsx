import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CalendarClock,
  Check,
  Coins,
  History,
  MapPin,
  Receipt,
  RotateCcw,
  Search,
  Sliders,
  SunMedium,
  Wrench,
} from 'lucide-react'
import { toast } from 'sonner'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import {
  ErrorBanner,
  LoadingCard,
  PageHeader,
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

interface GroupMeta {
  id: string
  title: string
  subtitle: string
  icon: typeof Sliders
  keys: string[]
}

const SETTING_GROUPS: GroupMeta[] = [
  {
    id: 'scheduling',
    title: 'Scheduling & Workday',
    subtitle:
      'Operating hours, buffer padding, travel speed, and follow-up windows.',
    icon: CalendarClock,
    keys: [
      'WORKDAY_START',
      'WORKDAY_END',
      'HANDLING_BUFFER_MIN',
      'MAX_BOOKING_HOURS',
      'TRAVEL_SPEED_KMPH',
      'TRAVEL_PAD_MIN',
      'REAPER_FOLLOWUP_DAYS',
    ],
  },
  {
    id: 'jobs',
    title: 'Jobs, Metering & Tolerance',
    subtitle:
      'Hour-meter guardrails, billing rounding, OTP validity, and area checks.',
    icon: Sliders,
    keys: [
      'MAX_JOB_HOURS',
      'MIN_BILLABLE_HOURS',
      'HOUR_ROUNDING',
      'DISCREPANCY_PCT',
      'GPS_TOLERANCE_PCT',
      'METER_GAP_HOURS',
      'OTP_TTL_MIN',
    ],
  },
  {
    id: 'billing',
    title: 'Billing & Reminders',
    subtitle:
      'Invoice due terms, reminder schedule levels, and money rounding mode.',
    icon: Receipt,
    keys: ['INVOICE_DUE_DAYS', 'REMINDER_DAYS', 'ROUNDING'],
  },
  {
    id: 'tools',
    title: 'Small Tools & Deposits',
    subtitle:
      'Daily rental rate, deposit hold, late fees, and unpaid dues limit.',
    icon: Coins,
    keys: [
      'TOOL_DEPOSIT',
      'TOOL_DAILY_RATE',
      'TOOL_LATE_FEE_PER_DAY',
      'TOOL_MAX_UNPAID',
      'TOOL_REPLACEMENT_VALUE',
    ],
  },
  {
    id: 'maintenance',
    title: 'Maintenance & Fleet',
    subtitle: 'Service-due warnings and allocator hard-stop thresholds.',
    icon: Wrench,
    keys: ['SERVICE_DUE_SOON_HOURS', 'SERVICE_HARD_STOP_EXTRA_HOURS'],
  },
  {
    id: 'seasons',
    title: 'Dashboard Seasons',
    subtitle:
      'Default crop season start dates (MM-DD) for dashboard summaries.',
    icon: SunMedium,
    keys: ['DASHBOARD_SEASON_START'],
  },
]

const UNIT_MAP: Record<string, string> = {
  HANDLING_BUFFER_MIN: 'min',
  MAX_JOB_HOURS: 'h',
  MAX_BOOKING_HOURS: 'h',
  MIN_BILLABLE_HOURS: 'h',
  HOUR_ROUNDING: 'h step',
  DISCREPANCY_PCT: '%',
  GPS_TOLERANCE_PCT: '%',
  METER_GAP_HOURS: 'h',
  SERVICE_DUE_SOON_HOURS: 'h',
  SERVICE_HARD_STOP_EXTRA_HOURS: 'h',
  TOOL_DEPOSIT: '₹',
  TOOL_DAILY_RATE: '₹/day',
  TOOL_LATE_FEE_PER_DAY: '₹/day',
  TOOL_MAX_UNPAID: '₹',
  TOOL_REPLACEMENT_VALUE: '₹',
  INVOICE_DUE_DAYS: 'days',
  OTP_TTL_MIN: 'min',
  TRAVEL_SPEED_KMPH: 'km/h',
  TRAVEL_PAD_MIN: 'min',
  REAPER_FOLLOWUP_DAYS: 'days',
}

function humanizeKey(key: string): string {
  return key
    .toLowerCase()
    .split('_')
    .map((part) => {
      if (['pct', 'otp', 'gps', 'ttl', 'kmph', 'min'].includes(part))
        return part.toUpperCase()
      return part.charAt(0).toUpperCase() + part.slice(1)
    })
    .join(' ')
}

function valuesEqual(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

function SettingEditor({
  setting,
  isSaving,
  onSave,
}: {
  setting: SettingRow
  isSaving: boolean
  onSave: (value: unknown) => void
}) {
  const [draft, setDraft] = useState<unknown>(setting.value)
  const [rawJsonError, setRawJsonError] = useState<string | null>(null)
  const [rawText, setRawText] = useState<string>(() =>
    JSON.stringify(setting.value)
  )

  // Sync draft when server value changes after save/refetch
  const [lastSavedJson, setLastSavedJson] = useState(() =>
    JSON.stringify(setting.value)
  )
  const currentServerJson = JSON.stringify(setting.value)
  if (currentServerJson !== lastSavedJson) {
    setLastSavedJson(currentServerJson)
    setDraft(setting.value)
    setRawText(currentServerJson)
    setRawJsonError(null)
  }

  const dirty = !valuesEqual(draft, setting.value)
  const unit = UNIT_MAP[setting.key]

  const handleReset = () => {
    setDraft(setting.value)
    setRawText(JSON.stringify(setting.value))
    setRawJsonError(null)
  }

  const renderControl = () => {
    // Time string (e.g. "06:00", "18:30")
    if (
      (setting.key === 'WORKDAY_START' || setting.key === 'WORKDAY_END') &&
      typeof draft === 'string'
    ) {
      return (
        <input
          type="time"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          className="h-9 w-36 rounded-lg border border-border bg-white px-3 text-sm font-medium text-foreground focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/15"
        />
      )
    }

    // Money rounding mode dropdown
    if (setting.key === 'ROUNDING' && typeof draft === 'string') {
      return (
        <select
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          className="h-9 rounded-lg border border-border bg-white px-3 text-sm font-medium text-foreground focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/15"
        >
          <option value="ROUND_HALF_UP">ROUND_HALF_UP (Standard)</option>
          <option value="ROUND_HALF_EVEN">
            ROUND_HALF_EVEN (Banker&apos;s)
          </option>
          <option value="ROUND_DOWN">ROUND_DOWN (Truncate)</option>
        </select>
      )
    }

    // Number input with crisp unit badge
    if (typeof setting.value === 'number') {
      const isCurrencyPrefix = unit === '₹'
      const numVal = typeof draft === 'number' ? draft : Number(draft ?? 0)
      return (
        <div className="inline-flex items-center rounded-lg border border-border bg-white overflow-hidden focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/15">
          {isCurrencyPrefix && (
            <span className="px-2.5 h-9 inline-flex items-center bg-muted/50 text-xs font-semibold text-muted-foreground border-r border-border">
              ₹
            </span>
          )}
          <input
            type="number"
            step="any"
            value={Number.isNaN(numVal) ? '' : String(draft)}
            onChange={(e) => {
              const raw = e.target.value
              if (raw === '') {
                setDraft('')
                return
              }
              const parsed = Number(raw)
              setDraft(Number.isNaN(parsed) ? raw : parsed)
            }}
            className="h-9 w-28 bg-white px-3 text-sm font-semibold text-foreground focus:outline-none"
          />
          {unit && !isCurrencyPrefix && (
            <span className="px-2.5 h-9 inline-flex items-center bg-muted/50 text-xs font-medium text-muted-foreground border-l border-border">
              {unit}
            </span>
          )}
        </div>
      )
    }

    // Array of numbers (e.g. REMINDER_DAYS: [0, 7, 21])
    if (Array.isArray(draft) && draft.every((x) => typeof x === 'number')) {
      return (
        <div className="flex flex-wrap items-center gap-2">
          {draft.map((val, idx) => (
            <label
              key={idx}
              className="inline-flex items-center rounded-lg border border-border bg-white overflow-hidden focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/15"
            >
              <span className="px-2 h-9 inline-flex items-center bg-secondary/70 text-[11px] font-semibold text-primary border-r border-border">
                L{idx + 1}
              </span>
              <input
                type="number"
                min="0"
                step="1"
                value={val}
                onChange={(e) => {
                  const next = [...draft]
                  next[idx] =
                    e.target.value === ''
                      ? 0
                      : Math.max(0, Number(e.target.value))
                  setDraft(next)
                }}
                className="h-9 w-16 bg-white px-2 text-sm font-semibold text-foreground text-center focus:outline-none"
              />
              <span className="pr-2 text-[11px] text-muted-foreground">d</span>
            </label>
          ))}
        </div>
      )
    }

    // Flat key-value string object (e.g. DASHBOARD_SEASON_START: { soybean: "06-15", wheat: "11-01" })
    if (
      draft &&
      typeof draft === 'object' &&
      !Array.isArray(draft) &&
      Object.values(draft as Record<string, unknown>).every(
        (v) => typeof v === 'string'
      )
    ) {
      const obj = draft as Record<string, string>
      return (
        <div className="flex flex-wrap items-center gap-2.5">
          {Object.entries(obj).map(([k, v]) => (
            <label
              key={k}
              className="inline-flex items-center rounded-lg border border-border bg-white overflow-hidden focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/15"
            >
              <span className="px-2.5 h-9 inline-flex items-center bg-secondary/70 text-xs font-semibold text-primary capitalize border-r border-border">
                {k}
              </span>
              <input
                type="text"
                value={v}
                placeholder="MM-DD"
                pattern="[0-1][0-9]-[0-3][0-9]"
                onChange={(e) => setDraft({ ...obj, [k]: e.target.value })}
                className="h-9 w-24 bg-white px-2.5 text-sm font-mono font-medium text-foreground focus:outline-none"
              />
            </label>
          ))}
        </div>
      )
    }

    // Plain string fallback
    if (typeof draft === 'string') {
      return (
        <input
          type="text"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          className="h-9 w-48 rounded-lg border border-border bg-white px-3 text-sm font-medium text-foreground focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/15"
        />
      )
    }

    // Fallback inline JSON field for any unexpected nested value (no browser popup)
    return (
      <div className="flex flex-col gap-1">
        <input
          type="text"
          value={rawText}
          onChange={(e) => {
            setRawText(e.target.value)
            try {
              setDraft(JSON.parse(e.target.value))
              setRawJsonError(null)
            } catch {
              setRawJsonError('Invalid JSON format')
            }
          }}
          className="h-9 w-64 rounded-lg border border-border bg-white px-3 font-mono text-xs text-foreground focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/15"
        />
        {rawJsonError && (
          <span className="text-[11px] text-red-600">{rawJsonError}</span>
        )}
      </div>
    )
  }

  return (
    <div
      className={`p-4 flex flex-col md:flex-row md:items-center justify-between gap-4 transition-colors ${
        dirty ? 'bg-secondary/35' : 'hover:bg-muted/20'
      }`}
    >
      <div className="space-y-0.5 min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold text-foreground">
            {humanizeKey(setting.key)}
          </span>
          <code className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-muted text-muted-foreground">
            {setting.key}
          </code>
          {dirty && (
            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-secondary text-primary">
              Unsaved
            </span>
          )}
        </div>
        <p className="text-xs text-muted-foreground leading-relaxed">
          {setting.description}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-2 md:justify-end flex-shrink-0">
        {renderControl()}
        {dirty && (
          <div className="inline-flex items-center gap-1.5">
            <button
              type="button"
              disabled={isSaving || Boolean(rawJsonError) || draft === ''}
              onClick={() => {
                if (
                  typeof setting.value === 'number' &&
                  (typeof draft !== 'number' || Number.isNaN(draft))
                ) {
                  toast.error(
                    `Enter a valid number for ${humanizeKey(setting.key)}`
                  )
                  return
                }
                onSave(draft)
              }}
              className="inline-flex items-center gap-1 h-9 px-3 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
            >
              <Check size={14} /> Save
            </button>
            <button
              type="button"
              disabled={isSaving}
              onClick={handleReset}
              title="Reset change"
              className="inline-flex items-center justify-center h-9 w-9 rounded-lg border border-border bg-white text-muted-foreground hover:text-foreground hover:bg-muted"
            >
              <RotateCcw size={14} />
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

function VillageBighaRow({
  village,
  isSaving,
  onSave,
}: {
  village: VillageRow
  isSaving: boolean
  onSave: (bigha_acres: string) => void
}) {
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState(village.bigha_acres || '0.25')

  return (
    <tr className="border-b border-border/50 last:border-0 hover:bg-muted/20 transition-colors">
      <td className="p-3.5 font-medium text-foreground">{village.name}</td>
      <td className="p-3.5 text-xs text-muted-foreground">
        {village.district}
      </td>
      <td className="p-3.5">
        {editing ? (
          <div className="inline-flex items-center rounded-lg border border-primary/40 bg-white overflow-hidden focus-within:ring-2 focus-within:ring-primary/15">
            <input
              type="number"
              step="0.0001"
              min="0.01"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              className="h-8 w-24 px-2.5 text-xs font-semibold focus:outline-none"
              autoFocus
            />
            <span className="px-2 h-8 inline-flex items-center bg-muted/50 text-[11px] text-muted-foreground border-l border-border">
              acres
            </span>
          </div>
        ) : village.bigha_acres ? (
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-primary">
            {village.bigha_acres} ac
            <span className="rounded-full bg-secondary px-2 py-0.5 text-[10px] font-semibold text-primary">
              Override
            </span>
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">
            0.2500 ac (Indore default)
          </span>
        )}
      </td>
      <td className="p-3.5 text-right whitespace-nowrap">
        {editing ? (
          <div className="inline-flex items-center gap-1.5">
            <button
              type="button"
              disabled={isSaving || !value.trim() || Number(value) <= 0}
              onClick={() => {
                onSave(value.trim())
                setEditing(false)
              }}
              className="px-3 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
            >
              Save
            </button>
            <button
              type="button"
              onClick={() => {
                setValue(village.bigha_acres || '0.25')
                setEditing(false)
              }}
              className="px-2.5 py-1.5 rounded-lg border border-border bg-white text-xs hover:bg-muted"
            >
              Cancel
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={() => {
              setValue(village.bigha_acres || '0.25')
              setEditing(true)
            }}
            className="px-3 py-1.5 rounded-lg border border-border bg-white text-xs font-medium hover:bg-secondary/60 hover:border-primary/40"
          >
            Edit
          </button>
        )}
      </td>
    </tr>
  )
}

export default function SettingsPage() {
  const qc = useQueryClient()
  const [tab, setTab] = useState<'settings' | 'villages' | 'audit'>('settings')
  const [search, setSearch] = useState('')
  const [savingKey, setSavingKey] = useState<string | null>(null)

  const {
    data: settingsResp,
    isLoading,
    error,
    refetch,
  } = useQuery({
    queryKey: ['settings'],
    queryFn: () => apiJson<{ results: SettingRow[] }>('/api/v1/settings'),
  })

  const { data: villages = [], isLoading: vLoading } = useQuery({
    queryKey: ['villages'],
    queryFn: () => apiJson<VillageRow[]>('/api/v1/villages'),
    enabled: tab === 'villages',
  })

  const { data: auditResp, isLoading: aLoading } = useQuery({
    queryKey: ['audit-log'],
    queryFn: () =>
      apiJson<{ results: AuditRow[] }>('/api/v1/audit-log?page_size=50'),
    enabled: tab === 'audit',
  })

  const updateMutation = useMutation({
    mutationFn: ({ key, value }: { key: string; value: unknown }) =>
      apiJson('/api/v1/settings', {
        method: 'PATCH',
        body: JSON.stringify({ [key]: value }),
      }),
    onMutate: ({ key }) => setSavingKey(key),
    onSettled: () => setSavingKey(null),
    onSuccess: (_data, vars) => {
      toast.success(`${humanizeKey(vars.key)} updated & audited`)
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

  const allSettings = useMemo(
    () => settingsResp?.results || [],
    [settingsResp?.results]
  )
  const filteredSettings = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return allSettings
    return allSettings.filter(
      (s) =>
        s.key.toLowerCase().includes(q) ||
        humanizeKey(s.key).toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q)
    )
  }, [allSettings, search])

  const groupedSettings = useMemo(() => {
    const byKey = new Map(filteredSettings.map((s) => [s.key, s]))
    const used = new Set<string>()
    const groups = SETTING_GROUPS.map((meta) => {
      const items = meta.keys
        .map((k) => byKey.get(k))
        .filter((x): x is SettingRow => Boolean(x))
      items.forEach((item) => used.add(item.key))
      return { meta, items }
    }).filter((g) => g.items.length > 0)

    const leftovers = filteredSettings.filter((s) => !used.has(s.key))
    if (leftovers.length > 0) {
      groups.push({
        meta: {
          id: 'other',
          title: 'Other Settings',
          subtitle: 'Additional configuration keys stored in AppSetting.',
          icon: Sliders,
          keys: [],
        },
        items: leftovers,
      })
    }
    return groups
  }, [filteredSettings])

  const filteredVillages = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return villages
    return villages.filter(
      (v) =>
        v.name.toLowerCase().includes(q) || v.district.toLowerCase().includes(q)
    )
  }, [villages, search])

  const auditRows = useMemo(() => {
    const rows = auditResp?.results || []
    const q = search.trim().toLowerCase()
    if (!q) return rows
    return rows.filter(
      (a) =>
        (a.actor_name || 'system').toLowerCase().includes(q) ||
        a.action.toLowerCase().includes(q) ||
        a.entity.toLowerCase().includes(q) ||
        a.reason.toLowerCase().includes(q)
    )
  }, [auditResp?.results, search])

  return (
    <div className="space-y-5">
      <PageHeader
        title="Settings, Bigha Factors & Audit Log"
        subtitle="Owner-only governance: edit operational rules inline, override village bigha factors, and review the immutable audit trail."
        actions={
          <div className="inline-flex rounded-full bg-white border border-border p-1 shadow-sm">
            {(
              [
                ['settings', 'Config'],
                ['villages', 'Bigha Factors'],
                ['audit', 'Audit Log'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => {
                  setTab(key)
                  setSearch('')
                }}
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
        }
      />

      {/* Search bar */}
      <div className="relative max-w-md">
        <Search
          size={16}
          className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted-foreground pointer-events-none"
        />
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={
            tab === 'settings'
              ? 'Search rules (e.g. deposit, workday, reminder)...'
              : tab === 'villages'
                ? 'Search villages...'
                : 'Filter audit log by action, actor, or entity...'
          }
          className="w-full h-10 rounded-full border border-border bg-white pl-10 pr-4 text-sm shadow-sm focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/15"
        />
      </div>

      {tab === 'settings' && (
        <div className="space-y-4">
          {isLoading && <LoadingCard label="Loading settings..." />}
          {error && <ErrorBanner error={error} onRetry={() => refetch()} />}
          {groupedSettings.map(({ meta, items }) => {
            const Icon = meta.icon
            return (
              <section
                key={meta.id}
                className="bg-white rounded-2xl border border-border shadow-soft overflow-hidden"
              >
                <div className="px-5 py-3.5 border-b border-border bg-muted/25 flex items-center gap-3">
                  <div className="w-9 h-9 rounded-xl bg-secondary text-primary flex items-center justify-center flex-shrink-0">
                    <Icon size={18} />
                  </div>
                  <div>
                    <h2 className="text-sm font-semibold text-primary">
                      {meta.title}
                    </h2>
                    <p className="text-xs text-muted-foreground">
                      {meta.subtitle}
                    </p>
                  </div>
                </div>
                <div className="divide-y divide-border/60">
                  {items.map((s) => (
                    <SettingEditor
                      key={s.key}
                      setting={s}
                      isSaving={updateMutation.isPending && savingKey === s.key}
                      onSave={(value) =>
                        updateMutation.mutate({ key: s.key, value })
                      }
                    />
                  ))}
                </div>
              </section>
            )
          })}
          {!isLoading && !error && groupedSettings.length === 0 && (
            <div className="bg-white rounded-2xl border border-border p-8 text-center text-sm text-muted-foreground">
              No settings match &ldquo;{search}&rdquo;.
            </div>
          )}
        </div>
      )}

      {tab === 'villages' && (
        <section className="bg-white rounded-2xl border border-border shadow-soft overflow-hidden">
          <div className="px-5 py-3.5 border-b border-border bg-muted/25 flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-secondary text-primary flex items-center justify-center">
              <MapPin size={18} />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-primary">
                Per-Village Bigha Conversion
              </h2>
              <p className="text-xs text-muted-foreground">
                Indore placeholder default is 0.2500 acres per bigha. Edit
                inline to override per village.
              </p>
            </div>
          </div>
          {vLoading && (
            <div className="p-6">
              <LoadingCard label="Loading villages..." />
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-muted/15 text-left text-xs uppercase text-muted-foreground">
                  <th className="p-3.5">Village</th>
                  <th className="p-3.5">District</th>
                  <th className="p-3.5">1 Bigha = Acres</th>
                  <th className="p-3.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {filteredVillages.map((v) => (
                  <VillageBighaRow
                    key={v.id}
                    village={v}
                    isSaving={villageMutation.isPending}
                    onSave={(bigha_acres) =>
                      villageMutation.mutate({ id: v.id, bigha_acres })
                    }
                  />
                ))}
                {!vLoading && filteredVillages.length === 0 && (
                  <tr>
                    <td
                      colSpan={4}
                      className="p-8 text-center text-sm text-muted-foreground"
                    >
                      No villages found.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === 'audit' && (
        <section className="bg-white rounded-2xl border border-border shadow-soft overflow-hidden">
          <div className="px-5 py-3.5 border-b border-border bg-muted/25 flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-secondary text-primary flex items-center justify-center">
              <History size={18} />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-primary">
                Immutable Audit Trail
              </h2>
              <p className="text-xs text-muted-foreground">
                Protected by PostgreSQL trigger — updates and deletes are
                blocked at the database level.
              </p>
            </div>
          </div>
          {aLoading && (
            <div className="p-6">
              <LoadingCard label="Loading audit log..." />
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-muted/15 text-left text-xs uppercase text-muted-foreground">
                  <th className="p-3.5">Time (IST)</th>
                  <th className="p-3.5">Actor</th>
                  <th className="p-3.5">Action</th>
                  <th className="p-3.5">Entity</th>
                  <th className="p-3.5">Reason</th>
                </tr>
              </thead>
              <tbody>
                {auditRows.map((a) => (
                  <tr
                    key={a.id}
                    className="border-b border-border/50 last:border-0 hover:bg-muted/20"
                  >
                    <td className="p-3.5 text-xs text-muted-foreground whitespace-nowrap">
                      {formatIstDateTime(a.at)}
                    </td>
                    <td className="p-3.5 text-xs font-semibold text-foreground">
                      {a.actor_name || 'System'}
                    </td>
                    <td className="p-3.5">
                      <span className="inline-block rounded-full bg-secondary px-2.5 py-0.5 font-mono text-[11px] font-semibold text-primary">
                        {a.action}
                      </span>
                    </td>
                    <td className="p-3.5 text-xs">
                      <span className="font-medium">{a.entity}</span>{' '}
                      <span className="text-muted-foreground">
                        #{a.entity_id}
                      </span>
                    </td>
                    <td className="p-3.5 text-xs text-muted-foreground">
                      {a.reason || '—'}
                    </td>
                  </tr>
                ))}
                {!aLoading && auditRows.length === 0 && (
                  <tr>
                    <td
                      colSpan={5}
                      className="p-8 text-center text-sm text-muted-foreground"
                    >
                      No audit entries found.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
