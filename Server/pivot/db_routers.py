"""Which database each model lives in: the telemetry app in the time-series
database (settings.DATABASES["timeseries"]), everything else in the main one.
Reads, writes and migrations all follow it, so code never needs .using().

Migrations run per database: `python manage.py migrate` for the main one,
`python manage.py migrate --database=timeseries` for telemetry.
"""

TIMESERIES_APPS = {"telemetry"}


class TimeseriesRouter:
    def db_for_read(self, model, **hints):
        return "timeseries" if model._meta.app_label in TIMESERIES_APPS else None

    def db_for_write(self, model, **hints):
        return "timeseries" if model._meta.app_label in TIMESERIES_APPS else None

    def allow_relation(self, obj1, obj2, **hints):
        """No relations between the two databases."""
        return (obj1._meta.app_label in TIMESERIES_APPS) == (obj2._meta.app_label in TIMESERIES_APPS)

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        """Telemetry's tables only in timeseries, every other app's only in default."""
        return (app_label in TIMESERIES_APPS) == (db == "timeseries")
