# PIVOT Server

Django 6.1 + Django REST Framework backend for the PIVOT project.

## Apps

| App        | Purpose                          |
|------------|----------------------------------|
| `pivot`    | Project settings and root URLs   |
| `accounts` | Users and authentication         |
| `api`      | REST API endpoints (for the mobile app) |
| `core`     | Shared domain models and logic   |
| `web`      | Server-rendered web views        |
| `live`     | WebRTC connections of live sessions (its own process, `run_live`) |

## Development

In development you run the two Django processes yourself and only the
databases and the object store in Docker:

| Process | Command | Address |
|---|---|---|
| Web app (pages, API) | `python manage.py runserver` | http://127.0.0.1:8000/ |
| Live process (WebRTC) | `python manage.py run_live` | http://127.0.0.1:8100/ (internal API, only Django calls it) |
| Worker (background tasks) | `python manage.py ox_worker --queues analysis` | none: it takes tasks from the database |
| Postgres, TimescaleDB, MinIO | `docker compose up db timeseries minio minio-init` | localhost:5432, 5433, 9090 |

### First time

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
copy .env.example .env          # Windows (cp on macOS / Linux)
```

Then in `.env`:

- set `DJANGO_SECRET_KEY` (see Notes for how to generate one);
- set `LIVE_INTERNAL_TOKEN` to something long and random: `run_live` doesn't
  start without it, and `runserver` sends it with every call to the live process;
- leave `RTC_ICE_SERVERS` empty and `RTC_RELAY_ONLY=False`: the browser reaches
  the live process on localhost directly, no STUN/TURN needed;
- leave `LIVE_INTERNAL_HOST`, `LIVE_INTERNAL_PORT`, `LIVE_INTERNAL_URL` and
  `FILES_DIR` empty (defaults: 127.0.0.1, 8100, and `Server/files` for the
  recordings both processes share);
- `S3_ENDPOINT` must be `http://localhost:9090` (Django runs outside Docker).

Start the services (with the bucket), then set up the database:

```bash
docker compose up -d db timeseries minio minio-init
```

