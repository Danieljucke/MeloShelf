# MeloShelf

**A local-first music organizer.** Point MeloShelf at a folder of mixed music and at an empty
destination folder. It scans the music, keeps the files whose tags are reliable as they are,
identifies the ones that are not (from their sound), and **copies** everything into the destination
as `Artist/Album/NN - Title.ext`. Files it cannot identify with confidence are copied, untouched, to
a separate `À vérifier` folder for you to look at. It runs on your own computer and serves its
interface on a loopback address.

> **Your original files are never changed.** MeloShelf copies; it does not move, rename, retag or
> delete your source library, and there is no Move or Delete mode. Metadata and covers are written
> only into the *copies* in the destination folder.

## Contents

- [Organizing your music](#organizing-your-music)
- [What else it does](#what-it-does-today)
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

## Organizing your music

1. **Home → choose the music folder and the organized folder → Organize my music.** One
   confirmation, then it runs on its own. The organized folder cannot be, or sit inside, the music
   folder (and the reverse), and the free space on its drive is checked first.
2. **Phases are reported separately and honestly:** scanning, completing missing information,
   planning, looking for album covers, copying. A finished scan is not a finished organization;
   the result screen lists files found, organized, completed automatically, to review, already
   organized and failed, and says so when recognition could not run (for example, Chromaprint is
   missing) instead of presenting an organized library that was never identified.
3. **What counts as reliable:** a file with a real title, an artist, and tags that do not contradict
   its file name keeps its own metadata and is **not** sent to AcoustID. Numeric or random file
   names, download ids, missing, generic or contradictory tags are looked up with the existing
   Chromaprint + AcoustID + MusicBrainz pipeline. An album is never invented: a recognised song is
   given an album only when the evidence supports one release.
4. **Needs Review:** anything unresolved (no match, weak evidence, live/studio unclear, contradictory
   tags) is copied unchanged to `À vérifier` and listed under *Needs Review* with the reason, the
   candidates the evidence suggested and an audio player. Fill in title/artist/album, or pick a
   candidate, and the next run files it properly and removes its review copy.
5. **Organized Library:** your music as it sits in the organized folder, by artist and album, with
   each album's cover labelled **Confirmed** (the album's own embedded art, a cover you chose, or the
   cover of a release the recognised recordings agree on), **Suggested, not verified** (a catalogue
   search found an album with the same title and artist; shown for you to accept) or **No cover
   found**. Only confirmed covers are embedded in copies; accepting a suggestion makes it your
   choice and adds it to that album's copies.

**Safety of the copy engine.** Every file is hashed, copied to a temporary name beside its
destination, flushed, verified byte for byte, checked against a changed source, tagged (copy only),
and then atomically renamed into place. Nothing overwrites an existing file: collisions get
` (2)`, ` (3)`. A durable journal records each step, so a crash, a closed window or a power cut leaves
no half-written file and the next run adopts what was already published instead of duplicating it.
Re-running the same organization copies nothing. Pause, resume and cancel work between files.

**Verified behaviour (Windows, this repository).** A temporary library of 916 mixed files — tagged
songs from several artists, a three-track album, numeric and generic file names, real untagged songs
copied from a personal library, duplicate names and an embedded-art file — was organized through
the real application and a real browser: the destination held exactly the 916 files by artist and
album, the source hashes were identical before and after, a re-run copied 0, and a process killed
mid-copy resumed to exactly 916 files with no partial or duplicated copy. Album covers were fetched
from the live MusicBrainz and Cover Art Archive services.

**Known limits.** Recognition quality is whatever AcoustID and MusicBrainz return: many real
songs do not match with enough confidence and are sent to review rather than guessed. Translations of
the interface into the seven non-English languages are machine drafts that **native speakers have not
reviewed**. Only Windows has been tested.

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
| Chromaprint (`fpcalc`) | VALIDATED (Windows) | Found on PATH or in a standard install folder; a changed location applies without a restart |
| AcoustID identification | VALIDATED (Windows) | Live lookups on a small controlled set; needs your key |
| MusicBrainz enrichment | VALIDATED (Windows) | Live; needs a contact User-Agent |
| Canonical artist grouping | GREEN | Conservative: no catalogue IDs yet |
| Album editions | GREEN | Never chosen automatically |
| Artist and album artwork | VALIDATED (Windows) | Embedded, verified-release and catalogue-search covers, labelled by certainty; live Cover Art Archive |
| Copy-based organization (Artist/Album, review folder) | VALIDATED (Windows) | Real files, real browser; source hashes unchanged; crash-resume and re-run checked |
| Move / delete modes | NOT_STARTED | Disabled; not planned until separately approved |
| Duplicate detection | NOT_STARTED | Never deletes automatically |
| Localization | GREEN (machine drafts) | Eight languages; native-speaker review pending |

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

You do not have to edit `PATH`. MeloShelf also looks in standard install folders (for example `C:\Tools\chromaprint` or `Program Files\Chromaprint`), and you can paste the full path to `fpcalc.exe` in **Settings**; the change applies at once, with no restart. If it cannot be found, Home says what is missing, files that need identifying are sent to review rather than guessed, and the result screen reports that recognition did not run.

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
                              │          organizer ──► temp copy ► verify ► atomic rename ► organized folder
                              ▼
                       SQLite library: tracks, jobs, cache, decisions, settings, organizer journal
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
│   ├── classify.py              reliable tags vs needs recognition vs review
│   ├── organize.py              Artist/Album planning, Windows-safe names, collisions
│   ├── artists.py               canonical artist identity
│   └── outcomes.py              failure catalogue
├── application/                 use cases
│   ├── scanner.py               folder discovery and tag reading
│   ├── recognition.py           fingerprint → lookup → proposal
│   ├── jobs.py                  durable scan and identification jobs
│   ├── organize_service.py      scan → identify what needs it → plan → covers → copy workflow
│   ├── organize_api.py          organize endpoints (preview, start, library, review, resolve)
│   ├── album_art.py             album cover lookup: confirmed / suggested / missing
│   └── webapp.py                loopback HTTP service
├── infrastructure/              adapters
│   ├── database.py              SQLite setup, migrations, read/write coordination
│   ├── repository.py            track index and aggregates
│   ├── job_store.py             persisted jobs and items
│   ├── match_store.py           lookup cache, decisions, settings
│   ├── organizer.py             copy engine: journal, staging, verification, atomic publish, recovery
│   ├── tag_writer.py            metadata and covers, written to copies only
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

1. Native-speaker review of the seven non-English interface languages.
2. Duplicate detection (exact, different encodings, related recordings); it will never delete automatically.
3. Optional Move mode, only after separate approval and its own validation. Today copy is the only mode.
4. macOS and Linux verification.

## License

No license has been chosen yet. Until one is added, all rights are reserved by the author.
