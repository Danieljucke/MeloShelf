<p align="center"><img src="Assets/MeloShelf-logo.svg" alt="MeloShelf soundwave logo" width="112"></p>
<h1 align="center">MeloShelf</h1>
<p align="center">A local-first Windows music organizer. Identify recordings, review uncertain matches,<br>and move music into Artist and Album folders with recoverable file operations.</p>

> **Publication copy — not yet published.** The following exact URLs are reserved for the separately authorized release.
> [Windows installer](https://github.com/Danieljucke/MeloShelf/releases/download/v0.4.0/MeloShelf-0.4.0-Setup.exe) ·
> [Portable ZIP](https://github.com/Danieljucke/MeloShelf/releases/download/v0.4.0/MeloShelf-0.4.0-Windows-Portable.zip) ·
> [SHA256SUMS.txt](https://github.com/Danieljucke/MeloShelf/releases/download/v0.4.0/SHA256SUMS.txt) ·
> [Release source](https://github.com/Danieljucke/MeloShelf/tree/v0.4.0).
> Remove this staging notice only with release authorization and verified live downloads.

![MeloShelf 0.4.0 in its native Windows window — numbered guide](Assets/screenshots/v0.4.0/guides/01-native-home-guide.png)

MeloShelf takes an incoming folder and an organized destination. It keeps reliable tags, uses acoustic identification
where configured, and asks you about uncertain songs. Organized files follow `Artist/Album/NN - Title.ext`.
The interface runs in a native Windows WebView2 window with a centered, borderless startup splash.
Normal processing produced no visible CMD/console flashes in the qualified Windows scenarios; this is not a promise about every external tool or diagnostic failure.

Screenshots use **original synthetic audio and a disposable demo profile**. “MeloShelf Demo” and “Qualification Ensemble”
are test credits. The demo album cover is the project's own logo; artist initials are built-in placeholders.
These examples show workflows, not recognition accuracy or general quality superiority. See the [image inventory](SCREENSHOTS_0.4.0.md).

## Key benefits

- Preview organization before confirming. Uncertain songs wait in `Songs to check`.
- Identify recordings through Chromaprint, AcoustID and MusicBrainz. Ambiguous album editions remain a choice for you.
- Compare incoming and existing destination copies. Recommendations never authorize replacement.
- Recover journaled moves and explicitly reviewed replacements. Destination bytes are verified before a source is removed.
- Browse artists and albums, play tracks and retain permissible artwork in the local cache for offline use.
- Check Library Health and back up profile records and cached pictures separately from music.
- Use consistent responsive controls, **Light**, **Dark** or **Same as Windows** appearance, and eight interface languages. Seven translations are machine-drafted.

## How it works

The pink circles, arrows and outlines are documentation annotations. Each number matches the instructions beneath its screenshot;
the Home overview uses the same four steps as the folder-selection guide. Original native captures remain in the image inventory.

### Opening: the native startup sheet

The current cold-start splash is a plain borderless sheet, without a Windows title bar or window buttons.
It gives way to the usable application and its normal window controls.

![Current native cold-start splash, without Windows controls](Assets/screenshots/v0.4.0/12-borderless-splash.jpg)

### 1. Choose your music folders

Choose the incoming folder and organized destination. Enable **Compare with existing destination music** to review duplicates.
An empty application database does not imply an empty destination: existing destination files are indexed non-destructively.

![Folders with destination comparison enabled — numbered guide](Assets/screenshots/v0.4.0/guides/02-source-destination-guide.png)

1. Choose the incoming folder. Use disposable copies for an initial trial.
2. Choose the organized destination. Existing files can be indexed without moving them.
3. Turn on Compare with existing destination music to inspect duplicates.
4. Open the organization preview. Review and confirmation follow before any move.

### 2. Scan and identify

MeloShelf reads files and tags, then identifies unknown recordings when recognition is configured. You can pause work.
This actual progress capture is from a synthetic run; it does not represent a successful provider identification.

![Real scan progress — numbered guide](Assets/screenshots/v0.4.0/guides/03-processing-progress-guide.png)

1. Follow scanning, recognition, covers and organization in the progress panel.
2. Pause work when you need to stop and continue later.
3. Stop requests cancellation of the current run. It does not undo completed moves.

### 3. Review proposed paths

Inspect Artist and Album destinations before confirming. Songs without enough evidence are set aside for review.

![Organization preview — numbered guide](Assets/screenshots/v0.4.0/guides/04-organize-preview-guide.png)

1. Expand See where each song goes to inspect proposed destination paths.
2. Confirm Move my files only after checking the proposal. Cancel leaves this plan unconfirmed.

### 4. Compare duplicates

Review recording evidence and supported quality recommendations. Choose **Keep existing**, **Use incoming**, **Keep both** or **Review later**.
This example has explicitly recorded synthetic PCM lineage; an ordinary FLAC with unknown ancestry does not have that evidence.

![Duplicate evidence and all four choices — numbered guide](Assets/screenshots/v0.4.0/guides/06-duplicate-review-guide.png)

1. Keep existing retains the destination copy and leaves the skipped incoming source untouched.
2. Use incoming proposes replacement. The old copy is retained in recovery storage after confirmation.
3. Keep both preserves both copies using collision-safe handling.
4. Review later leaves the incoming source in place for a later decision.

### 5. Confirm and organize

The final confirmation summarizes the plan. **Use incoming** keeps the old copy in recovery storage. Skipped duplicates and
deferred sources remain in the incoming folder; they are not reported as moved or automatically deleted.

![Reviewed duplicate plan before moving — numbered guide](Assets/screenshots/v0.4.0/guides/04-organize-confirmation-guide.png)

1. Read the final counts for moves, retained sources, replacements and deferred sources.
2. Check the recovery and source-retention explanation before proceeding.
3. Move my files confirms the reviewed plan. Recommendations alone never authorize replacement.

### 6. Explore your library and settle uncertain songs

Open an artist to browse albums and play songs. Trustworthy, display-permitted images are cached; missing photos retain placeholders.
Needs Review lets you listen and enter corrections before sorting unresolved songs.

![Native album view with an owned demo cover — numbered guide](Assets/screenshots/v0.4.0/guides/07-artist-album-guide.png)

1. Album artwork displays here. This demonstration uses the owned MeloShelf logo as its cover.
2. Browse the album title and its tracks.
3. Use the track player to listen inside MeloShelf.

![An actual unresolved synthetic track — numbered guide](Assets/screenshots/v0.4.0/guides/08-needs-review-guide.png)

1. Listen to the unresolved recording before entering a correction.
2. Enter the title, artist and album you can establish. The screenshot shows an actually unresolved synthetic track.
3. Sorting remains disabled until songs are ready. Review the corrections before confirming.

[Needs Review quick fixes, correcting mistakes and learned filename rules](docs/USER_GUIDE.md#needs-review-grouped-fixes)
explain the group actions, draft fields, scoped Undo and **Forget** controls in detail.

### 7. Check health and manage backups

Library Health checks saved paths and metadata, optionally checks decoder access and finds unindexed files in a chosen folder.
It reports issues without silently repairing audio. Reindexing a changed file requires a preview and confirmation.

![Health findings from the disposable files — numbered guide](Assets/screenshots/v0.4.0/guides/09-library-health-guide.png)

1. Optionally choose a folder to include unindexed audio in the check.
2. Check library starts diagnostics without silently repairing music.
3. Inspect the status and findings. These real demo results include missing tags and one unindexed file.

Settings creates and validates backups, restores to a new profile, or previews a guarded current-profile replacement.
The latter first saves a verified recovery backup and applies after restart. **Profile backups contain records and cached pictures, not music or secret keys.**

![Backup and Restore — numbered guide](Assets/screenshots/v0.4.0/guides/10-backup-restore-guide.png)

1. Choose the local backup archive path.
2. Create a backup or validate an existing archive. Audio and secret keys are excluded.
3. Restore to a new profile, or preview a guarded replacement of this profile. Music files stay separate.

## Duplicate detection and reviewed merging

MeloShelf detects exact file duplicates and, when sufficient recording evidence is available, compares the same audio across formats.
Confirmed duplicates and uncertain candidates are different. Inspect the evidence before choosing which copy to retain.

![Incoming and existing copies with recording and quality evidence](Assets/screenshots/v0.4.0/guides/05-duplicate-comparison-guide.png)

1. Compare the copies and listen to them.
2. Read the identity and quality evidence. This example has controlled synthetic provenance.
3. Choose a review decision; uncertain evidence does not authorize replacement.
4. Continue to the separate final confirmation.

Confirmed duplicates can be skipped; better copies may be recommended from sufficient evidence. Filename, container,
file size and nominal bitrate alone cannot establish original lossless quality. A lossy-to-FLAC transcode is not a verified upgrade.

Distinct album occurrences are preserved by default. Live, remix, instrumental, clean/explicit, radio edit and other variants remain distinct
when their recording evidence differs. Approximate acoustic matches do not automatically permit replacement. Uncertain comparisons wait for review.
Destination-internal duplicate groups are reported separately, not silently cleaned.

Case-insensitive path collisions, changed inputs and unavailable destinations are checked conservatively. Recover interrupted work before
starting conflicting operations. Keep an independent audio backup: the profile backup is not an audio backup.
See the [duplicate-management guide](docs/DUPLICATE_MANAGEMENT.md) for matching evidence, variants, album occurrences,
all four decisions, recovery and repeat-merge behavior.

## Library Health

Find missing/changed indexed files and unindexed audio without silently cleaning music. A deeper check can test decoder access;
one-file reindexing requires a preview and confirmation. [Health and maintenance guide](docs/USER_GUIDE.md#health-backups-and-maintenance)

## Backup and Restore

Create and validate a profile backup, restore into a new profile, or preview a guarded current-profile replacement after a recovery backup.
The archive contains records and cached pictures, not audio or secret keys. [Backup safety and storage](docs/FILE_SAFETY.md#profile-backups-and-local-storage)

## Installation and requirements

Download the Windows installer or portable ZIP from the v0.4.0 links above.
Prepared names: `MeloShelf-0.4.0-Setup.exe`, `MeloShelf-0.4.0-Windows-Portable.zip` and `SHA256SUMS.txt`.
See the [release notes](RELEASE_NOTES_0.4.0.md).

- Windows 10/11 x64 is intended; installed qualification was on Windows 11 x64. macOS and Linux are not qualified.
- Install [Microsoft WebView2 Evergreen Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) if missing.
- The installer supports per-user and administrator-approved all-users installation. Upgrade in the existing scope; no database reset is required.
- Portable: extract the entire ZIP, then run `MeloShelf\MeloShelf.exe`. Packaged builds need no Python installation.
- Packages are unsigned. Verify the download against checksums supplied by the release owner before deciding to run it.
- Acoustic recognition requires [Chromaprint/fpcalc](https://acoustid.org/chromaprint) and your own [AcoustID key](https://acoustid.org/new-application).
  fpcalc is not bundled. Files with reliable tags can still be sorted without acoustic recognition.

The scanner supports `.mp3`, `.flac`, `.m4a`, `.aac`, `.ogg`, `.opus`, `.wav`, `.aiff` and `.aif`.
Source/destination folders cannot be equal or contain one another; symlinks are skipped.
[Supported files, folder restrictions and setup](docs/USER_GUIDE.md#start-and-choose-folders)

After publication, compare each hash with `SHA256SUMS.txt` from that same release:

```powershell
Get-FileHash .\MeloShelf-0.4.0-Setup.exe -Algorithm SHA256
Get-FileHash .\MeloShelf-0.4.0-Windows-Portable.zip -Algorithm SHA256
```

## Quick start

1. Start MeloShelf. The borderless splash gives way to the native window and its normal window controls.
2. Choose incoming and destination folders. Try disposable copies first.
3. Configure recognition and optional artwork in Settings.
4. Choose **Organize my music**, inspect paths and duplicates, and confirm the final plan.
5. Settle uncertain songs in Needs Review, inspect Health and create a profile backup.

## Safety and privacy

Audio is processed locally and never uploaded to MeloShelf servers. Recognition sends fingerprints and duration to AcoustID;
metadata/artwork requests contact configured providers and can include artist, album, identifiers or search terms.
Configured MusicBrainz contact details are sent to MusicBrainz. Secrets use Windows Credential Manager and are excluded from backups.
The local service binds to `127.0.0.1`; state changes require its session token.

The packaged interface still requests a **Google Fonts stylesheet**; those webfonts are not bundled. The Windows layout prefers local
Segoe UI/system fonts and remains usable with fallbacks when offline. Optional font-file requests depend on the browser and stylesheet use.
Offline recognition does not remove that font request. [Network disclosure](docs/RECOGNITION_AND_METADATA.md#network-and-font-disclosure)
and [file safety](docs/FILE_SAFETY.md) explain external requests, SHA-256 verification, collisions, recovery and data locations.

## Recognition and artwork providers

- [AcoustID](https://acoustid.org/) and [MusicBrainz](https://musicbrainz.org/) supply identification and metadata evidence.
- [Cover Art Archive](https://coverartarchive.org/) supplies release artwork. Ambiguous editions remain suggestions.
- Wikimedia Commons through verified Wikidata identities or exact linked Wikipedia pages supplies attributed, licensed artist photos.
- Fanart.tv is an optional configured fallback, subject to its terms and credentials.
- **TheAudioDB is not enabled in the public 0.4.0 release** because permitted reuse and redistribution of free lookup results has not been sufficiently established.

Permissible cached pictures remain available offline. Cover embedding is a separate opt-in; provider attribution and restrictions still apply.
A matching name or received image bytes do not prove identity or grant redistribution rights.
[Recognition setup, metadata corrections and provider availability](docs/RECOGNITION_AND_METADATA.md)

## Known limitations

The qualified baseline passed **2,141 tests, 6 skipped**, a 39-case installed duplicate matrix, and Windows recovery/UI checks.
Final splash and restore-preview changes have additional targeted tests and package smoke evidence in the local manifest.
The final notice/documentation pass reran 38 focused native, launcher, packaging and asset checks; the full suite was not rerun for these changes.
Controlled tests do not measure general natural-recording recognition or duplicate accuracy.

Unknown real-library FLAC ancestry remains insufficient evidence. Album editions, identities and photos can remain unresolved.
Health may detect a changed file without distinguishing a metadata-only edit from changed audio. No universal duplicate removal or photo coverage is promised.
Physical Windows/DPI coverage, unsigned packaging, provider availability and draft translations remain limitations.

## Roadmap

0.3.1 is the previous public release. The completed 0.4.0 source is on main; the binary release remains a draft awaiting owner review.

What is finished and what is left, in no fixed order and with no promised dates. Every item keeps the same rules: your
music stays on your computer, nothing moves before you confirm, and a move can be recovered or undone.

### Done

- [x] Organize a folder into `Artist/Album/NN - Title.ext` after one confirmation
- [x] Safe moves: copy or rename, verify with SHA-256, then remove the original
- [x] Crash recovery from a journal of every step
- [x] Identify songs by sound (Chromaprint, AcoustID, MusicBrainz)
- [x] Songs to check, with quick fixes for whole groups and a player for the rest
- [x] Better guesses from file names, and learning from the fixes you save
- [x] Library with artist grid, artist pages, search, sort and an in-app player
- [x] Album covers and artist photographs, each labelled by how sure MeloShelf is
- [x] One folder per primary artist (`feat.` and `&` handled)
- [x] Plain-language settings, light, dark or Windows-matching theme
- [x] Eight interface languages (seven machine-drafted)
- [x] Windows installer and portable build (not code-signed yet)

- [x] Duplicate songs: find the same song twice (same file, same recording in different formats) and keep the best copy
- [x] Native Windows WebView2 window with a centered borderless splash and qualified processing without visible console flashes
- [x] Library Health diagnostics with previewed one-file reindexing
- [x] Profile Backup and guarded Restore, with verified recovery backups and startup rollback handling
- [x] File-instance-bound metadata decisions and database migration/integrity protection
- [x] Consistent responsive spacing, wrapping controls and stable mobile navigation

The original organize confirmation remains; duplicate plans add explicit review and a final confirmation.
Duplicate quality recommendations need sufficient evidence and never automatically authorize replacement. Unknown real FLAC
ancestry remains insufficient evidence. Undo applies to supported review/consolidation actions; whole-run Undo remains below.

### Next

- [ ] Undo a whole organize run from Recent activity, like moving back a folder at a time
- [ ] Watched music folder: prepare a preview when new songs land in Downloads, and wait for your confirmation
- [ ] Recognition accuracy report: measure results against a set of songs you label, and show the numbers
- [ ] Bundle or one-click install of Chromaprint, so setup needs only the free key
- [ ] Offline fonts, so the page never contacts Google Fonts

### Then

- [ ] Edit tags in place (title, artist, album, year, track number) with a preview and Undo
- [ ] Lyrics and extra details on the song page, fetched only when you ask
- [ ] Choose your own folder pattern (for example `Genre/Artist/Album`) with a live example
- [ ] Better handling of compilations, soundtracks, classical works and multi-disc albums
- [ ] Hyphen-joined artist credits split safely, with your approval
- [ ] Quality view: low-bitrate, silent or damaged files, and which format to keep
- [ ] Code signing, so Windows stops warning about the installer
- [ ] Review of the translations by native speakers

### Later

- [ ] Native macOS app and Linux packages
- [ ] Playlists, smart playlists and export to `.m3u`
- [ ] Sync a selection to a phone or an external drive
- [ ] Import from streaming exports, so a library can be compared with what you own
- [ ] ReplayGain and loudness levelling, written as tags only
- [ ] Music on network drives and external disks
- [ ] A command-line mode for scripted organizing

See [the roadmap and qualification notes](docs/ROADMAP.md) for release status and limitations.

## Detailed documentation

- [User guide](docs/USER_GUIDE.md): folders, formats, Needs Review, corrections, themes and maintenance.
- [Recognition and metadata](docs/RECOGNITION_AND_METADATA.md): setup, evidence, artwork policy and network/font disclosure.
- [Duplicate management](docs/DUPLICATE_MANAGEMENT.md): exact/recording matches, quality limits, decisions and recovery.
- [File safety](docs/FILE_SAFETY.md): moves, hashes, collisions, interrupted work, local data and backups.
- [Advanced configuration](docs/ADVANCED_CONFIGURATION.md): environment variables, CLI options and development/build instructions.
- [Branding and licences](docs/BRANDING.md): software, name/logo, screenshots and third-party rights.

## Build from source

Use Python 3.11 or newer. Public main must contain corresponding GPL source before any release tag is created.
The release manifest records the verified main/source revision and corresponding source archive; the runtime matches the qualified application.

```powershell
git clone https://github.com/Danieljucke/MeloShelf.git
cd MeloShelf
git checkout v0.4.0
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[desktop]"
.\.venv\Scripts\python.exe -m meloshelf
```

On Windows the source command opens the native application. `python -m meloshelf --no-browser` runs a diagnostic local service.
[packaging/build.ps1](packaging/build.ps1) uses PyInstaller and Inno Setup 6; see [pyproject.toml](pyproject.toml) for dependencies.
Run `python -m pytest` with test dependencies installed. Main contains the 0.4.0 candidate; the release tag/downloads become final only after draft approval.

## License, branding and acknowledgements

[GPL-2.0-or-later](LICENSE), copyright © 2026 Joy Daniel. Preserve corresponding source availability when distributing binaries.
The **MeloShelf** and **MeloShelf Soundwave** names, logo and project screenshots in `Assets/` are the author's branding;
the software licence grants no branding reuse or trademark licence. Truthful attribution is permitted, but a modified version should not
present itself as the official MeloShelf or reuse the logo. This preserves the existing notice and makes no claim of a registered trademark.
See the [branding notice](docs/BRANDING.md).
See [third-party notices](THIRD_PARTY_NOTICES.md) for Python, pywebview, Python.NET, WebView2 and other dependencies.
Provider artwork retains its own rights; it is not relicensed by MeloShelf's GPL.
