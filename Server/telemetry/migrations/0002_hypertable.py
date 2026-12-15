"""Makes the samples table a TimescaleDB hypertable: stored in chunks by
`time`, so it can hold millions of rows and still be read fast by time range.
Its primary key (session_id, time) has the time column, as TimescaleDB needs.

The timescaledb image already has the extension in its databases; creating it
"if not exists" keeps this working on any other Postgres with TimescaleDB.
migrate_data: any rows already in the table move into the chunks.

Only runs in the timeseries database (pivot/db_routers.py). Not reversible:
a hypertable can't be turned back into a plain table.
"""

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("telemetry", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            "CREATE EXTENSION IF NOT EXISTS timescaledb;",
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            "SELECT create_hypertable('telemetry_stabilitysample', by_range('time'),"
            " if_not_exists => TRUE, migrate_data => TRUE);",
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
