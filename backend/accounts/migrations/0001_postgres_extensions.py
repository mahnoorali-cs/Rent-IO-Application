# Turns on the PostgreSQL extensions the schema needs, before any table is created.
from django.contrib.postgres.operations import BtreeGistExtension, CITextExtension, TrigramExtension
from django.db import migrations


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        CITextExtension(),       # case-insensitive text
        TrigramExtension(),      # pg_trgm: "Search city, area or society"
        BtreeGistExtension(),    # btree_gist: no-overlap rules for boosts and tenancies
    ]