`minio-init` creates the bucket named in `S3_BUCKET` and exits (it does
nothing if the bucket is already there). The MinIO console is at
http://localhost:9091 (log in with `MINIO_USER` / `MINIO_PASSWORD`). Then:

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py seed           # optional: demo trainer, speakers and sessions
```

### Every day

Four terminals, each with the venv activated:

```bash
docker compose up db timeseries minio minio-init   # 1: databases, object store and its bucket
python manage.py runserver              # 2: the web app
python manage.py run_live               # 3: the live process
python manage.py ox_worker --queues analysis   # 4: the worker: each finished talk's analysis
```

- App: http://127.0.0.1:8000/
- Admin: http://127.0.0.1:8000/admin/

`run_live` prints where it listens, the ICE servers and the files folder.
Ctrl+C stops it and closes its open connections and recordings. It doesn't
reload on code changes like `runserver` does: restart it after changing
anything in `live/`. Without it the web app still works, but the live screen
(`/sessions/<id>/live/`) can't connect.

### The worker

Each finished talk's analysis runs in the background: `finish_talk` puts a task
on the `analysis` queue (Django's Tasks framework, the queue is a table in the
database, `django-ox`), and `ox_worker` runs it. A failed analysis is tried
again, 3 attempts in all with a growing wait, before the talk is Failed, and a
task whose worker died goes back to the queue (settings.TASKS). For now it
prints the results in the worker's terminal. Like `run_live` it doesn't reload on code
changes: restart it after changing `core/tasks.py` or the analysis. It needs
the voice analysis tool in `ANALYSIS_HOST_DIR` (`VOICE_ANALYSIS_SCRIPT_NAME`, `.env`).

### Live voice feedback

While a talk records, the live process sends the trainer's screen a voice
point every 5 s (`LIVE_FEEDBACK_SECONDS`), from 10 s into the talk on
(`LIVE_FEEDBACK_MIN_SECONDS`). Each point is the last 30 s of speech, scored
and saved as a `PartialVoiceResult` (`live/Services/FeedbackService.py`).

**Why chunks.** The voice analysis tool needs about 0.35 s per second of
audio, so analysing the whole 30 s again at every mark took 10 to 12 s: the
points came that late, and every other mark was skipped. Instead, each mark
only analyses the audio since the last mark (a chunk, about 5 s, about 2 s of
work), and the 30 s window is put together in Python from the last six chunk
results, which takes no time. The 5 s mark takes a chunk too; it is kept but
nothing is sent before 10 s, so every chunk is 5 s from the start.

How it runs, step by step:

1. Every frame the browser sends goes into the talk's `Recording`
   (`live/models.py`): into its file, and into memory as the audio not
   analysed yet.
2. At each mark, `Recording.take_chunk()` hands over that audio and empties
   it. The tool analyses it in the session's runner (below).
3. `Recording.add_chunk()` adds the result to the recording's chunks and drops
   the oldest while the rest still cover 30 s.
4. `combine_chunks()` (`core/services/VoiceAnalysis.py`) makes the window from
   them, which is scored, saved and sent.

How the chunks combine:

| Measure | Combined as | Same as one 30 s run? |
|---|---|---|
| Speaking rate | syllables over the whole time: (rate x length) summed / total length | yes, but for a syllable cut by a chunk's edge |
| Mean F0, F1, F2, F3, H1-H2, H1-A3 | mean of the chunks, weighted by length | close (exact would need each chunk's voiced time, which the tool doesn't report) |
| F0 range (Q90 - Q10) | weighted mean Q90 minus weighted mean Q10 | an estimate: percentiles don't combine exactly, and pitch moving between chunks is missed, so it reads a bit narrower |

Good to know:

- The chunk results live in memory only, on the `Recording`. The database
  only gets the combined 30 s windows, as before. A restart of the live
  process loses them; the window fills up again over the next 30 s.
- A pause empties the audio and the chunks, so no window mixes audio from
  both sides of a pause. A chunk that was still being analysed when the talk
  paused or ended is dropped.
- A mark that comes while the last chunk is still being analysed is skipped;
  its audio goes into the next chunk, so nothing is left out.
- A chunk the tool can't analyse (silence, or the tool fails) is logged and
  counts as time without syllables for the speaking rate, and is left out of
  the other measures. A window with no analysed chunk sends nothing.
- A point's time is the end of its newest chunk (`end_at`, and `t` on the
  graph), the last audio that was analysed. "Updated N s ago" on the live
  screen counts from there: it reads about 2 s when a point arrives and goes
  up until the next one, 5 s later.
- A 30 s average reacts slowly by nature: after a change in how you speak, a
  point moves one sixth of the way, and the graph shows the change fully
  after 30 s. That is the window, not the speed of the analysis.
- The full talk's result (the worker, above) is one run over the whole talk,
  not chunks.

**The runner.** Starting the tool for every chunk would cost its Python
start-up and imports every time. Instead each live session keeps the tool
loaded in a process of its own (`VoiceRunner`, running
`core/services/voice_runner.py` on `VOICE_ANALYSIS_PYTHON`). It starts with
the session's first audio frame, so the tool has loaded by the first chunk,
gets one WAV path per line and answers one line per chunk, and ends when the
session finishes. The speaker's sex goes to the tool in `VOICE_SEX` when the
runner starts (the tool may read it only once, on import): a session has one
speaker, so it doesn't change. One that crashes or takes
longer than `ANALYSIS_TIMEOUT_SECONDS` is killed, and the next chunk starts a
new one. What the tool prints goes to the live process's output.

**Checking the timing.** `run_live` prints a line per mark and per window:

```text
[feedback] 35 s mark: talk ..., analysing the next 5.00 s from ...
[feedback] talk ...: window of 30.0 s sent after 2.1 s, score 80, pace -6.0, ...
```

"sent after" is how long the chunk took. Under the VS Code debugger it is
slower: `"subProcess": true` attaches debugpy to the runner too. To measure,
run without debugging (Ctrl+F5, or `python manage.py run_live`).

## Common commands

```bash
python manage.py makemigrations   # after changing models
python manage.py migrate
python manage.py test
```
## Docker
```bash
docker compose up --build                              # build 
docker compose exec server python manage.py migrate    # apply database migrations
docker compose exec server python manage.py createsuperuser
docker compose down -v     # deletes the volumes, so all DB data is lost
```
Check it works: open http://localhost:8000/api/health/ 
## Notes

- The database is Postgres, in Docker also in development (see Development).
- Config comes from `.env` (loaded by `python-dotenv`). See `.env.example` for the variables. `.env` is git-ignored.
- Generate a secret key with:
  `python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`
- **TODO:** API authentication isn't set up yet. The plan is token auth with DRF `TokenAuthentication` or `djangorestframework-simplejwt`.
