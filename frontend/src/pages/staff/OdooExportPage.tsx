import { Download, AlertTriangle } from 'lucide-react'
import { authenticatedFetch } from '@/lib/api-client'
import { toast } from 'sonner'

async function downloadCsv(url: string, filename: string) {
  const resp = await authenticatedFetch(url)
  if (!resp.ok) {
    toast.error('Export failed or feature flag is disabled.')
    return
  }
  const blob = await resp.blob()
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = filename
  link.click()
  URL.revokeObjectURL(link.href)
  toast.success(`Downloaded ${filename}`)
}

export default function OdooExportPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-3xl text-primary">
          Odoo <span className="italic">Export</span>
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Read-only CSV exports formatted for Odoo contacts (
          <code>res.partner</code>) and invoices (<code>account.move</code>).
        </p>
      </div>

      <div className="rounded-xl border border-amber-300 bg-[#FFF2BA] px-4 py-3 text-sm text-[#0F3C65] flex gap-2">
        <AlertTriangle size={18} className="flex-shrink-0 mt-0.5" />
        <span>
          <strong>Test before live import:</strong> These CSVs follow standard
          Odoo 17/18 column names, but have not yet been verified against a live
          Odoo instance. No GST tax line is included (SAC 9986 agricultural
          hire).
        </span>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="bg-white rounded-2xl border shadow-sm p-5 space-y-3">
          <h2 className="font-medium text-primary">Farmers → Odoo Contacts</h2>
          <p className="text-sm text-muted-foreground">
            Exports farmer names, +91 phone numbers, village, state (Madhya
            Pradesh), and preferred language.
          </p>
          <button
            type="button"
            onClick={() =>
              void downloadCsv(
                '/api/v1/export/odoo/contacts',
                'dharti_odoo_contacts.csv'
              )
            }
            className="inline-flex items-center gap-2 rounded-xl bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
          >
            <Download size={16} /> Download Contacts CSV
          </button>
        </div>

        <div className="bg-white rounded-2xl border shadow-sm p-5 space-y-3">
          <h2 className="font-medium text-primary">Bills → Odoo Invoices</h2>
          <p className="text-sm text-muted-foreground">
            Exports non-void invoices linked by external farmer ID, with line
            descriptions, quantities, and rates.
          </p>
          <button
            type="button"
            onClick={() =>
              void downloadCsv(
                '/api/v1/export/odoo/invoices',
                'dharti_odoo_invoices.csv'
              )
            }
            className="inline-flex items-center gap-2 rounded-xl bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
          >
            <Download size={16} /> Download Invoices CSV
          </button>
        </div>
      </div>
    </div>
  )
}
