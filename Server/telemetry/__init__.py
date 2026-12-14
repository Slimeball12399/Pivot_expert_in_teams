"""Telemetry: the boards' stability samples, stored in the time-series
database (TimescaleDB, settings.DATABASES["timeseries"]). Everything in this
app lives there, and nothing else does (pivot/db_routers.py)."""
