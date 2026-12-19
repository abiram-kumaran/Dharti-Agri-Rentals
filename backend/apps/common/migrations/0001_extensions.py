from django.contrib.postgres.operations import BtreeGistExtension, TrigramExtension
from django.db import migrations


class Migration(migrations.Migration):
    """Install required PostgreSQL extensions first.

    btree_gist lets a GiST exclusion constraint mix equality (machine_id WITH =) and
    range overlap (blocked_period WITH &&) — the database-level proof against double booking.
    """

    initial = True

    dependencies = []

    operations = [
        BtreeGistExtension(),
        TrigramExtension(),
    ]
