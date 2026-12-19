"""Make accounts_auditlog append-only at the PostgreSQL level (PE Phase 1)."""

from django.db import migrations

FORWARD = """
CREATE FUNCTION forbid_auditlog_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit log is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER auditlog_immutable
BEFORE UPDATE OR DELETE ON accounts_auditlog
FOR EACH ROW EXECUTE FUNCTION forbid_auditlog_mutation();
"""

REVERSE = """
DROP TRIGGER IF EXISTS auditlog_immutable ON accounts_auditlog;
DROP FUNCTION IF EXISTS forbid_auditlog_mutation();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_appsetting_defaults"),
    ]

    operations = [
        migrations.RunSQL(FORWARD, REVERSE),
    ]

