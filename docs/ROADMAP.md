# MeloShelf roadmap

## Roadmap

0.3.1 remains the public release until authorization. The completed 0.4.0 work is a development release candidate; publication still requires owner review.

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


## Release qualification and limitations

The installed baseline passed 2,141 tests with 6 skips and 39 installed duplicate cases. Later narrow runtime corrections
passed 79 focused checks; the final documentation/metadata pass passed 38 focused checks. These records have different scopes.
Reviewed duplicate merging, Library Health and profile Backup/Restore are completed within their documented limits.
Natural recording/duplicate accuracy and general perceptual quality remain unmeasured. Profiles do not back up audio or secret keys.
Packages remain unsigned, seven translations are drafts and broader physical Windows/DPI testing remains outstanding.
TheAudioDB is disabled under the public-release policy; Google Fonts CSS requests remain, so offline fonts stay in Next.

[Review and integration plan](../RELEASE_REVIEW.md) · [User guide](USER_GUIDE.md) · [File safety](FILE_SAFETY.md) · [Duplicate management](DUPLICATE_MANAGEMENT.md)
