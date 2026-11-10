# MeloShelf

**A local-first music library organizer.** MeloShelf reads the music folder you choose, indexes
every track, identifies recordings from their sound, and proposes what each file should be called
and where it belongs. It runs on your own computer and serves its interface on a loopback address.

> **Current release: 0.2.0, read-only.** MeloShelf does not rename, retag, move, overwrite or
> delete any audio file. The file-safety engine is not built yet. See [Project status](#project-status).

## Contents

- [What it does today](#what-it-does-today)
- [Project status](#project-status)
- [Windows setup](#windows-setup)
- [Configuring identification](#configuring-identification)
- [Running MeloShelf](#running-meloshelf)
- [Automatic approval](#automatic-approval)
- [Recovery and resuming](#recovery-and-resuming)
- [How it works](#how-it-works)
- [Project layout](#project-layout)
- [Development and tests](#development-and-tests)
- [Security and privacy](#security-and-privacy)
- [Roadmap](#roadmap)
- [License](#license)

## What it does today

- **Scans a folder recursively** for `.mp3 .flac .m4a .aac .ogg .opus .wav .aiff .aif`. Symbolic links are skipped. A scan can be paused, resumed or cancelled.
- **Incremental scans.** A second scan reads only files that are new or changed. Deleted files leave the index; the files themselves are never touched.
- **Reads existing tags** (title, artist, album, year) and classifies each track as tagged, incomplete or without usable tags.
- **Identifies recordings** by computing a Chromaprint fingerprint and looking it up on AcoustID, then enriching candidates from MusicBrainz. Results and lookups are cached.
- **Scores candidates on evidence.** Duration, existing tags and the provider's match strength are combined into a MeloShelf score used for ranking. It is a heuristic, not a probability.
- **Approves confident recordings automatically** (see [Automatic approval](#automatic-approval)). Album editions are never chosen automatically.
- **Explains failures.** Each file's problem is shown with a plain-language reason and whether it can be retried.
- **Recovers.** Jobs survive a restart and resume from the last committed file.

## Project status

Statuses describe evidence:
`VALIDATED` — tested with the real tool or real files on the named platform;
`GREEN` — automated tests pass, with external services mocked where noted;
`IN_PROGRESS` — partly built; `BLOCKED` — waiting on a prerequisite; `NOT_STARTED`.

| Area | Status | Notes |
| --- | --- | --- |
| Folder scanning and incremental rescans | VALIDATED (Windows) | Real folder of 5,140 files: 0 re-read on rescan; see `docs/PHASE_A_EVIDENCE.md` |
| Tag reading | VALIDATED (Windows) | Mutagen; real files |
| SQLite index and concurrency | VALIDATED (Windows) | Concurrency, restart, integrity check |
| Durable jobs, pause/resume/cancel/retry | GREEN; interface VALIDATED (Windows) | Real browser clicks |
| Error explanations | GREEN | Outcome catalogue |
| Evidence scoring and ranking | GREEN | Reproducible tests |
| Automatic approval policy | GREEN | Policy and persistence tested; not yet shown in the interface |
| Chromaprint (`fpcalc`) | BLOCKED on this machine | Installed at a non-PATH location; add it to `PATH` (see setup) |
| AcoustID identification | BLOCKED (needs your key) | Mocked tests only |
| MusicBrainz enrichment | GREEN (mocked) | Needs a contact User-Agent to run live |
| Canonical artist grouping | GREEN | Conservative: no catalogue IDs yet |
| Album editions | NOT_STARTED | Phase B |
| Artist and album artwork | NOT_STARTED | Phase C |
| Duplicate detection | NOT_STARTED | Phase D |
| Localization | NOT_STARTED | |
| File organization (move, rename, tag write) | NOT_STARTED | Disabled until the safety engine is validated |

**Platforms:** developed and run on Windows 11 with Python 3.13. macOS and Linux are untested.

## Windows setup

You need Python 3.11 or newer, and PowerShell.

```powershell
git clone https://github.com/Danieljucke/MeloShelf.git
cd MeloShelf
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
```

Use the interpreter inside `.venv` explicitly, as above, so packages are installed in the right place.

## Configuring identification

**Recommended: save the settings in MeloShelf.** Open **Settings → Identification services**. The AcoustID
key is stored in your operating system's credential store (Windows Credential Manager, macOS Keychain or
Linux Secret Service). It is never written to the database or to a file, never shown again, and never sent
to anything except AcoustID when you run identification. The MusicBrainz contact and the Chromaprint
location are saved in MeloShelf's library database. Each row shows whether the item is configured and where
it came from, and each has a **Test** button.

Precedence: a value saved in MeloShelf is used first; environment variables (`MELOSHELF_ACOUSTID_KEY`,
`MELOSHELF_MUSICBRAINZ_USER_AGENT`, `MELOSHELF_FPCALC`) are used when nothing is saved. Environment variables
belong to the process that starts MeloShelf, so a value set in one terminal is not visible to another
program. At startup MeloShelf prints one line per requirement (`OK`, `MISSING` or `FAILED`) without any value.

### 1. Chromaprint (`fpcalc`)

1. Download the Chromaprint command-line build for Windows from the [Chromaprint project page](https://acoustid.org/chromaprint).
2. Extract it to a folder you control, for example `C:\Tools\chromaprint`.
3. Add that folder to your user `PATH` (Settings → System → About → Advanced system settings → Environment Variables), then open a **new** PowerShell window.
4. Check it works:

```powershell
fpcalc -version
```

If you cannot add it to `PATH`, MeloShelf reports "Chromaprint (fpcalc) is not installed" and disables the identification button until it can run `fpcalc`.

### 2. AcoustID key

Create your own free application key at https://acoustid.org/new-application. Keep it private.

```powershell
$env:MELOSHELF_ACOUSTID_KEY = 'your-own-key'
```

To make it permanent for your account:

```powershell
[Environment]::SetEnvironmentVariable('MELOSHELF_ACOUSTID_KEY', 'your-own-key', 'User')
```

Open a new PowerShell window afterwards. Never commit the key or paste it into an issue.

### 3. MusicBrainz contact (optional)

MusicBrainz asks for a User-Agent that identifies the application and a contact:

```powershell
$env:MELOSHELF_MUSICBRAINZ_USER_AGENT = 'MeloShelf/0.2.0 (you@example.com)'
```

Without it, MeloShelf skips release enrichment rather than sending an anonymous request.

Limits respected by the application: AcoustID three requests per second, MusicBrainz one per second.
Only fingerprints and durations are sent to AcoustID; never audio.

## Running MeloShelf

```powershell
.\.venv\Scripts\python.exe -m meloshelf
```

The application prints its address (`http://127.0.0.1:<port>/`) and opens it in your browser.

| Option | Effect |
| --- | --- |
| `--no-browser` | Do not open a browser |
| `--port N` | Use a fixed loopback port |
| `--db PATH` | Use another library file (default `%USERPROFILE%\.meloshelf\library.sqlite3`) |

Typical first session: **Scan folder** → type the full folder path → wait for *Completed* →
open **Identify** → **Analyze fingerprints**. Use *Use cached results only* to avoid network requests.

## Automatic approval

A recording is approved automatically when its MeloShelf score is at least the threshold
(default **80**, configurable from 50 to 100), at least one independent signal agrees (title,
artist or duration), and no reliable tag or duration contradicts it. Ambiguous or conflicting
evidence stays in review.

- Auto-approval confirms the **recording identity** only. It does not choose an album edition and does not modify a file.
- A decision you make yourself always wins and is never silently replaced.
- Changing the threshold recomputes statuses from stored evidence; no provider is contacted and your decisions are kept.

## Recovery and resuming

Jobs and their per-file progress are stored in the library database. If MeloShelf closes or the
computer restarts during a scan or identification, the job appears as **Interrupted**. Use
**Resume** to continue from the last committed batch; files already done are not read again.
Details are in [docs/RECOVERY.md](docs/RECOVERY.md).

## How it works

```
Browser (127.0.0.1) ──► local service ──► scanner ──► your audio files (read only)
                              │          recognition ──► fpcalc, AcoustID, MusicBrainz
                              ▼
                       SQLite library: tracks, jobs, cache, decisions, settings
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for layers, the database concurrency model and the API.

## Project layout

```
src/meloshelf/
├── __main__.py                  command-line entry point
├── domain/                      pure rules, no I/O
│   ├── models.py                track model and tag classification
│   ├── matching.py              evidence scoring
│   ├── decisions.py             automatic approval policy
│   ├── artists.py               canonical artist identity
│   └── outcomes.py              failure catalogue
├── application/                 use cases
│   ├── scanner.py               folder discovery and tag reading
│   ├── recognition.py           fingerprint → lookup → proposal
│   ├── jobs.py                  durable scan and identification jobs
│   └── webapp.py                loopback HTTP service
├── infrastructure/              adapters
│   ├── database.py              SQLite setup, migrations, read/write coordination
│   ├── repository.py            track index and aggregates
│   ├── job_store.py             persisted jobs and items
│   ├── match_store.py           lookup cache, decisions, settings
│   ├── fingerprint.py           fpcalc adapter
│   ├── music_api.py             AcoustID and MusicBrainz clients
│   └── tags.py                  tag reader
└── presentation/web/index.html  the interface
tests/                           automated tests (see docs/PHASE_A_EVIDENCE.md)
scripts/benchmark_scan.py        synthetic scale benchmark
docs/                            architecture, evidence, recovery, Phase B plan
```

## Development and tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\benchmark_scan.py --files 10000 --work <empty folder>
```

Tests use mocked providers unless a live test's prerequisites are present; live tests are skipped
and report which prerequisite is missing. The test count and results are recorded in
[docs/PHASE_A_EVIDENCE.md](docs/PHASE_A_EVIDENCE.md).

Work is test-first. Commits follow Conventional Commits, and branches are `main`, `dev`, `test`, `bug` and `qa`.

## Security and privacy

- The service listens on `127.0.0.1` only, checks the `Host` and `Origin` headers, and requires a per-session token for state-changing requests.
- Audio is never uploaded. AcoustID receives a fingerprint and duration; MusicBrainz receives recording identifiers.
- Keys and contacts come from environment variables and are never stored in the repository or sent to the browser.
- File names and tags are escaped before display and never passed to a shell.

## Roadmap

1. **Phase A (finishing):** live identification check on a small controlled set; show automatic approvals in the interface.
2. **Phase B:** album editions and edition selection — see [docs/PHASE_B_PLAN.md](docs/PHASE_B_PLAN.md).
3. **Phase C:** artist photographs and album artwork from verified sources; cached thumbnails.
4. **Phase D:** duplicate detection (exact, different encodings, related recordings). Never deletes automatically.
5. **Safety engine:** transaction journal, backups, verification and crash recovery, validated before any file change is enabled.
6. **Interface:** QA rounds, artist cleanup, collapsible sidebar, localization.

## License

No license has been chosen yet. Until one is added, all rights are reserved by the author.
