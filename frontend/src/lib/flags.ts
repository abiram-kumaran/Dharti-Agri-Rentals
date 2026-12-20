import { useQuery } from '@tanstack/react-query'

export type FeatureFlagName =
  | 'FEATURE_CAPACITY_PLANNER'
  | 'FEATURE_FAIRNESS_LEDGER'
  | 'FEATURE_REPLAN'
  | 'FEATURE_AREA_LEDGER'
  | 'FEATURE_ODOO_EXPORT'

export type FeatureFlags = Record<FeatureFlagName, boolean>

export const DEFAULT_FLAGS: FeatureFlags = {
  FEATURE_CAPACITY_PLANNER: false,
  FEATURE_FAIRNESS_LEDGER: false,
  FEATURE_REPLAN: false,
  FEATURE_AREA_LEDGER: false,
  FEATURE_ODOO_EXPORT: false,
}

function envOverride(name: FeatureFlagName): boolean | undefined {
  const raw = (import.meta.env as Record<string, string | undefined>)[
    `VITE_${name}`
  ]
  if (raw === undefined) return undefined
  return ['1', 'true', 'yes', 'on'].includes(raw.trim().toLowerCase())
}

async function fetchFlags(): Promise<FeatureFlags> {
  try {
    const resp = await fetch('/api/v1/features')
    if (!resp.ok) return { ...DEFAULT_FLAGS }
    const data = (await resp.json()) as Partial<FeatureFlags>
    return {
      FEATURE_CAPACITY_PLANNER:
        envOverride('FEATURE_CAPACITY_PLANNER') ??
        Boolean(data.FEATURE_CAPACITY_PLANNER),
      FEATURE_FAIRNESS_LEDGER:
        envOverride('FEATURE_FAIRNESS_LEDGER') ??
        Boolean(data.FEATURE_FAIRNESS_LEDGER),
      FEATURE_REPLAN:
        envOverride('FEATURE_REPLAN') ?? Boolean(data.FEATURE_REPLAN),
      FEATURE_AREA_LEDGER:
        envOverride('FEATURE_AREA_LEDGER') ?? Boolean(data.FEATURE_AREA_LEDGER),
      FEATURE_ODOO_EXPORT:
        envOverride('FEATURE_ODOO_EXPORT') ?? Boolean(data.FEATURE_ODOO_EXPORT),
    }
  } catch {
    return {
      FEATURE_CAPACITY_PLANNER:
        envOverride('FEATURE_CAPACITY_PLANNER') ?? false,
      FEATURE_FAIRNESS_LEDGER: envOverride('FEATURE_FAIRNESS_LEDGER') ?? false,
      FEATURE_REPLAN: envOverride('FEATURE_REPLAN') ?? false,
      FEATURE_AREA_LEDGER: envOverride('FEATURE_AREA_LEDGER') ?? false,
      FEATURE_ODOO_EXPORT: envOverride('FEATURE_ODOO_EXPORT') ?? false,
    }
  }
}

export function useFeatureFlags() {
  const query = useQuery({
    queryKey: ['feature-flags'],
    queryFn: fetchFlags,
    staleTime: 60_000,
    placeholderData: DEFAULT_FLAGS,
  })
  return {
    flags: query.data ?? DEFAULT_FLAGS,
    isLoading: query.isLoading,
  }
}

export function isFeatureEnabled(
  flags: FeatureFlags | undefined,
  name: FeatureFlagName
): boolean {
  return Boolean(flags?.[name])
}
