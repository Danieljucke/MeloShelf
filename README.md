# MeloShelf

**A local-first music organizer.** Point MeloShelf at a folder of mixed music and at a destination
folder. It scans the music, keeps the files whose tags are reliable as they are, identifies the ones
that are not (from their sound), and **MOVES** every file into the destination as
`Artist/Album/NN - Title.ext`. Files it cannot identify with confidence are moved, with their original
names and tags, to a separate `À vérifier` folder for you to look at. It runs on your own computer
and serves its interface on a loopback address.

> **MeloShelf moves your files, so it asks first and never trusts a path.** Nothing moves until you
> confirm a preview of the proposed moves. An original is removed only after its destination has been
> published and verified against the recorded SHA-256, never merely because a destination path exists.
> If anything cannot be verified the original is kept and the journal says why. There is no Delete mode.

## Contents

- [Organizing your music](#organizing-your-music)
- [What else it does](#what-it-does-today)
- [Project status](#project-status)
- [Windows installer](#windows-installer-no-python-needed)
- [Windows setup](#windows-setup-from-source)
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

1. **Home → choose the music folder and the destination folder → Organize my music.** MeloShelf
   scans the folder (read-only), shows a **preview of the proposed moves** and, when the destination
   is on another drive, says so. Only after you click **Move my files** does anything move. The
   destination cannot be, or sit inside, the music folder (and the reverse), so organized output is
   never rescanned as source; free space is checked before a cross-drive transfer begins.
2. **Phases are reported separately and honestly:** scanning, completing missing information,
   planning, looking for album covers, moving. A finished scan is not a finished organization; the
   result lists files found, **moved**, completed automatically, **awaiting review**, already in place
   and **failed**, counts real source removals, and says so when recognition could not run (for
   example, Chromaprint is missing) or when a file needs recovery. Pause, Stop and Resume work.
3. **What counts as reliable:** a file with a real title, an artist, and tags that do not contradict
   its file name keeps its own metadata and is **not** sent to AcoustID. Numeric or random file
   names, download ids, missing, generic or contradictory tags are looked up with the existing
   Chromaprint + AcoustID + MusicBrainz pipeline. An album is never invented: a recognised song is
   given an album only when the evidence supports one release.
4. **Needs Review:** anything unresolved (no match, weak evidence, live/studio unclear, contradictory
   tags) is moved unchanged to `À vérifier` and listed under *Needs Review* with the reason, the
   candidates the evidence suggested and an audio player. Fill in title/artist/album, or pick a
   candidate, and the file moves from `À vérifier` into its Artist/Album folder. Edits to many songs are kept as
   drafts (across cards, navigation and reloads); one **Save all changes & organize** shows a preview, validates
   each song (a title and an artist are required; an album may stay empty), never overwrites an earlier decision of
   yours without your say-so, and moves exactly the corrected songs through the same journaled engine, reporting how many
   were saved and moved, skipped or failed. A failed song keeps its edits and is simply retried. File-name suggestions
   understand both `Artist - Title` and `Title - Artist`: the order is decided by evidence (the artist tag, the folder name, a
   name repeated across the folder, an artist already in your library) and, when nothing decides it, both readings are offered
   for you to choose. A file-name reading is never treated as verified. Your correction, the
   recognition record and the file's stable instance id travel with the file.
5. **Organized Library:** your music as it sits in the destination, by artist and album, with each
   album's cover labelled **Confirmed** (the album's own embedded art, a cover you chose, or the cover
   of a release the recognised recordings agree on), **Suggested, not verified** (a catalogue search
   found an album with the same title and artist; shown for you to accept) or **No cover found**. Only
   confirmed covers are embedded in files; accepting a Cover Art Archive suggestion makes it your choice and adds it to
   that album's files. A year that cannot be right (before 1877 or later than next year), in your tags or in the catalogue, never confirms a match.

**Safety of the move engine.** On one drive a file is moved with an atomic rename to a temporary name
beside its destination. Across drives it is transferred to the temporary name, flushed and verified by
size and SHA-256 against the source. Either way the metadata and cover are written to the staged file,
which is then atomically published; only then, after the destination matches the journal and the
original still matches its recorded hash, is the original removed and its folder pruned if the move
emptied it (never the source root). Nothing overwrites an existing file: collisions get ` (2)`, ` (3)`.
A durable journal records each step. A crash at any point (staging, after publish, after source
removal) loses nothing: the next run settles the interrupted move before it plans, so no file is
duplicated and none is lost. A locked or read-only original stays where it is with a recorded reason.

**Verified behaviour (Windows, this repository).** A temporary library of 100 real audio files
(tagged albums, loose tracks, numeric and generic names, real untagged songs copied from a personal
library, duplicate names) was organized through the real application and a real browser: all 100 were
moved, none remained at its original location, 13 unresolved files sat in `À vérifier`, a corrected
file moved from there into its Artist/Album folder with its decision and instance id re-keyed,
the application restarted with consistent journal and database, and a re-run moved nothing. A
500-file move from `C:` to `F:` (a real cross-drive transfer) was killed mid-transfer and resumed to
exactly 500 files in place with no partial or duplicated file and every source folder pruned.

### Artists, album covers and collaboration folders

- **One canonical artist per primary artist.** The first credited artist of an ordinary multi-artist credit is the *primary*
  artist: `Kygo, Selena Gomez`, `Kygo & Tina Turner` and `Kygo vs. U2` all belong to **Kygo**, who appears once in the Artists
  view and owns the destination folder `Kygo/Album/Track.ext`. The complete original credit stays in every file's tags and on
  the song in the artist's profile. Genuine group names are protected (`Simon & Garfunkel`, `Earth, Wind & Fire`, names
  MusicBrainz reports as one artist, names you declared whole); a credit that could be one duo or two artists, with nothing in the
  library to settle it, is not guessed: it stays whole and is flagged. Collaborators keep their own profile when they are
  primary elsewhere; a collaboration never creates an artist. Manual merges and keep-separate decisions stay authoritative.
- **Artist profile.** Clicking an artist opens one page: photograph (with licence and source), albums with covers, singles,
  collaborations, track and album counts, and the original credit of each song.
- **Album covers by album, not by recording.** *Find album covers* looks each album up once by canonical primary artist and
  title (MusicBrainz release group, Cover Art Archive) with progress, Stop, restart recovery and caching. **Confirmed**: exactly one
  Album/EP/Single release group with the exact title and artist, no live, compilation or remix flag, and a year that does not
  contradict your tags (this cover may be embedded in files automatically). **Suggested**: a plausible match whose edition is
  uncertain; labelled, and only embedded after you accept it. **Missing**: nothing trustworthy; live, compilation, remix and
  other-edition covers are never substituted.
- **Artist photographs.** *Find artist photographs* fetches a licensed Wikimedia Commons photograph for each artist whose
  MusicBrainz identity is verified, with attribution; others keep their initials. Permanent answers (none, unusable licence) are
  stored and never retried; a provider outage stops the pass without storing a failure. Fetching used to happen only by a per-artist
  button and with collaboration strings as lookup keys, which MusicBrainz cannot link: that is why photographs never appeared.
- **Merging existing collaboration folders.** Organized Library → *Merge collaboration folders…* scans the destination, shows a
  dry run (every source and target path, byte-identical duplicates left in place, numbered names for different files), and
  moves only after you confirm, through the same journaled engine, re-keying decisions and file identities, pruning only the
  folders it emptied, with an *Undo this merge*. Nothing is reorganized at startup.
- **Optional image sources (Settings → Image sources, Advanced).** Cover Art Archive (albums) and Wikimedia Commons (artist
  photographs) are always tried first. Two optional fallbacks can be switched on, each with **your own key**, which is kept in the
  operating-system credential store (or an environment variable) and never shown again:
  - **Fanart.tv** (artist photographs and album covers, looked up by MusicBrainz artist / release-group ID; a project key plus an
    optional personal key). Community artwork for personal, non-commercial use. The fanart.tv site refused automated access
    while this was written, so its current terms were **not verified directly**; read them at <https://fanart.tv/api-docs/api-v3/>
    before relying on it.
  - **TheAudioDB** (fallback). Lookup by MusicBrainz ID is a premium feature; its shared free test key is refused, and a free key
    does not by itself permit redistribution in a distributed application. See <https://www.theaudiodb.com/free_music_api>.

  Images from these sources are shown with their source, licence and author, are **display-only**, and are never embedded in your
  files, even after you accept them (*Use this cover*): accepting marks the cover as your choice and keeps its source, licence and terms link, because a choice is not proof the provider allows reuse. They are used only for an album whose release group MusicBrainz identified, or
  an artist whose identity is verified, so an image is never attached to the wrong album or artist. Downloads are limited to the
  providers' image hosts over HTTPS, checked for real image content and size, and cached with a size cap. A choice you made yourself
  is never replaced. Switching a source on re-opens only the photographs and covers that were previously not found; a rate limit
  (HTTP 429) or outage is not stored as an answer.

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
| Move-based organization (Artist/Album, review folder) | VALIDATED (Windows) | Real files, real browser; same-drive and cross-drive; crash-resume, restart and re-run checked |
| Fanart.tv fallback images (optional) | VALIDATED (Windows) | Live with your own keys; display-only, source and terms always shown; their reuse terms were not independently verified |
| TheAudioDB (optional) | NOT_TESTED | Needs a premium key; never required |
| Whole workflow on a disposable copy of real music (72 files, C: to F:) | VALIDATED (Windows) | Scan, identify, review, save all, organize again, restart, interruption and resume; originals unchanged. Recognition accuracy is **not** claimed: it needs your own labels (Validate) |
| Delete mode | NOT_STARTED | Not planned |
| Duplicate detection | NOT_STARTED | Never deletes automatically |
| Localization | GREEN (machine drafts) | Eight languages; native-speaker review pending |

**Platforms:** developed and run on Windows 11 with Python 3.13. macOS and Linux are untested.

**Known limitations (not defects):** the interface translations are machine drafts awaiting native-speaker review;
several artists in one tag are separated reliably only
by commas, semicolons, `feat.`, `&`-style joiners and, between multi-word names, the ID3 slash, so a hyphen-joined
credit stays whole and can be merged later from the Organized Library (*Merge collaboration folders*).

## Windows installer (no Python needed)

`packaginguild.ps1` builds, in an isolated environment outside the repository, a standalone `MeloShelf.exe` (PyInstaller,
one folder, no console window) and a per-user installer `MeloShelf-0.2.0-Setup.exe` (Inno Setup 6, no administrator rights).
Run the installer, then start **MeloShelf** from the Start menu: it opens the interface in your browser and shows a small
window with **Open MeloShelf** and **Quit**. Starting it again opens the running instance.

- **Where data lives:** the library and settings are in `%USERPROFILE%\.meloshelf`, logs in `%LOCALAPPDATA%\MeloShelf`; uninstalling keeps
  both, and never touches your music. API keys stay in the Windows Credential Manager.
- **Chromaprint (`fpcalc`) is not bundled.** Its licence is layered (MIT code plus parts of FFmpeg under LGPL-2.1, and binaries must
  respect their FFT library's licence) and no verified redistributable build was available, so shipping it was not appropriate.
  Instead the Home screen says up front when it is missing, explains that tag-reliable music is still organized while the rest goes to
  review, links to the official page (https://acoustid.org/chromaprint) and offers **Check again**; an fpcalc installed later is
  picked up without restarting. MeloShelf finds it on `PATH`, in a standard folder (e.g. `C:\Tools\chromaprint`, `%LOCALAPPDATA%\chromaprint`) or
  at the location you set in Settings. Nothing is ever downloaded for you.
- **Windows x64 only** (a 32-bit Windows is refused). Version information and the approved Soundwave icon are built in.
- **Not code-signed:** Windows SmartScreen may warn on first run ("More info", then "Run anyway"). Signing needs a code-signing
  certificate, which this project does not have. Installers and builds are 64-bit Windows only.
- The page requests its fonts from Google Fonts; offline it falls back to system fonts.

## Windows setup (from source)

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
Browser (127.0.0.1) ──► local service ──► scanner ──► your audio files (read while scanning)
                              │          recognition ──► fpcalc, AcoustID, MusicBrainz
                              │          organizer ──► stage ► verify ► atomic publish ► remove original ► organized folder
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
│   ├── organize_service.py      scan → identify what needs it → plan → covers → move workflow
│   ├── organize_api.py          organize endpoints (preview, start, library, review, resolve)
│   ├── album_art.py             album cover lookup: confirmed / suggested / missing
│   └── webapp.py                loopback HTTP service
├── infrastructure/              adapters
│   ├── database.py              SQLite setup, migrations, read/write coordination
│   ├── repository.py            track index and aggregates
│   ├── job_store.py             persisted jobs and items
│   ├── match_store.py           lookup cache, decisions, settings
│   ├── organizer.py             move engine: journal, staging, verification, atomic publish, recovery
│   ├── tag_writer.py            metadata and covers, written to the staged file before it is published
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
3. macOS and Linux verification.

## License

No license has been chosen yet. Until one is added, all rights are reserved by the author.
