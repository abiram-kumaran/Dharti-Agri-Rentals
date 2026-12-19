import { useQuery } from '@tanstack/react-query'
import { Ruler } from 'lucide-react'
import { apiJson } from '@/lib/api-client'

interface DisputeJob {
  id: number
  booking_id: number
  status: string
  farmer: { name: string }
  field: { village: string | null }
  claimed_area_acres: string | null
  claimed_area_value: string | null
  claimed_unit: string | null
  measured_area_acres: string | null
  billed_area_acres: string | null
  area_source: string | null
  tolerance_pct: string | null
  dispute_note: string
}

export default function AreaLedgerPage() {
  const disputes = useQuery({
    queryKey: ['area-ledger-disputes'],
    queryFn: () => apiJson<{ count: number; results: DisputeJob[] }>('/api/v1/area-ledger/disputes'),
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-3xl text-primary flex items-center gap-2">
          <Ruler size={26} />
          Area <span className="italic">Ledger</span>
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Claimed vs measured vs billed area with provenance. GPS measurements carry an honest ±10% tolerance band.
        </p>
      </div>

      <div className="bg-white rounded-2xl border shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b font-medium text-primary">Area Disputes Pending Review</div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-left text-xs uppercase text-muted-foreground">
              <tr>
                <th className="px-4 py-3">Job / Token</th>
                <th className="px-4 py-3">Farmer</th>
                <th className="px-4 py-3">Claimed</th>
                <th className="px-4 py-3">Measured (±tol)</th>
                <th className="px-4 py-3">Billed</th>
                <th className="px-4 py-3">Source</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {disputes.data?.results.map((j) => (
                <tr key={j.id}>
                  <td className="px-4 py-3 font-medium">Job #{j.id} · #{j.booking_id}</td>
                  <td className="px-4 py-3">{j.farmer.name} ({j.field.village || '—'})</td>
                  <td className="px-4 py-3">
                    {j.claimed_area_acres ?? '—'} ac
                    {j.claimed_area_value && j.claimed_unit && (
                      <div className="text-xs text-muted-foreground">
                        ({j.claimed_area_value} {j.claimed_unit})
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    {j.measured_area_acres ?? '—'} ac
                    <div className="text-xs text-muted-foreground">±{j.tolerance_pct ?? '10'}% band</div>
                  </td>
                  <td className="px-4 py-3">{j.billed_area_acres ? `${j.billed_area_acres} ac` : 'Held in draft'}</td>
                  <td className="px-4 py-3 uppercase text-xs">{j.area_source || 'manual'}</td>
                  <td className="px-4 py-3">{j.status}</td>
                </tr>
              ))}
              {!disputes.isLoading && !disputes.data?.results.length && (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-muted-foreground">
                    No area disputes currently flagged.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

