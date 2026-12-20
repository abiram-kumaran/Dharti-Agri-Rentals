import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Search, Plus, BookOpen } from 'lucide-react'
import { toast } from 'sonner'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import {
  PageHeader,
  LoadingCard,
  ErrorBanner,
  EmptyState,
  formatINR,
  formatIstDateTime,
} from '@/components/ui/DataUI'

interface FarmerRow {
  id: number
  name: string
  phone: string
  village: { id: number; name: string } | string
  language: string
  field_count?: number
}

interface Village {
  id: number
  name: string
}

interface StatementResponse {
  farmer: { id: number; name: string; phone: string }
  balances: Record<string, string>
  entries: Array<{
    id: number
    account: string
    entry_type: string
    amount: string
    ref_type: string
    ref_id: string
    created_at: string
  }>
}

export default function FarmersPage() {
  const qc = useQueryClient()
  const [search, setSearch] = useState('')
  const [showNew, setShowNew] = useState(false)
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [villageId, setVillageId] = useState('')
  const [statementId, setStatementId] = useState<number | null>(null)

  const { data: villages = [] } = useQuery({
    queryKey: ['villages'],
    queryFn: () => apiJson<Village[]>('/api/v1/villages'),
  })

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['farmers', search],
    queryFn: () =>
      apiJson<{ count: number; results: FarmerRow[] }>(
        `/api/v1/farmers?page_size=50${search.trim() ? `&search=${encodeURIComponent(search.trim())}` : ''}`
      ),
  })

  const { data: statement, isLoading: stmtLoading } = useQuery({
    queryKey: ['farmer-statement', statementId],
    queryFn: () =>
      apiJson<StatementResponse>(`/api/v1/farmers/${statementId}/statement`),
    enabled: statementId != null,
  })

  const createMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/farmers', {
        method: 'POST',
        body: JSON.stringify({
          name: name.trim(),
          phone: phone.trim(),
          village_id: Number(villageId || villages[0]?.id),
        }),
      }),
    onSuccess: () => {
      toast.success('Farmer record created')
      setName('')
      setPhone('')
      setShowNew(false)
      void qc.invalidateQueries({ queryKey: ['farmers'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const rows = data?.results || []

  return (
    <div className="space-y-5">
      <PageHeader
        title="Farmers (Khata)"
        subtitle={`${data?.count ?? 0} farmers registered across Indore villages`}
        actions={
          <button
            type="button"
            onClick={() => setShowNew((v) => !v)}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium"
          >
            <Plus size={16} /> Add Farmer
          </button>
        }
      />

      {showNew && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            createMutation.mutate()
          }}
          className="bg-white rounded-2xl border border-border p-4 grid grid-cols-1 md:grid-cols-4 gap-3 items-end shadow-soft"
        >
          <div>
            <label htmlFor="fm-name" className="block text-xs font-medium mb-1">
              Full Name
            </label>
            <input
              id="fm-name"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full"
            />
          </div>
          <div>
            <label
              htmlFor="fm-phone"
              className="block text-xs font-medium mb-1"
            >
              Mobile Number
            </label>
            <input
              id="fm-phone"
              type="tel"
              required
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="98XXXXXXXX"
              className="w-full"
            />
          </div>
          <div>
            <label
              htmlFor="fm-village"
              className="block text-xs font-medium mb-1"
            >
              Village
            </label>
            <select
              id="fm-village"
              value={villageId || String(villages[0]?.id || '')}
              onChange={(e) => setVillageId(e.target.value)}
              className="w-full"
            >
              {villages.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </div>
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="flex-1 bg-primary text-primary-foreground py-2 rounded-lg text-sm font-medium"
            >
              Save
            </button>
            <button
              type="button"
              onClick={() => setShowNew(false)}
              className="px-3 py-2 border border-border rounded-lg text-sm"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      <div className="relative max-w-md">
        <Search
          size={16}
          className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground"
        />
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search farmer name or phone..."
          className="w-full pl-9 bg-white"
        />
      </div>

      {statementId != null && (
        <div className="bg-white rounded-2xl border-2 border-primary/30 p-5 space-y-3 shadow-soft">
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-display text-primary">
              Khata Statement — {statement?.farmer?.name || `#${statementId}`}
            </h3>
            <button
              type="button"
              onClick={() => setStatementId(null)}
              className="text-xs px-3 py-1 border border-border rounded-lg"
            >
              Close
            </button>
          </div>
          {stmtLoading ? (
            <LoadingCard label="Loading ledger..." />
          ) : (
            <>
              <div className="flex flex-wrap gap-4 text-sm">
                <div>
                  DUES Balance:{' '}
                  <strong className="text-destructive">
                    {formatINR(statement?.balances?.DUES)}
                  </strong>
                </div>
                <div>
                  DEPOSIT Held:{' '}
                  <strong className="text-primary">
                    {formatINR(statement?.balances?.DEPOSIT)}
                  </strong>
                </div>
              </div>
              <div className="overflow-x-auto max-h-64">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-muted-foreground">
                      <th className="py-1.5 pr-2">Date</th>
                      <th className="py-1.5 px-2">Account</th>
                      <th className="py-1.5 px-2">Type</th>
                      <th className="py-1.5 px-2">Ref</th>
                      <th className="py-1.5 pl-2 text-right">Amount</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(statement?.entries || []).map((e) => (
                      <tr key={e.id} className="border-b border-border/40">
                        <td className="py-1.5 pr-2">
                          {formatIstDateTime(e.created_at)}
                        </td>
                        <td className="py-1.5 px-2">{e.account}</td>
                        <td className="py-1.5 px-2">{e.entry_type}</td>
                        <td className="py-1.5 px-2">
                          {e.ref_type} #{e.ref_id}
                        </td>
                        <td
                          className={`py-1.5 pl-2 text-right font-semibold ${Number(e.amount) < 0 ? 'text-success' : 'text-destructive'}`}
                        >
                          {formatINR(e.amount)}
                        </td>
                      </tr>
                    ))}
                    {(statement?.entries || []).length === 0 && (
                      <tr>
                        <td
                          colSpan={5}
                          className="py-4 text-center text-muted-foreground"
                        >
                          No ledger entries yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}

      {isLoading && <LoadingCard />}
      {error && <ErrorBanner error={error} onRetry={() => refetch()} />}
      {!isLoading && !error && rows.length === 0 && (
        <EmptyState title="No farmers found" />
      )}

      {rows.length > 0 && (
        <div className="bg-white rounded-2xl border border-border overflow-x-auto shadow-soft">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="p-3">Name</th>
                <th className="p-3">Phone</th>
                <th className="p-3">Village</th>
                <th className="p-3">Fields</th>
                <th className="p-3 text-right">Khata</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((f) => (
                <tr
                  key={f.id}
                  className="border-b border-border/50 last:border-0"
                >
                  <td className="p-3 font-medium">{f.name}</td>
                  <td className="p-3 font-mono text-xs">{f.phone}</td>
                  <td className="p-3">
                    {typeof f.village === 'string'
                      ? f.village
                      : f.village?.name}
                  </td>
                  <td className="p-3">{f.field_count ?? 0}</td>
                  <td className="p-3 text-right">
                    <button
                      type="button"
                      onClick={() => setStatementId(f.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-border text-xs font-medium hover:bg-secondary/60"
                    >
                      <BookOpen size={13} /> Statement
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
