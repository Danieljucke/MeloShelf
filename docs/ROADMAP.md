# MeloShelf release status

## 0.3.1 — published

The public Windows installer and portable package remain version 0.3.1. Their published source is the `v0.3.1` tag.

## 0.4.0 — local release candidate, NOT READY for duplicate-merging acceptance

Scope covers stale metadata protection, Library Health, Library Backup & Restore, safe duplicate merging, recovery
regression, Windows packaging, documentation and translations. A feature is complete only after its acceptance checks pass.

| Gate | Status |
|---|---|
| Same-path replacement cannot reuse stale release or path-bound human facts | Passed synthetic and real-file tests, including preserved size and timestamp; schema 32 binds manual corrections to file instances |
| Library Health diagnostics and previewed one-file reindex | Implemented; quick check benchmarked through 50,000 disposable files; some diagnostic distinctions remain incomplete |
| WAL-safe backup, validation and isolated restore | Passed representative 2,163-track isolated restore and byte checks |
| Replace the current profile from Settings | Passed preview, recovery checkpoint, staged startup swap and rollback tests; passed installed-build disposable-profile acceptance |
| Organizer journal and move recovery regression | Passed automated tests; a complete packaged organization scenario remains unverified |
| Portable Windows build and startup | Built, checksummed, extracted and cold-started |
| Windows installer build and installation cycle | 0.3.1 removed; 0.4.0 systemwide install, uninstall and reinstall passed; final active schema 32 profile is empty and healthy |
| Full regression, migration and artwork preservation | 2,095 passed, 6 skipped after conservative duplicate protections; prior isolated schema 29→32 integrity and 349/847 cached-photo preservation remain recorded |
| Responsive UI spacing and header consistency | 70 local screenshots across five widths and two themes, plus eight 200% long-label checks; no measured overflow, clipping or route header variation |

The quick Health check took 0.238 s for 5,000 files, 0.526 s for 10,000, and 2.400 s for 50,000 on synthetic
present-file libraries. These measurements exclude file creation and do not establish performance on slow or removable
drives. Automatic repair remains limited to previewed one-file reindexing; missing-file reconnection and derived-data
rebuilds are not provided. Installed-build organization with disposable audio was not exercised; the automated organizer
regression suite passed.

Outside 0.4.0: whole-run Undo UI, watched folders, a full metadata conflict editor,
album edition picker, playlists, lyrics, new artwork providers, native macOS/Linux packages and broad UI redesign.

This file is the development status source of truth. The public README download section describes the published 0.3.1 binaries.

### Duplicate-merging acceptance

The existing installed organizer passed a real-audio isolated MOVE smoke test with matching decoded audio hashes.
An opt-in API merge path now indexes existing destination audio, caches file and decoded-audio evidence, preserves
different album occurrences, reports internal destination byte duplicates separately, and journals verified duplicate
skips with source leftovers. Filename collisions also compare NFC-normalized, case-folded paths. The default organizer
behavior remains available; the installed application has not been replaced for this work.

Validation of this subset: 18 duplicate-safety tests, Unicode collision regression, 2,095 full-suite passes (6 skipped),
an installed baseline MOVE smoke with unchanged decoded audio, and six packaged derivative controls across three artist
samples. Every duplicate source in those controls was retained, destinations stayed byte-identical, repeat reads used
the persisted cache, and SQLite integrity remained OK. Synthetic candidate-index timings with 1,000 incoming records
were 0.082 s / 0.137 s / 0.794 s for 5k / 10k / 50k destination records; these exclude filesystem and decoder costs.

This does **not** complete the requested merge feature: quality recommendations for different encodings, explicit
Keep existing / Use incoming / Keep both review controls, recoverable destination replacement, a human-labelled recording
reference set, full three-pair packaged acceptance and 5k/10k/50k merge benchmarks remain unqualified. Approximate acoustic
matches and container or bitrate claims authorize no replacement. No real-library transfer is authorized or scheduled.
