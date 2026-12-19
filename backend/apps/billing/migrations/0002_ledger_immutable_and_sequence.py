"""DB-level guarantees for billing (docs/03):

1. ``ledger_immutable`` trigger: UPDATE/DELETE on billing_ledgerentry raises. Corrections
   are reversing INSERTs, never edits.
2. ``invoice_no_seq`` sequence: invoice numbers ``DAR-YYYY-NNNNNN`` are allocated by the DB
   sequence so they are unique even under concurrency.
"""

from django.db import migrations

FORWARD = """
CREATE FUNCTION forbid_ledger_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'ledger is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER ledger_immutable
BEFORE UPDATE OR DELETE ON billing_ledgerentry
FOR EACH ROW EXECUTE FUNCTION forbid_ledger_mutation();

CREATE SEQUENCE invoice_no_seq;
"""

REVERSE = """
DROP TRIGGER IF EXISTS ledger_immutable ON billing_ledgerentry;
DROP FUNCTION IF EXISTS forbid_ledger_mutation();
DROP SEQUENCE IF EXISTS invoice_no_seq;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(FORWARD, REVERSE),
    ]
