# Architecture · MeloShelf 0.2.0

## Runtime topology

`python -m meloshelf` starts a loopback-only HTTP server (`127.0.0.1`, unpredictable per-session
token) that serves the interface and a JSON API. The interface polls persisted job state; it does not
assume that a request's completion means work is done.

## Layers

| Layer | Modules | Responsibility |
| --- | --- | --- |
| Domain (pure) | `domain/models.py`, `matching.py`, `decisions.py`, `artists.py`, `outcomes.py` | Rules: tag classification, evidence scoring, automatic approval, artist identity, failure catalogue |
| Application | `application/scanner.py`, `recognition.py`, `jobs.py`, `webapp.py` | Use cases, background jobs, HTTP routing |
| Infrastructure | `infrastructure/database.py`, `repository.py`, `job_store.py`, `match_store.py`, `fingerprint.py`, `music_api.py`, `tags.py` | SQLite, external tools and providers |
| Presentation | `presentation/web/index.html` | Interface; talks to the service through the API only |

The domain layer does not import infrastructure. Application code receives its adapters
(fingerprinter, providers, tag reader, clock) as parameters, which is how the tests substitute them.

## Database

All SQLite access goes through `infrastructure/database.py`.

- **Startup** runs once, before the server accepts requests: WAL mode and versioned migrations
  tracked in `PRAGMA user_version`. Current version: **3**.
  1. tracks, remote cache, match results
  2. job tables (`jobs`, `job_items`)
  3. `match_results.recording_status`, `app_settings`
- **Connections** are short-lived and per operation; no connection is shared between threads.
- **Reads** use `Database.read()` (query-only, concurrent under WAL).
- **Writes** use `Database.write()`: `BEGIN IMMEDIATE`, committed on success, rolled back on error.
  Writers in one process are serialized by a per-file lock.
- **Slow work stays outside transactions**: tag reading, fingerprinting and network calls.
- **Failures are visible**: a lock beyond the timeout is `DatabaseBusyError` → HTTP 503 with an explanation.

### Tables

| Table | Purpose |
| --- | --- |
| `tracks` | Index of files: path, size, mtime, raw tags, tag classification |
| `remote_cache` | Fingerprints, AcoustID and MusicBrainz responses, keyed by content |
| `match_results` | Candidates with evidence per file version; `decision` (user), `recording_status` (automatic) |
| `jobs` | One row per scan or identification run: state, stage, root, summary |
| `job_items` | One row per file per job: state, failure code, detail |
| `app_settings` | Key/value settings, e.g. the auto-approval threshold |

## Feature flow

1. **Scan** (`POST /api/scan`). The job discovers files first (count shown), then indexes them in
   batches. Each batch commits the index rows and their job items together. Unchanged files are
   skipped by size and modification time. A file that changes while being read is reported, not indexed.
2. **Identify** (`POST /api/identify`). Only files without a current result are queued. For each:
   fingerprint (cached) → AcoustID (cached, rate-limited, retried on transient errors) →
   MusicBrainz enrichment (cached) → evidence scoring → automatic decision → stored result.
3. **Review** (`/api/decision`). A user accepts or rejects a proposal; a rejection is kept.

## Recognition and decisions

- `domain/matching.py` scores each candidate on a 0–100 heuristic from the provider's score
  (weighted), duration agreement, title and artist agreement with reliable tags, and version
  markers. The provider score is stored beside it; the heuristic is not a probability.
- `domain/decisions.py` maps evidence to a recording status: `AUTO_APPROVED`, `USER_APPROVED`,
  `NEEDS_REVIEW`, `REJECTED`, `UNIDENTIFIED`. Automatic approval requires the threshold, at
  least one agreeing signal and no contradiction. Ambiguous and conflicting evidence goes to review.
  `EDITION_PENDING` marks recordings that appear on several albums.
- `MatchStore.reevaluate()` recomputes statuses from stored evidence after a threshold change.

## Artist identity

`domain/artists.py` derives a comparison key (case, accents, punctuation) and parses credits.
A featuring marker splits the featured artist off the primary. A collaboration is split only when its
leading name is an artist already established in the library. Raw tags are never rewritten.
`LibraryRepository.artist_identities()` groups distinct credit strings in Python, so the cost follows
the number of distinct credits rather than tracks.

## API

| Method and path | Purpose |
| --- | --- |
| `GET /api/activity` | Library totals and job cards (state, counters, current file, errors, controls) |
| `GET /api/status` | Compact status for older clients |
| `GET /api/config` | Chromaprint and credential availability, version, database path |
| `GET /api/stats` | Track counts by tag status |
| `GET /api/tracks?limit=&offset=&q=&status=` | Paged tracks with identification state; total |
| `GET /api/artists` | Raw-tag artist aggregate (kept for compatibility) |
| `GET /api/artist-identities` | Canonical artists with track, album and featured counts |
| `GET /api/albums?limit=&offset=&q=&artist=&sort=` | Album aggregate |
| `GET /api/matches?limit=&offset=` | Stored results with candidates and evidence |
| `GET /api/jobs/errors?job_id=&code=` | Per-file failure details and the outcome explanation |
| `POST /api/scan` `{folder}` | Start, or resume, a scan of a folder |
| `POST /api/identify` `{limit, offline}` | Start, or resume, identification of unresolved files |
| `POST /api/jobs/{pause,resume,cancel,retry}` `{job_id}` | Job control |
| `POST /api/stop` | Pause all running jobs |
| `POST /api/decision` `{path, decision, recording_id}` | Record a review decision |

POST requests require `X-MeloShelf-Token`, embedded in the page, and are checked against Host and Origin.

## Side effects

Only the application database is written. Audio files are read (tags and, for fingerprints, decoded
by `fpcalc`) and are **never** retagged, renamed, moved or deleted. External requests carry
fingerprints, durations and recording identifiers only.

## Known limits

- No catalogue (MusicBrainz) artist IDs are stored yet, so same-name artists are not separated.
- `/api/activity` recomputes aggregates on each poll (about 116 ms at 50,000 tracks).
- The interface does not yet show automatic approvals distinctly from user decisions.
- Album editions, artwork, localization, QA rounds and the safety engine are not built.
